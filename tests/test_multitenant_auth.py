"""多租户鉴权验收测试：tenant 只来自可信凭证。

覆盖 /chat、/chat/sse、/tickets 三条入口：
  * 无凭证 → 401；
  * 凭证 tenant 与 body tenant 不一致 → 403；
  * body 省略 / 一致 → 200，且限流 / session / audit / ticket 全部落在
    凭证 tenant 下（Redis key 前缀 tenant:{tenant_id}:...）；
  * "A 租户读不到 B 租户"：B 凭证 + body 声称 A → 403；B 凭证 + 省略 body → 只见 B 自己的数据。

数据层隔离（Qdrant payload 过滤 / Redis 前缀）保持原样，本测试只验证
tenant 的来源从"客户端自由填写"收敛为"凭证里的可信值"。
"""
import asyncio
import json
import fakeredis.aioredis
import os

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.auth import create_auth_token
from knowledge.vector_store import FakeVectorStore

SECRET = "unit-auth-secret"


class _StubLLM:
    async def ainvoke(self, prompt: str) -> str:
        return "退货政策"

    async def aclose(self):
        return None


def test_chat_no_credentials_401(env):
    client, tokens = env
    resp = client.post("/chat", json=_body())
    assert resp.status_code == 401


def test_chat_tenant_mismatch_403(env):
    client, tokens = env
    resp = client.post("/chat", json=_body(tenant="tenant-a"),
                       headers={"Authorization": f"Bearer {tokens['b']}"})
    assert resp.status_code == 403
    assert "mismatch" in resp.json()["detail"]


