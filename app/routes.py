"""HTTP + SSE 接口：/chat /tickets /health。
限流 → 输入过滤 → cache/graph → 输出过滤 → 观测/落 session/audit/ticket。"""
import asyncio
import json
import time

from app.auth import require_tenant, create_auth_token, HmacAuthVerifier
from config import settings as _settings
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional

from guardrails import RedisRateLimiter
from security import InputGuard, OutputGuard
from content_versions import content_version
from observability.metrics import CACHE_HITS, CACHE_MISSES, ERROR_COUNT, HUMAN_HANDOFF, LATENCY, REQUEST_COUNT
from observability.tracer import Trace
from storage import TicketStore

router = APIRouter()

_input_guard = InputGuard()
_output_guard = OutputGuard()


def _sse_chunks(text: str, size: int = 24) -> list[str]:
    """把答案按句读切成适合流式渲染的小段。

    先按中文/英文标点与换行切句，再把超过 size 的长句硬切成 size 长度的片段，
    丢弃空段。这样前端能逐句"打字机"式显示，而非一次性收到全文。
    """
    if not text:
        return []
    import re
    pieces = re.split(r"(?<=[。！？!?；;\n，,：:])", text)
    out: list[str] = []
    for piece in pieces:
        if not piece:
            continue
        if len(piece) <= size:
            out.append(piece)
        else:
            for i in range(0, len(piece), size):
                out.append(piece[i:i + size])
    return out


class ChatRequest(BaseModel):
    user_id: str
    # 可省略：省略时用凭证里的 tenant（require_tenant 的唯一可信来源）
    tenant_id: Optional[str] = None
    session_id: str
    question: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[str]
    confidence: float
    ticket_no: Optional[str] = None
    need_human: bool = False
    marked_reference: bool = False


async def _check_rate_limit(request: Request, req: ChatRequest) -> bool:
    limiter: RedisRateLimiter = request.app.state.rate_limiter
    # 限流键用鉴权后的可信 tenant（require_tenant 成功后 req.tenant_id 已被替换为可信值）
    return await limiter.allow(req.tenant_id, req.user_id)


def _tenant_retriever(state, tenant_id: str):
    base = state.retriever
    if tenant_id == "default":
        return base
    from knowledge.retriever import Retriever
    store = base.vector_store
    rule_index = {key: docs for key, docs in base.rule_index.items()
                  if key.startswith(f"{tenant_id}:")}
    return Retriever(store, base.embed, rule_index=rule_index, top_k=base.top_k)


def _build_initial_state(req: ChatRequest, request: Request, retrieved_docs: list[dict] | None = None,
                         history: list[dict] | None = None) -> dict:
    state = {
        "user_id": req.user_id,
        "tenant_id": req.tenant_id,
        "session_id": req.session_id,
        "question": req.question,
        "history": history or [],
        "llm": request.app.state.llm,
        "retriever": _tenant_retriever(request.app.state, req.tenant_id),
        # 第4步：注入 ticket_store，供 ticket_if_needed 节点使用
        "ticket_store": request.app.state.ticket_store,
        # 多级兜底：clarify_loop / ticket 节点经 fallback 统一建单（webhook + badcase）
        "fallback": getattr(request.app.state, "fallback", None),
    }
    if retrieved_docs:
        state["retrieved_docs"] = retrieved_docs
        state["sources"] = [f"[来源{i+1}]" for i in range(len(retrieved_docs))]
        state["confidence"] = 1.0
    return state


