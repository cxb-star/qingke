"""P0 归一验证：T1~T4 四个改动同时生效时互不冲突，且共享的不可变行为仍成立。

覆盖：
  1. 依赖清单只新增 python-dotenv>=1.0，其余版本不动；
  2. startup 一次性完成：dotenv 日志 → Langfuse 初始化 → 注入 embed_model → 用
     FakeVectorStore.list_all 构建 rule_index；
  3. 真实 HTTP /chat 链路（TestClient + fakeredis + 桩 LLM）能跑通；
  4. Fake / Pg 两个向量实现的 search 返回字段一致；
  5. Trace.record / Trace.report 的签名与 Langfuse 上报链路正常。
"""
import inspect
import types
import fakeredis.aioredis

import pytest
from fastapi.testclient import TestClient

import app.main as main
from knowledge.retriever import Retriever
from knowledge.vector_store import FakeVectorStore, QdrantVectorStore
from observability.tracer import Trace
from tests._qdrant_stub import StubPoint, StubQdrantClient

EXPECTED_REQUIREMENTS = [
    "fastapi>=0.115",
    "uvicorn>=0.30",
    "langgraph>=0.3",
    "qdrant-client>=1.10",
    "redis>=5.0",
    "httpx>=0.27",
    "prometheus-client>=0.20",
    "langfuse>=4.0",
    "pydantic>=2.0",
    "python-dotenv>=1.0",
]

# 允许在白名单内追加的 dev/test 依赖（方案 A：声明进 requirements.txt）
ALLOWED_EXTRA_REQUIREMENTS = {
    "fakeredis>=2.0",
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
    # 第五批：S3 冷备 SDK（backup_to_s3.py 惰性 import，测试用 sys.modules 注入 stub）
    "boto3>=1.35",
    # 控制面板：/kb/upload 多格式文件上传（FastAPI 表单解析必需依赖）
    "python-multipart>=0.0.9",
}


class _SpyLangfuse:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.calls = []
        self.flushed = False

    def start_observation(self, **kwargs):
        self.calls.append(kwargs)
        return types.SimpleNamespace(end=lambda: None)

    def flush(self):
        self.flushed = True


class _StubEmbed:
    async def embed(self, text: str):
        return [0.1] * 8

    async def aclose(self):
        return None


class _StubLLM:
    async def ainvoke(self, prompt: str) -> str:
        return "根据知识库：退货政策见 [来源1]，7 天无理由。"

    async def aclose(self):
        return None


def test_requirements_only_added_python_dotenv():
    raw = (__import__("pathlib").Path(__file__).resolve().parents[1]
           / "requirements.txt").read_text(encoding="utf-8")
    lines = [ln.strip() for ln in raw.splitlines()
             if ln.strip() and not ln.strip().startswith("#")]
    # 既有 10 行必须原样存在（内容锁定，防止乱删/乱改）
    for expected in EXPECTED_REQUIREMENTS:
        assert expected in lines, f"requirements 缺失既有依赖: {expected}"
    # 新增行只能来自白名单（方案 A：fakeredis/pytest/pytest-asyncio 声明进运行文件）
    for line in lines:
        assert line in EXPECTED_REQUIREMENTS or line in ALLOWED_EXTRA_REQUIREMENTS, \
            f"requirements 出现未授权依赖: {line}"


@pytest.fixture
def wired_app(monkeypatch):
    """把外部依赖全部替换为可控桩，但保留真实 startup/shutdown 流程。"""
    vs = FakeVectorStore()
    vs.add_docs("default", {
        "d1": {"text": "退货政策：7 天无理由", "metadata": {"keyword": "退货"}, "embedding": [0.1]},
    })
    created = []

    def _langfuse(**kwargs):
        client = _SpyLangfuse(**kwargs)
        created.append(client)
        return client

    from app.auth import create_auth_token as _create_auth_token

    monkeypatch.setattr(main, "get_vector_store",
                        lambda settings, embed_model=None: vs)
    monkeypatch.setattr(
        main, "_get_redis",
        lambda: fakeredis.aioredis.FakeRedis(decode_responses=True))
    monkeypatch.setattr(main, "build_embedding", lambda: _StubEmbed())
    monkeypatch.setattr(main, "Langfuse", _langfuse)
    monkeypatch.setattr(main.settings, "langfuse_public_key", "pk-lf-test")
    monkeypatch.setattr(main.settings, "langfuse_secret_key", "sk-lf-test")
    # 启用鉴权：与默认 HMAC verifier 配套的签名密钥（多租户鉴权任务）
    monkeypatch.setattr(main.settings, "auth_secret", "test-secret")

    with TestClient(main.app) as client:
        main.app.state.llm = _StubLLM()
        auth = _create_auth_token("test-secret", "default")
        yield client, vs, created, auth


