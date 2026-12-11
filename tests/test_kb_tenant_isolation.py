"""知识库面板 /admin/knowledge/* 多租户隔离：凭证租户而非硬编码 default。

回归背景：早期 /kb/* 硬编码 tenant_id="default"，任何持凭证的租户
都能读写 default 的数据。修复后所有知识库端点走 require_tenant
（租户取自 HMAC 凭证），且收敛到 /admin/knowledge/*。
"""
import pytest
from fastapi.testclient import TestClient

from app.auth import create_auth_token


@pytest.fixture
def kb_env(monkeypatch):
    from knowledge.vector_store import FakeVectorStore
    vs = FakeVectorStore()
    vs.add_docs("tenant-a", {"a1": {"text": "A 租户退款政策", "metadata": {"keyword": "退款"}, "embedding": [0.1]}})
    vs.add_docs("tenant-b", {"b1": {"text": "B 租户保密条款", "metadata": {"keyword": "保密"}, "embedding": [0.1]}})

    import app.main as main
    monkeypatch.setattr(main, "get_vector_store", lambda s, embed_model=None: vs)
    monkeypatch.setenv("REDIS_URL", "")
    monkeypatch.setenv("ALLOW_LOCAL_ADMIN_OPS", "true")

    with TestClient(main.app) as c:
        saved_llm = getattr(main.app.state, "llm", None)
        try:
            yield main, vs, c, {
                "a": create_auth_token(main.settings.auth_secret, "tenant-a"),
                "b": create_auth_token(main.settings.auth_secret, "tenant-b"),
            }
        finally:
            main.app.state.llm = saved_llm


def _h(tokens, who="a"):
    return {"Authorization": f"Bearer {tokens[who]}"}


def test_kb_list_requires_auth(kb_env):
    _, _, c, _ = kb_env
    assert c.get("/admin/knowledge/docs").status_code == 401


def test_kb_list_is_tenant_scoped(kb_env):
    _, _, c, tokens = kb_env
    a_ids = {d["doc_id"] for d in c.get("/admin/knowledge/docs", headers=_h(tokens, "a")).json()["docs"]}
    b_ids = {d["doc_id"] for d in c.get("/admin/knowledge/docs", headers=_h(tokens, "b")).json()["docs"]}
    assert a_ids and b_ids
    assert "b1" not in a_ids and "a1" not in b_ids  # b 看不到 a 的文档


def test_kb_search_is_tenant_scoped(kb_env):
    _, _, c, tokens = kb_env
    r = c.post("/admin/knowledge/search", json={"question": "退款", "use_llm_opt": False}, headers=_h(tokens, "a"))
    assert r.status_code == 200
    ids = {h["doc_id"] for h in r.json()["hits"]}
    assert "b1" not in ids  # b 租户的文档绝不能出现在 a 的检索结果里


def test_kb_upload_requires_admin_ops(kb_env, monkeypatch):
    _, _, c, tokens = kb_env
    monkeypatch.delenv("ALLOW_LOCAL_ADMIN_OPS", raising=False)
    r = c.post("/admin/knowledge/upload",
               files=[("files", ("x.txt", "内容", "text/plain"))],
               headers=_h(tokens, "a"))
    assert r.status_code == 403