def _record_graph_trace(trace: Trace, result: dict, question: str):
    """把 graph 的 trace reducer 输出转成 Trace.record() 调用。

    graph 里 trace 是 "add" reducer：某条路径的中间节点（如 retrieve_docs）
    可能因路由短路而不入 state，此时按路径补记一条 skipped，
    保证 /chat 恒定上报 classify/retrieve/generate 至少 3 个节点 span。
    """
    seen = set()
    for t in result.get("trace", []):
        node = t.get("node")
        if node in ("retrieve_docs", "generate_answer", "ticket"):
            trace.record(node, t.get("tier", "llm"),
                         {"question": question},
                         {k: v for k, v in t.items() if k not in ("node", "tier")})
            seen.add(node)
    if "retrieve_docs" not in seen:
        trace.record("retrieve_docs", "route",
                     {"question": question},
                     {"status": "skipped_route", "doc_count": 0})


async def _persist(request: Request, req: ChatRequest, result: dict):
    """落 session + audit，不阻塞主链路。"""
    session_store = request.app.state.session_store
    audit_log = request.app.state.audit_log
    tenant_id = req.tenant_id
    session_id = req.session_id

    answer = result.get("answer", "")
    intent = result.get("intent", "")
    confidence = result.get("confidence", 0.0)
    trace = result.get("trace", [])
    created_ticket = result.get("created_ticket", False)

    await session_store.save(
        tenant_id=tenant_id, session_id=session_id, user_id=req.user_id,
        question=req.question, answer=answer,
        intent=intent, confidence=confidence,
    )
    # 多轮历史：仅记录有实际回答的轮次，避免空回复/失败回复污染后续上下文
    if answer and hasattr(session_store, "append_turn"):
        try:
            await session_store.append_turn(tenant_id, session_id, req.question, answer)
        except Exception:
            pass
    await audit_log.record(
        tenant_id=tenant_id, user_id=req.user_id, session_id=session_id,
        question=req.question, intent=intent, confidence=confidence,
        created_ticket=created_ticket, trace=trace,
    )


async def _cache_answer_sources(retriever, tenant_id: str, question: str) -> tuple[list[dict], list[str], dict[str, int]]:
    docs = await retriever._recall_rule(question, tenant_id)
    if not docs:
        return [], [], {}
    texts = await retriever.vector_store.get_text(tenant_id, [d["doc_id"] for d in docs])
    sources = []
    content_versions = {}
    for doc in docs:
        doc_id = doc["doc_id"]
        text = texts.get(doc_id, "")
        doc["text"] = text
        doc["content_version"] = doc.get("content_version", 0) or content_version(text)
        sources.append(doc)
        content_versions[doc_id] = doc["content_version"]
    return sources, [f"[来源{i+1}]" for i in range(len(sources))], content_versions


async def _load_cache_answer(request: Request, req: ChatRequest):
    cache = getattr(request.app.state, "answer_cache", None)
    if cache is None:
        return None, [], [], {}
    source_docs, source_refs, content_versions = await _cache_answer_sources(
        _tenant_retriever(request.app.state, req.tenant_id), req.tenant_id, req.question)
    cached = await cache.get(req.tenant_id, req.question,
                             [d["doc_id"] for d in source_docs], content_versions)
    return cached, source_docs, source_refs, content_versions


async def _run_chat_result(request: Request, req: ChatRequest) -> tuple[dict, bool, list[dict], dict[str, int]]:
    cached, source_docs, source_refs, content_versions = await _load_cache_answer(request, req)
    if cached is not None:
        return {
            "answer": cached.answer, "sources": source_refs, "confidence": cached.confidence,
            "retrieved_docs": source_docs, "tier": "cache",
            "trace": [{"node": "answer_cache", "status": "hit"}],
        }, True, source_docs, content_versions

    # 读取多轮历史（失败不阻塞主链路）后注入初始状态
    history: list[dict] = []
    try:
        session_store = getattr(request.app.state, "session_store", None)
        if session_store is not None and hasattr(session_store, "get_history"):
            history = await session_store.get_history(req.tenant_id, req.session_id)
    except Exception:
        history = []

    from agent.graph import build_graph
    result = await build_graph().compile().ainvoke(
        _build_initial_state(req, request, history=history))
    return result, False, source_docs, content_versions


