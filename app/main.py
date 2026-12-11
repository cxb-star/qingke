"""FastAPI 入口：生命周期管理 + 依赖注入。"""
import os
import redis.asyncio as aioredis
from dotenv import find_dotenv
from app.auth import HmacAuthVerifier
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from config import settings
from guardrails import RedisRateLimiter
from llm import LLMClient, build_embedding
from knowledge.vector_store import get_vector_store, VectorStore
from observability.metrics import start_metrics
from knowledge.retriever import Retriever
from answer_cache import AnswerCache
from storage import SessionStore, ProfileStore, TicketStore, AuditLog
from app.routes import router
from app.admin_routes import router as admin_router
import app.mcp_server as _mcp  # /mcp/* 路由模块

try:  # 可观测性依赖缺失时降级为不启用（与 LLM/Embedding 的工厂降级一致）
    from langfuse import Langfuse
except ImportError:  # pragma: no cover
    Langfuse = None

app = FastAPI(title="倾客 · 企业级客服 Agent")
app.include_router(router)
app.include_router(_mcp.mcp_router)  # /mcp/chat /mcp/tickets /mcp/health
app.include_router(admin_router)     # /admin/knowledge/* 知识库管理面板后端


def _get_redis():
    """有 REDIS_URL 用真实 Redis，否则用 fakeredis。"""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        os.environ.pop("REDIS_URL", None)
    if os.getenv("REDIS_URL"):
        kwargs = {"decode_responses": True}
        url = os.getenv("REDIS_URL")
        # redis>=5 客户端默认协商 RESP3（HELLO 命令）；老 Redis（< 6）直接报
        # "unknown command 'HELLO'"。默认走 RESP2（protocol=2），兼容性最广。
        kwargs["protocol"] = 2
        try:
            return aioredis.from_url(url, **kwargs)
        except Exception:
            # URL 形式异常等无法解析时回退默认 localhost RESP2
            return aioredis.from_url("redis://localhost:6379", **kwargs)
    import fakeredis.aioredis
    return fakeredis.aioredis.FakeRedis(decode_responses=True)


async def _build_rule_index(vector_store: VectorStore, tenant_id: str = "default",
                           tenants: tuple[str, ...] | None = None) -> dict[str, list[str]]:
    """Scan VectorStore for doc metadata.keyword, auto-build rule_index.
    Connection failure falls back to empty index, startup is not blocked.
    """
    index: dict[str, list[str]] = {}
    if not hasattr(vector_store, "list_all"):
        return index
    try:
        targets = tenants or (tenant_id,)
        for target in targets:
            docs = await vector_store.list_all(target)
            for did, info in docs.items():
                meta = info.get("metadata", {})
                kw = meta.get("keyword", "")
                if kw:
                    index.setdefault(f"{target}:{kw}", []).append(did)
    except Exception as e:
        print(f"[startup] rule_index scan failed: {e}, using empty index")
    return index