def test_unified_startup_and_chat_flow(wired_app):
    client, vs, created, auth = wired_app

    # startup 三件事同时生效（dotenv 日志由 tests/test_t1_dotenv.py 单独断言）
    assert main.app.state.langfuse is created[0]
    assert created[0].kwargs == {"public_key": "pk-lf-test", "secret_key": "sk-lf-test"}
    assert main.app.state.retriever.embed == main.app.state.embed.embed
    assert main.app.state.retriever.rule_index == {"default:退货": ["d1"]}

    # 真实 HTTP 链路
    resp = client.post("/chat", json={
        "user_id": "u1", "tenant_id": "default",
        "session_id": "s1", "question": "我要退货",
    }, headers={"Authorization": f"Bearer {auth}"})
    assert resp.status_code == 200
    body = resp.json()
    assert "退货" in body["answer"]
    # 注：sources 在 graph 里是 add reducer，generate 节点会再次合并（既有行为，P0 未改动）
    assert "[来源1]" in body["sources"]
    assert body["confidence"] == 1.0


from app.auth import create_auth_token

def test_chat_auth_gates_tenant(wired_app):
    client, vs, created, auth = wired_app
    body = {"user_id": "u1", "tenant_id": "default", "session_id": "s1", "question": "我要退货"}
    assert client.post("/chat", json=body).status_code == 401
    bad = create_auth_token("test-secret", "other-tenant")
    assert client.post("/chat", json=body, headers={"Authorization": f"Bearer {bad}"}).status_code == 403
    ok = client.post("/chat", json=body, headers={"Authorization": f"Bearer {auth}"})
    assert ok.status_code == 200


@pytest.mark.asyncio
async def test_fake_and_qdrant_search_same_contract(monkeypatch):
    fake = FakeVectorStore()
    fake.add_docs("t1", {"d1": {"text": "退货政策", "embedding": [1.0, 0.0]}})

    stub = StubQdrantClient(
        points=[StubPoint("p1", 1.0, {"doc_id": "d1", "text": "退货政策"})],
        exists=True,
    )
    qdrant = QdrantVectorStore("http://stub", client=stub,
                               embed_model=lambda q: [1.0, 0.0])

    fake_res = await fake.search("退货", "t1")
    qdrant_res = await qdrant.search("退货", "t1")
    await qdrant.aclose()

    # 控制面板升级：两个实现都补了 content_version（供缓存失效/版本一致性判断），
    # 契约字段集合同步为四字段，仍要求 Fake 与 Qdrant 完全一致。
    assert set(fake_res[0]) == set(qdrant_res[0]) == {"id", "score", "text", "content_version"}
    assert fake_res[0]["id"] == qdrant_res[0]["id"] == "d1"


def test_shared_immutable_interfaces_intact():
    search_sig = inspect.signature(QdrantVectorStore.search)
    assert list(search_sig.parameters) == ["self", "query", "tenant_id", "n"]
    assert search_sig.parameters["n"].default == 4
    assert search_sig.return_annotation == "list[dict]"

    report_sig = inspect.signature(Trace.report)
    assert list(report_sig.parameters) == ["self", "langfuse"]
    assert report_sig.parameters["langfuse"].default is None

    record_sig = inspect.signature(Trace.record)
    assert list(record_sig.parameters) == ["self", "node_name", "tier", "input_", "output", "status"]
    assert record_sig.parameters["status"].default == "success"


def test_trace_report_uses_startup_langfuse_client(wired_app):
    client, vs, created, _auth = wired_app
    trace = Trace(user_id="u1", tenant_id="default")
    trace.record("classify_intent", "rule", {"q": "退货"}, {"intent": "auto"})
    trace.report(main.app.state.langfuse)
    assert len(created[0].calls) == 1
    assert created[0].calls[0]["name"] == "classify_intent"
    assert created[0].calls[0]["trace_context"]["trace_id"] == trace.trace_id.replace("-", "")