def _apply_chat_guard(tenant_id: str, result: dict) -> bool:
    has_docs = len(result.get("retrieved_docs", [])) > 0
    out_result = _output_guard.check(result.get("answer", ""), has_docs=has_docs)
    if not out_result.ok:
        ERROR_COUNT.labels(tenant=tenant_id, node="output_guard").inc()
        result["answer"] = ""
        result["need_human"] = True
    return bool(result.get("need_human") and any(
        signal in result.get("question", "").lower()
        for signal in ("转人工", "人工客服", "人工服务")))


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, request: Request):
    # 多租户鉴权：凭证里的 tenant 才是可信值；body tenant 不匹配 403、无凭证 401
    req.tenant_id = await require_tenant(request, req.tenant_id)

    if not await _check_rate_limit(request, req):
        ERROR_COUNT.labels(tenant=req.tenant_id, node="rate_limiter").inc()
        return ChatResponse(answer="", sources=[], confidence=0.0, need_human=True)

    in_result = await _input_guard.check(req.question)
    if not in_result.ok:
        ERROR_COUNT.labels(tenant=req.tenant_id, node="input_guard").inc()
        return ChatResponse(answer="", sources=[], confidence=0.0, need_human=True)

    t0 = time.monotonic()
    result, cached, source_docs, content_versions = await _run_chat_result(request, req)
    result["question"] = req.question
    handoff_requested = _apply_chat_guard(req.tenant_id, result)

    # 全链路 Trace：每个 /chat 请求上报，span 共享同一 trace context
    trace = Trace(user_id=req.user_id, tenant_id=req.tenant_id)
    trace.record("classify_intent", "request",
                 {"question": req.question, "session_id": req.session_id}, {})
    _record_graph_trace(trace, result, req.question)
    trace.report(request.app.state.langfuse)
    LATENCY.labels(tenant=req.tenant_id, node="chat").observe((time.monotonic() - t0) * 1000)
    cache = getattr(request.app.state, "answer_cache", None)
    source_ids = [d["doc_id"] for d in source_docs]
    if cache is not None and result.get("answer") and source_ids:
        try:
            await cache.set(req.tenant_id, req.question, result["answer"], result.get("confidence", 0.0),
                            source_ids, content_versions)
        except Exception as e:
            ERROR_COUNT.labels(tenant=req.tenant_id, node="cache").inc()
            result.setdefault("trace", []).append({"node": "cache", "status": "failed", "reason": str(e)})
    if handoff_requested:
        HUMAN_HANDOFF.labels(tenant=req.tenant_id).inc()
    REQUEST_COUNT.labels(tenant=req.tenant_id, tier=result.get("tier", "none")).inc()
    if cached is not None:
        CACHE_HITS.labels(tenant=req.tenant_id).inc()
    else:
        CACHE_MISSES.labels(tenant=req.tenant_id).inc()

    # 落库（session + audit）
    try:
        await _persist(request, req, result)
    except Exception as e:
        # 落库失败不阻塞用户，记个 trace
        result.setdefault("trace", []).append(
            {"node": "persist", "status": "failed", "reason": str(e)})

    return ChatResponse(
        answer=result.get("answer", ""),
        sources=result.get("sources", []),
        confidence=result.get("confidence", 0.0),
        ticket_no=result.get("ticket_no"),
        need_human=result.get("need_human", False),
        marked_reference=result.get("marked_reference", False),
    )


@router.get("/capabilities")
async def capabilities(request: Request):
    """能力体检：返回对话链路所需的模型/配置是否齐备（无需鉴权，供前端顶部提示）。"""
    from app import capabilities as caps
    return caps.check(request.app.state)


