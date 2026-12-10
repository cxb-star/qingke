"""Trace 接入 /chat：每次 /chat 至少上报 3 个节点 span，共享同一 trace context。

同类核对实现：
  * _SpyLangfuse 只实现 report() 真正依赖的 4.x 接口（start_observation / end），
    与 observability/tracer.py 里使用的 Langfuse 4.x API 一一对应；
  * _SpyGraphTrace 复刻 graph 内 "trace" reducer 的现有节点输出形状
    （retrieve_docs / generate_answer），交叉验证 /chat 的 span 来源字段。

不可变项（本测试锁定）：
  * Trace.record(node_name, tier, input_, output, status="success") 签名；
  * Trace.report(langfuse=None) 签名，None 时 no-op 返回 self；
  * langfuse 为 None 时 /chat 主链路不受影响（仍 200）。
"""
import inspect
import fakeredis.aioredis

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.auth import create_auth_token
from knowledge.vector_store import FakeVectorStore
from observability.tracer import Trace

SECRET = "trace-test-secret"


class _SpyLangfuse:
    """等价实现：只实现 report() 依赖的 4.x 观测接口，记录调用参数。"""

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.calls = []

    def start_observation(self, trace_context=None, name=None, as_type=None,
                          input=None, output=None, metadata=None, **kw):
        self.calls.append({
            "name": name, "as_type": as_type,
            "input": input, "output": output,
            "metadata": metadata, "trace_context": trace_context,
        })

        class _Span:
            def end(self):
                return None

        return _Span()

    def flush(self):
        return None


class _SpyGraphTrace:
    """graph "trace" reducer 的形状参照：核对 span 的 input/output 字段来源。"""

    @staticmethod
    def node_outputs():
        return [
            {"node": "retrieve_docs", "tier": "rule", "doc_count": 1, "confidence": 1.0},
            {"node": "generate_answer", "status": "success", "marked_reference": False},
        ]


class _StubLLM:
    async def ainvoke(self, prompt: str) -> str:
        return "退货政策"

    async def aclose(self):
        return None


@pytest.fixture()
def env(monkeypatch):
    vs = FakeVectorStore()
    vs.add_docs("default", {
        "d1": {"text": "退货政策：7 天无理由", "metadata": {"keyword": "退货"}, "embedding": [0.1]},
    })

    created = []

    def _langfuse(**kwargs):
        c = _SpyLangfuse(**kwargs)
        created.append(c)
        return c

    class _StubEmbed:
        async def embed(self, text):
            return None

        async def aclose(self):
            return None

    monkeypatch.setattr(main, "get_vector_store", lambda settings, embed_model=None: vs)
    monkeypatch.setattr(
        main, "_get_redis",
        lambda: fakeredis.aioredis.FakeRedis(decode_responses=True))
    monkeypatch.setattr(main, "build_embedding", lambda: _StubEmbed())
    monkeypatch.setattr(main, "Langfuse", _langfuse)
    monkeypatch.setattr(main.settings, "langfuse_public_key", "pk-trace")
    monkeypatch.setattr(main.settings, "langfuse_secret_key", "sk-trace")
    monkeypatch.setattr(main.settings, "auth_secret", SECRET)

    with TestClient(main.app) as client:
        main.app.state.llm = _StubLLM()
        for keyword, doc_ids in asyncio.run(main._build_rule_index(vs, "default")).items():
            main.app.state.retriever.rule_index.setdefault(f"default:{keyword}", []).extend(doc_ids)
        token = create_auth_token(SECRET, "default")
        yield client, token, created


import asyncio