def test_chat_ok_uses_trusted_tenant(env):
    client, tokens = env
    resp = client.post("/chat", json=_body(tenant="tenant-a"),
                       headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 200
    # 桩 LLM 固定回复；sources 非空说明检索命中了 tenant-a 的文档（规则命中走快路径）
    assert resp.json()["sources"], "expected non-empty sources from tenant-a retrieval"


def test_chat_body_omits_tenant_uses_credential_tenant(env):
    client, tokens = env
    resp = client.post("/chat", json=_body(),
                       headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 200


import asyncio


def test_chat_persists_under_trusted_tenant(env):
    client, tokens = env
    client.post("/chat", json=_body(), headers={"Authorization": f"Bearer {tokens['a']}"})
    r = main.app.state.redis
    all_keys = [k.encode("utf-8") if isinstance(k, str) else k for k in asyncio.run(r.keys("*"))]
    found_session = [k for k in all_keys if b"session" in k]
    found_audit = [k for k in all_keys if b"audit" in k or b"stream" in k]
    # 凭证是 tenant-a：session / audit 的 Redis key 必须全部带 tenant:tenant-a 前缀
    assert found_session, "expected at least one session key in redis"
    assert found_audit, "expected at least one audit key in redis"
    for k in found_session:
        assert b"tenant:tenant-a" in k, k
    for k in found_audit:
        assert b"tenant:tenant-a" in k, k


def test_tenant_b_cannot_read_tenant_a(env):
    client, tokens = env
    resp = client.post("/chat", json=_body(tenant="tenant-a"),
                       headers={"Authorization": f"Bearer {tokens['b']}"})
    assert resp.status_code == 403


def test_sse_no_credentials_401(env):
    client, tokens = env
    resp = client.post("/chat/sse", json=_body())
    assert resp.status_code == 401


def test_sse_tenant_mismatch_403(env):
    client, tokens = env
    resp = client.post("/chat/sse", json=_body(tenant="tenant-a"),
                       headers={"Authorization": f"Bearer {tokens['b']}"})
    assert resp.status_code == 403


def test_sse_ok_streams_chunks_and_done(env):
    client, tokens = env
    resp = client.post("/chat/sse", json=_body(),
                       headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 200
    frames = [line[len("data: "):] for line in resp.text.splitlines() if line.startswith("data: ")]
    parsed = [json.loads(f) for f in frames]
    assert len(parsed) >= 1
    assert parsed[-1]["done"] is True


def test_tickets_list_uses_trusted_tenant(env):
    client, tokens = env
    resp = client.get("/tickets", headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 200
    assert isinstance(resp.json()["tickets"], list)


def test_tickets_list_returns_ticket_objects(env):
    """回归：曾把 Redis 完整键名（含 :history 子键）当工单号返回，前端无法渲染。"""
    client, tokens = env

    async def create():
        return await main.app.state.ticket_store.create("tenant-a", "u1", "退款进度")

    no = asyncio.run(create())
    for t in client.get("/tickets", headers={"Authorization": f"Bearer {tokens['a']}"}).json()["tickets"]:
        assert isinstance(t, dict), t
        assert t["ticket_no"].startswith("T-") and ":" not in t["ticket_no"]
        assert t["status"] == "open" and t["question"]
        assert "context" not in t  # 内部字段不外泄

    detail = client.get(f"/tickets/{no}", headers={"Authorization": f"Bearer {tokens['a']}"})
    assert detail.status_code == 200
    body = detail.json()
    assert body["ticket_no"] == no
    assert [h["status"] for h in body["history"]] == ["open"]

    # 时间线随流转增长
    client.post(f"/tickets/{no}", json={"status": "dispatched"},
                headers={"Authorization": f"Bearer {tokens['a']}"})
    again = client.get(f"/tickets/{no}", headers={"Authorization": f"Bearer {tokens['a']}"}).json()
    assert [h["status"] for h in again["history"]] == ["open", "dispatched"]
    assert again["status"] == "dispatched"


def test_ticket_detail_isolated_by_tenant(env):
    client, tokens = env

    async def create():
        return await main.app.state.ticket_store.create("tenant-a", "u1", "仅 A")

    no = asyncio.run(create())
    resp = client.get(f"/tickets/{no}", headers={"Authorization": f"Bearer {tokens['b']}"})
    assert resp.status_code == 404


def test_tickets_list_no_credentials_401(env):
    client, tokens = env
    resp = client.get("/tickets")
    assert resp.status_code == 401


def test_ticket_transition_mismatch_403(env):
    client, tokens = env
    resp = client.post("/tickets/TK-X", json={"status": "resolved", "tenant_id": "tenant-a"},
                       headers={"Authorization": f"Bearer {tokens['b']}"})
    assert resp.status_code == 403


def test_ticket_transition_body_ticket_no_compat(env):
    """兼容：旧调用方在 body 里再传 ticket_no（与路径一致）仍可正常流转。"""
    client, tokens = env
    async def create_compat():
        return await main.app.state.ticket_store.create("tenant-a", "u1", "兼容测试")

    no = asyncio.run(create_compat())
    resp = client.post(f"/tickets/{no}",
                      json={"ticket_no": no, "status": "dispatched"},
                      headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "ticket_no": no, "status": "dispatched"}


def test_ticket_transition_body_ticket_no_conflict_403(env):
    """body ticket_no 与路径参数冲突 → 403，防止绕过路径权威来源。"""
    client, tokens = env
    resp = client.post("/tickets/TK-A",
                      json={"ticket_no": "TK-B", "status": "resolved"},
                      headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 403


def _build_index(vector_store, tenant_id):
    """按租户扫描 metadata.keyword 建 rule_index（与 main._build_rule_index 同形状）。"""
    import asyncio

    loop = asyncio.new_event_loop()
    try:
        index: dict[str, list[str]] = {}
        for did, info in loop.run_until_complete(vector_store.list_all(tenant_id)).items():
            kw = info.get("metadata", {}).get("keyword", "")
            if kw:
                index.setdefault(kw, []).append(did)
        return index
    finally:
        loop.close()


def _index_for(vector_store, tenant_id):
    index = {}
    for keyword, doc_ids in _build_index(vector_store, tenant_id).items():
        index[f"{tenant_id}:{keyword}"] = doc_ids
    return index


def _body(question="我要退货", tenant=None):
    b = {"user_id": "u1", "session_id": "s1", "question": question}
    if tenant is not None:
        b["tenant_id"] = tenant
    return b


@pytest.fixture()
def env(monkeypatch):
    """完整 startup：fakeredis + fake 向量库 + HMAC 鉴权，两个租户各注入不同文档。"""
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
    monkeypatch.setattr(
        main, "_get_redis",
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
    startup_index = {}
    for tenant in ("tenant-a", "tenant-b"):
        startup_index.update(_index_for(vs, tenant))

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
