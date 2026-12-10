"""T4 · tracer.report() 适配 Langfuse 4.x，并在 startup 初始化 app.state.langfuse。

事实基线（已于本机核对，langfuse==4.18.0）：
  * ``Langfuse`` 实例没有 ``trace()`` 方法（``hasattr(Langfuse, "trace") is False``）；
  * 4.x 的观测模型是 OTEL：``start_observation(name=..., trace_context={"trace_id": ...})``
    创建 span，同一 trace_id 的 span 归入同一条 trace。

不可变行为：
  * ``Trace.record(node_name, tier, input_, output, status="success")`` 接口；
  * ``Trace.report(langfuse)`` 签名（langfuse 可缺省为 None），返回 self。

交叉验证：除了 spy 客户端，还使用真实 Langfuse 4.x 客户端 + InMemorySpanExporter
（不联网）核对导出的 span 名称、trace_id、input/output/metadata。
"""
import inspect
import json
from uuid import UUID

import pytest

from observability.tracer import Trace


class _SpySpan:
    def __init__(self):
        self.ended = False

    def end(self):
        self.ended = True


class _SpyLangfuse:
    """等价实现：只实现 report() 依赖的 4.x 接口，用于核对调用参数。"""

    def __init__(self):
        self.calls: list[dict] = []
        self.spans: list[_SpySpan] = []

    def start_observation(self, **kwargs):
        self.calls.append(kwargs)
        span = _SpySpan()
        self.spans.append(span)
        return span


def _trace_with_nodes() -> Trace:
    trace = Trace(user_id="u1", tenant_id="t1")
    trace.record("classify_intent", "rule", {"q": "退货"}, {"intent": "auto"})
    trace.record("retrieve_docs", "vector", {"q": "退货"}, {"docs": 2}, status="success")
    return trace


# ── 接口不可变 ────────────────────────────────────────────────


def test_installed_langfuse_supports_4x_api():
    """requirements 声明 >=4.0 后，运行环境必须真的具备 4.x 观测接口。"""
    from importlib.metadata import version

    from langfuse import Langfuse

    parts = tuple(int(p) for p in version("langfuse").split(".")[:2])
    assert parts >= (4, 0), f"已安装 langfuse {version('langfuse')}，不满足 >=4.0"
    assert hasattr(Langfuse, "start_observation")


def test_report_signature_unchanged():
    params = list(inspect.signature(Trace.report).parameters.values())
    assert [p.name for p in params] == ["self", "langfuse"]
    assert params[1].default is None


def test_record_contract_unchanged():
    trace = Trace(user_id="u1", tenant_id="t1")
    trace.record("generate_answer", "llm", {"q": "q"}, {"a": "a"}, status="failed")
    assert len(trace.nodes) == 1
    node = trace.nodes[0]
    assert set(node) == {"trace_id", "node", "tier", "input", "output", "status", "latency_ms"}
    assert node["trace_id"] == trace.trace_id
    assert node["node"] == "generate_answer"
    assert node["tier"] == "llm"
    assert node["status"] == "failed"
    assert isinstance(node["latency_ms"], int)


# ── report() 行为 ──────────────────────────────────────────────


def test_report_none_is_noop_and_returns_self():
    trace = _trace_with_nodes()
    assert trace.report(None) is trace
    assert trace.report() is trace
    assert len(trace.nodes) == 2


def test_report_creates_one_span_per_node_with_shared_trace_context():
    trace = _trace_with_nodes()
    spy = _SpyLangfuse()

    assert trace.report(spy) is trace

    assert len(spy.calls) == 2
    assert [c["name"] for c in spy.calls] == ["classify_intent", "retrieve_docs"]
    assert all(c["as_type"] == "span" for c in spy.calls)
    assert all(s.ended for s in spy.spans)

    expected_trace_id = trace.trace_id.replace("-", "")
    for call in spy.calls:
        ctx = call["trace_context"]
        assert ctx["trace_id"] == expected_trace_id
        UUID(hex=expected_trace_id)  # uuid4 去横线后必须是合法 32 位十六进制
        assert call["metadata"]["tenant_id"] == "t1"
        assert call["metadata"]["user_id"] == "u1"

    assert spy.calls[0]["input"] == {"q": "退货"}
    assert spy.calls[0]["output"] == {"intent": "auto"}
    assert spy.calls[0]["metadata"]["tier"] == "rule"
    assert spy.calls[0]["metadata"]["status"] == "success"
    assert spy.calls[1]["metadata"]["tier"] == "vector"


def test_report_uses_real_langfuse_4x_sdk_offline():
    """真实 SDK 对照：用 InMemorySpanExporter 验证 4.x 导出链路，不访问网络。"""
    from langfuse import Langfuse
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    client = Langfuse(public_key="pk-lf-test", secret_key="sk-lf-test",
                      host="http://127.0.0.1:9", span_exporter=exporter)
    try:
        trace = _trace_with_nodes()
        trace.report(client)
        client.flush()

        spans = exporter.get_finished_spans()
        assert len(spans) == 2
        assert [s.name for s in spans] == ["classify_intent", "retrieve_docs"]
        expected_trace_id = trace.trace_id.replace("-", "")
        assert all(format(s.context.trace_id, "032x") == expected_trace_id for s in spans)

        first = dict(spans[0].attributes or {})
        assert first["langfuse.observation.type"] == "span"
        assert first["langfuse.observation.metadata.tenant_id"] == "t1"
        assert first["langfuse.observation.metadata.tier"] == "rule"
        assert json.loads(first["langfuse.observation.input"]) == {"q": "退货"}
        assert json.loads(first["langfuse.observation.output"]) == {"intent": "auto"}
    finally:
        client.shutdown()


# ── startup 集成 ───────────────────────────────────────────────


class _SpyClient:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.flushed = False

    def flush(self):
        self.flushed = True


@pytest.mark.asyncio
async def test_startup_initializes_langfuse_with_settings(monkeypatch):
    import app.main as main

    created = []

    def _factory(**kwargs):
        client = _SpyClient(**kwargs)
        created.append(client)
        return client

    monkeypatch.setattr(main, "Langfuse", _factory)
    monkeypatch.setattr(main.settings, "langfuse_public_key", "pk-lf-test")
    monkeypatch.setattr(main.settings, "langfuse_secret_key", "sk-lf-test")
    monkeypatch.setattr(main.settings, "vector_backend", "fake")
    monkeypatch.setattr(main.settings, "qdrant_url", "")

    await main.startup()
    try:
        assert main.app.state.langfuse is created[0]
        assert created[0].kwargs == {"public_key": "pk-lf-test", "secret_key": "sk-lf-test"}
    finally:
        await main.shutdown()

    assert created[0].flushed, "shutdown 应 flush Langfuse 缓冲"


@pytest.mark.asyncio
async def test_startup_langfuse_is_none_without_keys(monkeypatch):
    import app.main as main

    monkeypatch.setattr(main.settings, "langfuse_public_key", "")
    monkeypatch.setattr(main.settings, "langfuse_secret_key", "")
    monkeypatch.setattr(main.settings, "vector_backend", "fake")
    monkeypatch.setattr(main.settings, "qdrant_url", "")

    await main.startup()
    try:
        assert main.app.state.langfuse is None
    finally:
        await main.shutdown()