@router.post("/chat/sse")
async def chat_sse(req: ChatRequest, request: Request):
    req.tenant_id = await require_tenant(request, req.tenant_id)

    if not await _check_rate_limit(request, req):
        p = json.dumps({"error": "rate_limited", "done": True}, ensure_ascii=False)
        return StreamingResponse(iter([f"data: {p}\n\n"]), media_type="text/event-stream")

    in_result = await _input_guard.check(req.question)
    if not in_result.ok:
        ERROR_COUNT.labels(tenant=req.tenant_id, node="input_guard").inc()
        p = json.dumps({"error": "input_rejected", "done": True}, ensure_ascii=False)
        return StreamingResponse(iter([f"data: {p}\n\n"]), media_type="text/event-stream")

    # 能力体检：缺模型/配置时直接回结构化错误，而不是让用户看到空消息后"转人工"
    from app import capabilities as caps
    _caps = caps.check(request.app.state)
    if not _caps["ready"]:
        msg = caps.blocking_message(_caps["blockers"])
        p = json.dumps({
            "error": "config_missing",
            "message": msg,
            "missing": _caps["blockers"],
            "done": True,
        }, ensure_ascii=False)
        return StreamingResponse(iter([f"data: {p}\n\n"]), media_type="text/event-stream")

    async def event_stream():
        t0 = time.monotonic()
        result, cached, source_docs, content_versions = await _run_chat_result(request, req)
        result["question"] = req.question
        handoff_requested = _apply_chat_guard(req.tenant_id, result)
        REQUEST_COUNT.labels(tenant=req.tenant_id, tier=result.get("tier", "none")).inc()
        LATENCY.labels(tenant=req.tenant_id, node="chat").observe((time.monotonic() - t0) * 1000)
        if cached is not None:
            CACHE_HITS.labels(tenant=req.tenant_id).inc()
        else:
            CACHE_MISSES.labels(tenant=req.tenant_id).inc()
        cache = getattr(request.app.state, "answer_cache", None)
        if cache is not None and result.get("answer") and source_docs:
            try:
                await cache.set(req.tenant_id, req.question, result["answer"], result.get("confidence", 0.0),
                                [d["doc_id"] for d in source_docs], content_versions)
            except Exception as e:
                ERROR_COUNT.labels(tenant=req.tenant_id, node="cache").inc()
                result.setdefault("trace", []).append({"node": "cache", "status": "failed", "reason": str(e)})
        if handoff_requested:
            HUMAN_HANDOFF.labels(tenant=req.tenant_id).inc()
        trace = Trace(user_id=req.user_id, tenant_id=req.tenant_id)
        trace.record("classify_intent", "request", {"question": req.question}, {})
        _record_graph_trace(trace, result, req.question)
        trace.report(request.app.state.langfuse)

        try:
            await _persist(request, req, result)
        except Exception as e:
            result.setdefault("trace", []).append({"node": "persist", "status": "failed", "reason": str(e)})

        answer = result.get("answer", "")
        # 逐段流式：按句读切分（逗号/句号/换行/分号），长句再按 24 字硬切，
        # 避免前端一次收到整段或只收到两帧（旧的 20 字符二切实际等于假流式）。
        for chunk in _sse_chunks(answer, size=24):
            p = json.dumps({"chunk": chunk, "done": False}, ensure_ascii=False)
            yield f"data: {p}\n\n"
            await asyncio.sleep(0.01)  # 给前端渲染留出节奏，避免瞬间刷完
        done = json.dumps(
            {"chunk": "", "done": True,
             "confidence": result.get("confidence", 0.0),
             "need_human": result.get("need_human", False),
             "sources": result.get("sources", []),
             "ticket_no": result.get("ticket_no")},
            ensure_ascii=False,
        )
        yield f"data: {done}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


class TicketTransitionRequest(BaseModel):
    # 兼容字段：旧调用方可能在 body 里再传一次 ticket_no；权威来源是路径参数，
    # body 里若与路径不一致 → 403（与多租户鉴权同一套"不得越权"原则）
    ticket_no: Optional[str] = None
    status: str
    tenant_id: Optional[str] = None