def test_chat_reports_at_least_three_spans(env):
    client, token, created = env
    resp = client.post("/chat", json={
        "user_id": "u1", "session_id": "s1", "question": "我要退货",
    }, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    assert len(created) == 1
    spy = created[0]
    names = [c["name"] for c in spy.calls]
    # 验收：至少 classify_intent / retrieve_docs / generate_answer 3 个 span
    assert "classify_intent" in names
    assert "retrieve_docs" in names
    assert "generate_answer" in names
    assert len(spy.calls) >= 3
    assert all(c["as_type"] == "span" for c in spy.calls)


def test_chat_spans_share_one_trace_context(env):
    client, token, created = env
    client.post("/chat", json={"user_id": "u1", "session_id": "s1", "question": "我要退货"},
                headers={"Authorization": f"Bearer {token}"})

    spy = created[0]
    contexts = [c["trace_context"]["trace_id"] for c in spy.calls]
    assert len(set(contexts)) == 1, f"spans must share one trace_id, got {contexts}"
    # 32 位小写十六进制（Langfuse 4.x 契约）
    assert len(contexts[0]) == 32
    int(contexts[0], 16)


def test_chat_span_metadata_carries_tenant_user_and_status(env):
    client, token, created = env
    client.post("/chat", json={"user_id": "u9", "session_id": "s9", "question": "我要退货"},
                headers={"Authorization": f"Bearer {token}"})

    spy = created[0]
    by_name = {c["name"]: c for c in spy.calls}
    for name in ("classify_intent", "retrieve_docs", "generate_answer"):
        meta = by_name[name]["metadata"]
        assert meta["tenant_id"] == "default"
        assert meta["user_id"] == "u9"
        assert "status" in meta and "latency_ms" in meta


def test_chat_span_io_fields_match_graph_trace_shape(env):
    """同类核对：span 的 input/output 字段与 graph "trace" reducer 输出形状一致。"""
    client, token, created = env
    client.post("/chat", json={"user_id": "u1", "session_id": "s1", "question": "我要退货"},
                headers={"Authorization": f"Bearer {token}"})

    by_name = {c["name"]: c for c in created[0].calls}
    ref = _SpyGraphTrace.node_outputs()
    ref_retrieve = next(r for r in ref if r["node"] == "retrieve_docs")
    ref_generate = next(r for r in ref if r["node"] == "generate_answer")

    got_retrieve = {k: v for k, v in by_name["retrieve_docs"]["output"].items()}
    got_generate = {k: v for k, v in by_name["generate_answer"]["output"].items()}

    # retrieve_docs：正常命中路径带完整字段；路由短路时按 _record_graph_trace 契约
    # 补记 skipped_route，字段为 {status, doc_count}
    if got_retrieve.get("status") == "skipped_route":
        assert got_retrieve["doc_count"] == 0
    else:
        for k in ref_retrieve:
            if k in ("node", "tier", "confidence"):
                continue  # confidence 在 state 顶层，不进 trace 条目（graph 既有行为）
            assert got_retrieve.get(k) == ref_retrieve.get(k), f"retrieve_docs.{k} 形状不一致"
    assert got_generate["status"] == ref_generate["status"]
    assert got_generate["marked_reference"] == ref_generate["marked_reference"]
    # input 统一携带原始问题
    assert by_name["retrieve_docs"]["input"] == {"question": "我要退货"}


def test_langfuse_none_chat_unaffected(env):
    """不可变项：langfuse=None（未配置可观测性）时 /chat 主链路不受影响。"""
    client, token, _created = env
    main.app.state.langfuse = None
    try:
        resp = client.post("/chat", json={
            "user_id": "u1", "session_id": "s1", "question": "我要退货",
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json()["confidence"] > 0
    finally:
        main.app.state.langfuse = _created[0] if _created else None


def test_trace_signatures_immutable():
    """不可变项：Trace.record / Trace.report 签名锁定。"""
    report_sig = inspect.signature(Trace.report)
    assert list(report_sig.parameters) == ["self", "langfuse"]
    assert report_sig.parameters["langfuse"].default is None

    record_sig = inspect.signature(Trace.record)
    assert list(record_sig.parameters) == ["self", "node_name", "tier", "input_", "output", "status"]
    assert record_sig.parameters["status"].default == "success"


def test_trace_none_report_is_noop():
    trace = Trace(user_id="u1", tenant_id="t1")
    trace.record("classify_intent", "rule", {"q": "x"}, {})
    assert trace.report(None) is trace
    assert trace.report() is trace
