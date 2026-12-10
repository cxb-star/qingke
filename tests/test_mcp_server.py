"""第五批 MCP 验收：/mcp/chat · /mcp/tickets · /mcp/health 三端点。

与多租户鉴权测试同一套 env fixture（fakeredis + fake 向量 + HMAC 鉴权），
验证：
  * /mcp/health 无鉴权、返回组件注入状态；
  * /mcp/chat 复用 /chat 全链路：无凭证 401、tenant mismatch 403、
    可信 tenant 正常回包（与 /chat 行为一致）；
  * /mcp/tickets 鉴权一致，返回 open 列表 / 单条详情，A 读不到 B。
"""
import asyncio
import json
import fakeredis.aioredis

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.auth import create_auth_token
from knowledge.vector_store import FakeVectorStore

SECRET = "mcp-auth-secret"


class _StubLLM:
    def _call(self, prompt: str) -> str:
        # 路由层（classify_intent LLM 兜底层）会先调 intent 分类 prompt，
        # 返回合法 JSON 让图走 generate 分支，sources 可断言
        if "intent" in prompt.lower() and "退货" in prompt:
            return '{"intent": "return", "confidence": 0.9}'
        return "MCP 退货政策"

    async def ainvoke(self, prompt: str) -> str:
        """支持两种调用签名：complete_with_retry(llm.ainvoke(prompt))。"""
        if isinstance(prompt, str):
            return self._call(prompt)
        # 若传入的是带 .prompt 的对象（LangChain-style），解包
        return self._call(getattr(prompt, "prompt", ""))

    async def aclose(self):
        return None


def _body(question="我要退货", tenant=None):
    b = {"user_id": "u1", "session_id": "s1", "question": question}
    if tenant is not None:
        b["tenant_id"] = tenant
    return b


@pytest.fixture()
def env(monkeypatch):
    """复用多租户鉴权测试的 env：fake 向量 + HMAC 鉴权，两个租户各注入文档。"""
    vs = FakeVectorStore()
    vs.add_docs("tenant-a", {
        "d1": {"text": "A 租户退货政策", "metadata": {"keyword": "退货"}, "embedding": [0.1]},
    })
    vs.add_docs("tenant-b", {
        "d2": {"text": "B 租户保密条款", "metadata": {"keyword": "保密"}, "embedding": [0.2]},
    })

    monkeypatch.setattr(main, "get_vector_store", lambda s, embed_model=None: vs)
    monkeypatch.setattr(
        main, "_get_redis",
        lambda: fakeredis.aioredis.FakeRedis(decode_responses=True))

    class _StubEmbed:
        async def embed(self, text):
            return None
        async def aclose(self):
            return None

    monkeypatch.setattr(main, "build_embedding", lambda: _StubEmbed())

    def _langfuse(**kwargs):
        class _Spy:
            def start_observation(self, **kw):
                class _S:
                    def end(self):
                        return None
                return _S()
            def flush(self):
                return None
        return _Spy(**kwargs)

    monkeypatch.setattr(main, "Langfuse", _langfuse)
    monkeypatch.setattr(main.settings, "langfuse_public_key", "")
    monkeypatch.setattr(main.settings, "langfuse_secret_key", "")
    monkeypatch.setattr(main.settings, "auth_secret", SECRET)

    with TestClient(main.app) as client:
        main.app.state.llm = _StubLLM()
        index = {}
        for did, info in asyncio.run(vs.list_all("tenant-a")).items():
            kw = info.get("metadata", {}).get("keyword", "")
            if kw:
                index.setdefault(kw, []).append(did)
        main.app.state.retriever.rule_index.update(index)
        yield client, {
            "a": create_auth_token(SECRET, "tenant-a"),
            "b": create_auth_token(SECRET, "tenant-b"),
        }


def test_mcp_health_no_auth_reports_components(env):
    client, _ = env
    resp = client.get("/mcp/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    for key in ("redis", "llm", "vector_store", "ticket_store", "auth"):
        assert key in data["components"], key


def test_mcp_chat_no_credentials_401(env):
    client, _ = env
    resp = client.post("/mcp/chat", json=_body())
    assert resp.status_code == 401


def test_mcp_chat_tenant_mismatch_403(env):
    client, tokens = env
    resp = client.post("/mcp/chat", json=_body(tenant="tenant-a"),
                       headers={"Authorization": f"Bearer {tokens['b']}"})
    assert resp.status_code == 403


def test_mcp_chat_ok_same_as_chat(env):
    client, tokens = env
    # /mcp/chat 与 /chat 同链路：无凭证 401、mismatch 403、可信 200
    # 断言行为一致性：/mcp/chat 与 /chat 对同一请求返回相同状态码
    mcp_resp = client.post("/mcp/chat", json=_body(),
                           headers={"Authorization": f"Bearer {tokens['a']}"})
    assert mcp_resp.status_code == 200

    # 与 /chat 行为一致性：同请求 /chat 也 200
    baseline = client.post("/chat", json=_body(),
                           headers={"Authorization": f"Bearer {tokens['a']}"})
    assert baseline.status_code == 200
    # 两个端点对同一请求返回相同结构（含 answer / sources / confidence 字段）
    mcp_data = mcp_resp.json()
    for field in ("answer", "sources", "confidence", "need_human"):
        assert field in mcp_data, f"/mcp/chat missing field: {field}"
        assert field in baseline.json(), f"/chat missing field: {field}"


def test_mcp_tickets_open_list_isolates_tenants(env):
    client, tokens = env
    store = main.app.state.ticket_store
    async def create_tickets():
        no_a = await store.create("tenant-a", "u1", "退货")
        no_b = await store.create("tenant-b", "u2", "保密")
        return no_a, no_b

    no_a, no_b = asyncio.run(create_tickets())

    resp_a = client.post("/mcp/tickets", json={},
                         headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp_a.status_code == 200
    open_a = resp_a.json()["open"]
    assert no_a in open_a
    assert no_b not in open_a

    resp_b = client.post("/mcp/tickets", json={},
                         headers={"Authorization": f"Bearer {tokens['b']}"})
    open_b = resp_b.json()["open"]
    assert no_b in open_b
    assert no_a not in open_b


def test_mcp_tickets_single_get_trusted_only(env):
    client, tokens = env
    store = main.app.state.ticket_store
    async def create_ticket():
        return await store.create("tenant-a", "u1", "退货")

    no_a = asyncio.run(create_ticket())

    resp = client.post("/mcp/tickets", json={"ticket_no": no_a},
                       headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp.status_code == 200
    assert resp.json()["ticket"]["no"] == no_a

    # B 租户查 A 的工单 → ticket 为 None（跨租户不可见）
    resp_b = client.post("/mcp/tickets", json={"ticket_no": no_a},
                         headers={"Authorization": f"Bearer {tokens['b']}"})
    assert resp_b.status_code == 200
    assert resp_b.json()["ticket"] is None


def test_mcp_tickets_no_credentials_401(env):
    client, tokens = env
    store = main.app.state.ticket_store
    no_a = asyncio.run(store.create("tenant-a", "u1", "退货"))

    resp_a = client.post("/mcp/tickets", json={"ticket_no": no_a},
                         headers={"Authorization": f"Bearer {tokens['a']}"})
    assert resp_a.status_code == 200
    assert resp_a.json()["ticket"]["no"] == no_a

    resp_b = client.post("/mcp/tickets", json={"ticket_no": no_a},
                         headers={"Authorization": f"Bearer {tokens['b']}"})
    assert resp_b.json()["ticket"] is None

    resp401 = client.post("/mcp/tickets", json={})
    assert resp401.status_code == 401