@router.post("/tickets/{ticket_no}")
async def transition_ticket(ticket_no: str, req: TicketTransitionRequest, request: Request):
    # 多租户鉴权：票据状态流转必须落在可信 tenant 下（凭证缺省 → 401/503，mismatch → 403）
    req.tenant_id = await require_tenant(request, req.tenant_id)
    if req.ticket_no and req.ticket_no != ticket_no:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="ticket_no mismatch")
    store: TicketStore = request.app.state.ticket_store
    try:
        status = await store.transition(req.tenant_id, ticket_no, req.status)
    except LookupError:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="ticket not found")
    except ValueError as e:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "ticket_no": ticket_no, "status": req.status}



@router.get("/tickets")
async def list_tickets(request: Request, status: str = "open"):
    # 列表接口只读 body 不可信参数 → 直接从请求头取可信 tenant
    trusted = await require_tenant(request, None)
    store: TicketStore = request.app.state.ticket_store
    ids = await store.list_open(trusted) if status == "open" else await store.list_ids(trusted)

    rows = []
    for no in ids:
        data = await store.get(trusted, no)
        if not data:
            continue
        if status != "all" and status != "open" and data.get("status") != status:
            continue
        rows.append(_ticket_public(data))
    return {"tickets": rows}


@router.get("/tickets/{ticket_no}")
async def get_ticket(ticket_no: str, request: Request):
    trusted = await require_tenant(request, None)
    store: TicketStore = request.app.state.ticket_store
    data = await store.get(trusted, ticket_no)
    if not data:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="ticket not found")
    history = await store.history(trusted, ticket_no) if hasattr(store, "history") else []
    history = history or _synthesize_history(data)
    return {**_ticket_public(data), "history": history}


def _synthesize_history(data: dict) -> list[dict]:
    """老工单（历史功能上线前创建）没有流转记录时，用时间戳拼出最小时间线。"""
    def _ts(key: str) -> int:
        try:
            return int(data.get(key) or 0)
        except (TypeError, ValueError):
            return 0

    status = data.get("status") or "open"
    out = [{"status": "open", "at": _ts("created_at")}]
    if status != "open":
        out.append({"status": status, "at": _ts("updated_at") or _ts("created_at")})
    return out


def _ticket_public(data: dict) -> dict:
    """工单对外字段白名单：不暴露内部 context 等存储细节。"""
    out = {
        k: data.get(k, "")
        for k in ("user_id", "question", "team", "priority", "status",
                  "created_at", "updated_at", "session_id")
        if data.get(k) is not None
    }
    out["ticket_no"] = data.get("no", "")
    return out


# 延迟导入，避免循环


@router.post("/dev/refresh-token")
async def dev_refresh_token(req: "RefreshTokenRequest", request: Request):
    """dev/内网专用：调用方证明持有合法 secret，换取新签 HMAC 凭证。

    安全设计（方案 1 + 开关）：
      * 只有 settings.allow_dev_token 为真（ALLOW_DEV_TOKEN=true）才挂载生效，否则 404；
      * 必须校验 req.secret 与当前 auth_secret 一致（防外人白嫖 token）；
      * auth_secret 未配置时 503（无签名能力）。
    生产环境应保持 ALLOW_DEV_TOKEN 默认关，本端点不暴露。
    """
    if not getattr(_settings, "allow_dev_token", False):
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="dev token endpoint disabled")
    if not _settings.auth_secret:
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="auth not configured")
    import hmac as _hmac
    if not _hmac.compare_digest(req.secret or "", _settings.auth_secret):
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="secret mismatch")
    tenant = req.tenant_id or "dev"
    token = create_auth_token(_settings.auth_secret, tenant)
    return {"token": token, "tenant_id": tenant}


class RefreshTokenRequest(BaseModel):
    """dev refresh 入参：secret 必须与 auth_secret 一致；tenant 默认 dev。"""
    secret: str
    tenant_id: Optional[str] = "dev"
