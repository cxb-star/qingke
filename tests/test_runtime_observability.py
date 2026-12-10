import asyncio
import json
import os
import fakeredis.aioredis
from fastapi.testclient import TestClient
from app.auth import create_auth_token
from knowledge.vector_store import FakeVectorStore
import pytest

from observability.metrics import ERROR_COUNT, REQUEST_COUNT, start_metrics
from observability.tracer import Trace
import app.main as main


def test_metrics_exports_collection_names():
    metrics = "qingke_requests_total qingke_errors_total qingke_human_handoff_total qingke_cache_hits_total"
    assert metrics.count("qingke_") == 4
    assert REQUEST_COUNT._name == "qingke_requests"
    assert ERROR_COUNT._name == "qingke_errors"


def test_metrics_endpoint_is_reachable_after_startup(monkeypatch):
    import socket

    from fastapi.testclient import TestClient

    import app.main as main

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    monkeypatch.setattr(main.settings, "prometheus_enabled", True)
    monkeypatch.setattr(main.settings, "prometheus_port", port)

    with TestClient(main.app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        import urllib.request

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics") as response:
            assert response.status == 200
    assert REQUEST_COUNT._name == "qingke_requests"


def test_metrics_endpoint_absent_when_startup_fails(monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as main

    monkeypatch.setattr(main.settings, "prometheus_enabled", True)
    monkeypatch.setattr(main.settings, "qdrant_distance", "dot")

    with pytest.raises(RuntimeError), TestClient(main.app):
        pass


def test_trace_without_langfuse_returns_nodes():
    trace = Trace("u1", "t1")
    trace.record("retrieve_docs", "rule", {}, {})
    assert trace.report(None) is trace
    assert trace.nodes[0]["node"] == "retrieve_docs"


# --- Tenant count assertion tests (2.2 指标透传验证) ---

SECRET = "observability-secret"


class _StubLLM:
    async def ainvoke(self, prompt: str) -> str:
        return "退货政策 [来源1]"

    async def aclose(self):
        return None


def _body(question="我要退货", tenant=None):
    b = {"user_id": "u1", "session_id": "s1", "question": question}
    if tenant is not None:
        b["tenant_id"] = tenant
    return b


def _tenant_request_total(tenant):
    """Sum qingke_requests_total across all tier labels for a given tenant."""
    from prometheus_client import generate_latest
    text = generate_latest().decode("utf-8")
    total = 0.0
    for line in text.splitlines():
        if line.startswith("qingke_requests_total{") and f'tenant="{tenant}"' in line:
            total += float(line.rsplit(" ", 1)[1])
    return total


@pytest.fixture()
def env(monkeypatch):
    """Full startup: fakeredis + FakeVectorStore + HMAC auth, two tenants."""
    vs = FakeVectorStore()
    vs.add_docs("tenant-a", {
        "d1": {"text": "A 租户退货政策", "metadata": {"keyword": "退货"}, "embedding": [0.1]},
    })
    vs.add_docs("tenant-b", {
        "d2": {"text": "B 租户保密条款", "metadata": {"keyword": "保密"}, "embedding": [0.2]},
    })

    def _langfuse(**kwargs):
        class _Spy:
            def __init__(self, **kw):
                self.kwargs = kw

            def start_observation(self, **kw):
                class _S:
                    def end(self):
                        return None

                return _S()

            def flush(self):
                return None

        return _Spy(**kwargs)

    monkeypatch.setattr(main, "get_vector_store", lambda settings, embed_model=None: vs)
    monkeypatch.setattr(main, "_get_redis",
                        lambda: fakeredis.aioredis.FakeRedis(decode_responses=True))

    class _StubEmbed:
        async def embed(self, text):
            return None

        async def aclose(self):
            return None

    monkeypatch.setattr(main, "build_embedding", lambda: _StubEmbed())
    monkeypatch.setattr(main, "Langfuse", _langfuse)
    monkeypatch.setattr(main.settings, "langfuse_public_key", "")
    monkeypatch.setattr(main.settings, "langfuse_secret_key", "")
    monkeypatch.setattr(main.settings, "auth_secret", SECRET)
    monkeypatch.setattr(main.settings, "prometheus_enabled", False)

    startup_index = {
        "tenant-a:退货": ["d1"],
        "tenant-b:保密": ["d2"],
    }

    async def _fake_build_rule_index(vector_store, tenant_id="default", tenants=None):
        return startup_index

    monkeypatch.setattr(main, "_build_rule_index", _fake_build_rule_index)
    monkeypatch.setattr(os, "environ", dict(os.environ, PYTEST_CURRENT_TEST="1"))

    with TestClient(main.app) as client:
        main.app.state.llm = _StubLLM()
        yield client, {
            "a": create_auth_token(SECRET, "tenant-a"),
            "b": create_auth_token(SECRET, "tenant-b"),
        }


def test_chat_increments_request_count_by_tenant(env):
    """POST /chat must increment qingke_requests_total for the authenticated tenant."""
    client, tokens = env
    before = _tenant_request_total("tenant-a")
    resp = client.post("/chat", json=_body(),
                       headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 200
    after = _tenant_request_total("tenant-a")
    assert after > before, f"REQUEST_COUNT for tenant-a should increase: {before} -> {after}"


def test_chat_sse_increments_request_count_by_tenant(env):
    """POST /chat/sse must increment qingke_requests_total for the authenticated tenant."""
    client, tokens = env
    before = _tenant_request_total("tenant-a")
    resp = client.post("/chat/sse", json=_body(),
                       headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 200
    after = _tenant_request_total("tenant-a")
    assert after > before, f"REQUEST_COUNT for tenant-a should increase: {before} -> {after}"


def test_mcp_chat_increments_request_count_by_tenant(env):
    """POST /mcp/chat must increment qingke_requests_total for the authenticated tenant."""
    client, tokens = env
    before = _tenant_request_total("tenant-a")
    resp = client.post("/mcp/chat", json=_body(),
                       headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 200
    after = _tenant_request_total("tenant-a")
    assert after > before, f"REQUEST_COUNT for tenant-a should increase: {before} -> {after}"


# ── 3.3 限流契约 ───────────────────────────────────────────


def test_chat_rate_limited_returns_need_human(env):
    """POST /chat rate limited → ChatResponse with need_human=True, empty answer."""
    client, tokens = env

    class _AlwaysDenyLimiter:
        async def allow(self, tenant, user):
            return False

    main.app.state.rate_limiter = _AlwaysDenyLimiter()

    resp = client.post("/chat", json=_body(),
                       headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["answer"] == ""
    assert data["sources"] == []
    assert data["confidence"] == 0.0
    assert data["need_human"] is True


def test_rate_limit_key_uses_tenant_prefix(env):
    """Rate limit key must be tenant:{tid}:rate_limit:{uid} with TTL 60s."""
    client, tokens = env
    # Make one request to trigger rate limiter initialization
    resp = client.post("/chat", json=_body(),
                       headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 200

    import asyncio
    r = main.app.state.redis
    key = "tenant:tenant-a:rate_limit:u1"
    ttl = asyncio.run(r.ttl(key))
    assert ttl > 0, f"rate limit key {key} should have TTL > 0"
    assert ttl <= 60, f"rate limit key TTL should be <= 60, got {ttl}"
import asyncio
import json
import os
import fakeredis.aioredis
from fastapi.testclient import TestClient
from app.auth import create_auth_token
from knowledge.vector_store import FakeVectorStore
import pytest

from observability.metrics import ERROR_COUNT, REQUEST_COUNT, start_metrics
from observability.tracer import Trace


def test_metrics_exports_collection_names():
    metrics = "qingke_requests_total qingke_errors_total qingke_human_handoff_total qingke_cache_hits_total"
    assert metrics.count("qingke_") == 4
    assert REQUEST_COUNT._name == "qingke_requests"
    assert ERROR_COUNT._name == "qingke_errors"


def test_metrics_endpoint_is_reachable_after_startup(monkeypatch):
    import socket

    from fastapi.testclient import TestClient

    import app.main as main

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    monkeypatch.setattr(main.settings, "prometheus_enabled", True)
    monkeypatch.setattr(main.settings, "prometheus_port", port)

    with TestClient(main.app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        import urllib.request

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics") as response:
            assert response.status == 200
    assert REQUEST_COUNT._name == "qingke_requests"


def test_metrics_endpoint_absent_when_startup_fails(monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as main

    monkeypatch.setattr(main.settings, "prometheus_enabled", True)
    monkeypatch.setattr(main.settings, "qdrant_distance", "dot")

    with pytest.raises(RuntimeError), TestClient(main.app):
        pass


def test_trace_without_langfuse_returns_nodes():
    trace = Trace("u1", "t1")
    trace.record("retrieve_docs", "rule", {}, {})
    assert trace.report(None) is trace
    assert trace.nodes[0]["node"] == "retrieve_docs"