@app.on_event("startup")
async def startup(rule_index: dict[str, list[str]] | None = None):
    print(f"[startup] dotenv loaded ({find_dotenv() or 'no .env file'})")
    app.state.redis = _get_redis()
    app.state.rate_limiter = RedisRateLimiter(
        app.state.redis,
        capacity=settings.rate_limit_capacity,
        refill_rate=settings.rate_limit_refill,
    )
    # 多租户鉴权：有 AUTH_SECRET 时启用 HMAC verifier，否则禁用（路由 503 拒绝）
    app.state.auth = HmacAuthVerifier(settings.auth_secret) if settings.auth_secret else None
    app.state.llm = LLMClient()
    app.state.embed = build_embedding()
    embed_fn = app.state.embed.embed if app.state.embed else None
    # 第六批收口：向量库距离语义只允许 cosine（score 契约写死余弦相似度，
    # 配 dot/euclid 直接 startup 报错，不留归一化口子）
    if settings.qdrant_distance != "cosine":
        raise RuntimeError(
            f"QDRANT_DISTANCE 只允许 cosine（score 契约为余弦相似度），当前配置: {settings.qdrant_distance}")
    app.state.vector_store = get_vector_store(settings, embed_model=embed_fn)

    # Langfuse 4.x：未配置 key 时保持 None，避免创建被禁用的客户端并在日志里刷鉴权错误
    app.state.langfuse = None
    if Langfuse is not None and settings.langfuse_public_key and settings.langfuse_secret_key:
        app.state.langfuse = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
        )

    rule_index = rule_index if rule_index is not None else await _build_rule_index(
        app.state.vector_store, tenants=settings.tenants)
    app.state.retriever = Retriever(
        vector_store=app.state.vector_store,
        embedding_model=embed_fn,
        rule_index=rule_index,
    )

    app.state.session_store = SessionStore(app.state.redis)
    app.state.profile_store = ProfileStore(app.state.redis)
    app.state.ticket_store = TicketStore(app.state.redis)
    app.state.audit_log = AuditLog(app.state.redis)
    # 多级兜底：低置信度/转人工建单统一经此入口（webhook 通知 + badcase 沉淀）
    from fallback.multi import MultiLevelFallback
    app.state.fallback = MultiLevelFallback(
        app.state.ticket_store,
        webhook_url=settings.fallback_webhook_url,
        badcase_path=settings.fallback_badcase_path,
    )
    app.state.answer_cache = AnswerCache(app.state.redis) if settings.cache_enabled else None
    # 知识库控制面板：原文存储目标（local / s3），s3 不可用时自动降级为本地
    app.state.kb_store_target = os.getenv("KB_STORE_TARGET", "local").strip().lower() or "local"
    if settings.prometheus_enabled:
        from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
        from starlette.responses import Response

        async def _metrics_handler(request):
            return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

        if not hasattr(app, "_metrics_route_installed"):
            # add_route 内部已 append；不能再 append 它的返回值（starlette 0.41
            # 的 add_route 返回 None，否则路由表混入 None → 未匹配请求全 500）
            app.router.add_route("/metrics", _metrics_handler,
                                 methods=["GET"], include_in_schema=False)
            app._metrics_route_installed = True
        start_metrics(settings.prometheus_port)

    embed_info = settings.embed_model if app.state.embed else "none"
    print(f"[startup] redis={'real' if os.getenv('REDIS_URL') else 'fakeredis'} "
          f"llm={settings.llm_model} embed={embed_info} "
          f"vector={type(app.state.vector_store).__name__} "
          f"langfuse={'on' if app.state.langfuse else 'off'} "
          f"rule_index={len(rule_index)} keywords "
          f"stores=[session,profile,ticket,audit]")


@app.on_event("shutdown")
async def shutdown():
    if hasattr(app.state, "llm"):
        await app.state.llm.aclose()
    if hasattr(app.state, "embed") and app.state.embed:
        await app.state.embed.aclose()
    store = getattr(app.state, "vector_store", None)
    if store is not None and hasattr(store, "aclose"):
        await store.aclose()
    if getattr(app.state, "langfuse", None) is not None:
        app.state.langfuse.flush()
    if hasattr(app.state, "redis"):
        await app.state.redis.aclose()


@app.get("/health")
async def health():
    return {"status": "ok"}


# 静态托管：任何含 index.html 的前端产物目录（WEB_DIST_DIR 可配，缺省 web/dist）
# 必须放在所有 API 路由之后注册——FastAPI 按注册顺序匹配，挂载在 "/" 的
# StaticFiles 只兜底未匹配的 GET，绝不拦截接口（含本文件底部的 /health）。
_dist_dir = os.getenv(
    "WEB_DIST_DIR", os.path.join(os.path.dirname(__file__), "..", "web", "dist")
)
if os.path.isdir(_dist_dir):
    app.mount("/", StaticFiles(directory=_dist_dir, html=True), name="web")
else:
    print(f"[startup] WEB_DIST_DIR={_dist_dir} 不存在，静态托管降级（API 照常，静态请求 404）")
