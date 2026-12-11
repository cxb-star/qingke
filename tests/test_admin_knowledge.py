"""知识库管理 API 测试：/admin/knowledge/* 的列表/详情/统计/归档/入库闸门。"""
import asyncio

import fakeredis.aioredis
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.auth import create_auth_token
from knowledge.vector_store import FakeVectorStore

SECRET = "admin-auth-secret"


class _StubEmbed:
    async def embed(self, text):
        return [0.1] * 8

    async def aclose(self):
        return None


@pytest.fixture()
def env(monkeypatch):
    vs = FakeVectorStore()
    vs.add_docs("tenant-a", {
        "d1": {"text": "A 租户退货政策，7 天内可退", "metadata": {"doc_type": "policy", "keyword": "退货"}, "embedding": [0.1]},
        "d2": {"text": "A 租户发票规则", "metadata": {"doc_type": "finance", "keyword": "发票"}, "embedding": [0.2]},
    })
    vs.add_docs("tenant-b", {
        "d3": {"text": "B 租户保密条款", "metadata": {"doc_type": "policy", "keyword": "保密"}, "embedding": [0.3]},
    })

    monkeypatch.setattr(main, "get_vector_store", lambda s, embed_model=None: vs)
    monkeypatch.setattr(main, "_get_redis",
                        lambda: fakeredis.aioredis.FakeRedis(decode_responses=True))
    monkeypatch.setattr(main, "build_embedding", lambda: _StubEmbed())
    monkeypatch.setattr(main.settings, "langfuse_public_key", "")
    monkeypatch.setattr(main.settings, "langfuse_secret_key", "")
    monkeypatch.setattr(main.settings, "auth_secret", SECRET)

    with TestClient(main.app) as client:
        yield client, {
            "a": create_auth_token(SECRET, "tenant-a"),
            "b": create_auth_token(SECRET, "tenant-b"),
        }


def _h(tokens, who="a"):
    return {"Authorization": f"Bearer {tokens[who]}"}


def test_list_requires_auth(env):
    client, _ = env
    assert client.get("/admin/knowledge/docs").status_code == 401


def test_list_returns_only_own_tenant(env):
    client, tokens = env
    resp = client.get("/admin/knowledge/docs", headers=_h(tokens))
    assert resp.status_code == 200
    data = resp.json()
    ids = {d["doc_id"] for d in data["docs"]}
    assert ids == {"d1", "d2"}          # 看不到 tenant-b 的 d3
    assert data["total"] == 2


def test_list_filter_by_query(env):
    client, tokens = env
    resp = client.get("/admin/knowledge/docs?q=退货", headers=_h(tokens))
    assert resp.status_code == 200
    ids = {d["doc_id"] for d in resp.json()["docs"]}
    assert ids == {"d1"}


def test_get_doc_detail(env):
    client, tokens = env
    resp = client.get("/admin/knowledge/docs/d1", headers=_h(tokens))
    assert resp.status_code == 200
    body = resp.json()
    assert "退货" in body["text"]
    assert body["metadata"]["doc_type"] == "policy"


def test_get_doc_other_tenant_404(env):
    client, tokens = env
    # 用 a 的凭证查 b 的文档 → 404（get_text 按可信租户过滤）
    resp = client.get("/admin/knowledge/docs/d3", headers=_h(tokens))
    assert resp.status_code == 404


def test_stats(env):
    client, tokens = env
    resp = client.get("/admin/knowledge/stats", headers=_h(tokens))
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 2
    assert data["active"] == 2
    assert data["by_type"] == {"policy": 1, "finance": 1}


def test_archive_requires_admin_ops(env, monkeypatch):
    client, tokens = env
    monkeypatch.delenv("ALLOW_LOCAL_ADMIN_OPS", raising=False)
    resp = client.post("/admin/knowledge/archive",
                       json={"doc_ids": ["d1"]}, headers=_h(tokens))
    assert resp.status_code == 403


def test_archive_works_when_enabled(env, monkeypatch):
    client, tokens = env
    monkeypatch.setenv("ALLOW_LOCAL_ADMIN_OPS", "true")
    resp = client.post("/admin/knowledge/archive",
                       json={"doc_ids": ["d1"]}, headers=_h(tokens))
    assert resp.status_code == 200
    assert resp.json()["archived"] == ["d1"]
    # 归档后不应再出现在默认检索
    detail = client.get("/admin/knowledge/stats", headers=_h(tokens)).json()
    assert detail["archived"] == 1


def test_ingest_requires_embedding(env, monkeypatch):
    client, tokens = env
    monkeypatch.setenv("ALLOW_LOCAL_ADMIN_OPS", "true")
    monkeypatch.setattr(main.app.state, "embed", None)
    resp = client.post("/admin/knowledge/ingest",
                       json={"content": "新的退款规则"}, headers=_h(tokens))
    assert resp.status_code == 503


def test_ingest_ok_creates_chunks(env, monkeypatch):
    client, tokens = env
    monkeypatch.setenv("ALLOW_LOCAL_ADMIN_OPS", "true")
    resp = client.post("/admin/knowledge/ingest",
                       json={"content": "这是一段新的知识库文档内容" * 20,
                             "doc_type": "policy", "keyword": "新品"},
                       headers=_h(tokens))
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["chunks"] >= 1
    # 入库后能在列表里查到（keyword 进入 metadata）
    listing = client.get("/admin/knowledge/docs?q=新品", headers=_h(tokens)).json()
    assert listing["total"] >= 1
