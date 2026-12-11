"""知识库控制面板契约：/admin/knowledge/{upload,docs,search,archive}。

覆盖：多格式解析（txt/csv/json/html 接受 + bin 拒绝）、内容指纹幂等、
混合检索层（intuition / llm_opt 桩）、下架。
"""
import json

import pytest
from fastapi.testclient import TestClient

from app.auth import create_auth_token


class _StubEmbed:
    async def embed(self, text: str):
        return [0.1] * 8

    async def aclose(self):
        return None


@pytest.fixture
def kb_env(monkeypatch):
    """fakeredis + FakeVectorStore 的最小环境（不依赖真实 Redis / Qdrant）。"""
    from knowledge.vector_store import FakeVectorStore
    vs = FakeVectorStore()
    vs.add_docs("default", {
        "seed_d1": {"text": "退货政策：7 天无理由", "metadata": {"keyword": "退货"}, "embedding": [0.1]},
    })

    import app.main as main
    monkeypatch.setattr(main, "get_vector_store", lambda s, embed_model=None: vs)
    monkeypatch.setattr(main, "build_embedding", lambda: _StubEmbed())
    monkeypatch.setenv("REDIS_URL", "")
    monkeypatch.setenv("ALLOW_LOCAL_ADMIN_OPS", "true")  # 写操作闸门：测试环境放开
    # 控制面板的上传/删除是管理写操作，测试模拟管理员开启闸门
    monkeypatch.setenv("ALLOW_LOCAL_ADMIN_OPS", "true")

    with TestClient(main.app) as c:
        token = create_auth_token(main.settings.auth_secret, "default")
        saved_llm = getattr(main.app.state, "llm", None)
        try:
            yield main, vs, c, {"Authorization": f"Bearer {token}"}
        finally:
            # app 是模块级单例：用例可能替换 app.state.llm 为桩，
            # 退出时恢复，避免污染后续测试模块（跨文件顺序相关失败）。
            main.app.state.llm = saved_llm


def test_kb_upload_multi_format_and_reject(kb_env):
    main, vs, c, H = kb_env
    files = [
        ("files", ("a.txt", "退货政策：7天无理由，退款原路3-5工作日。", "text/plain")),
        ("files", ("b.csv", "topic,answer\n退货,7天\n", "text/csv")),
        ("files", ("c.json", json.dumps({"补发": "48小时"}), "application/json")),
        ("files", ("d.html", "<html><body><p>warranty one year</p></body></html>", "text/html")),
        ("files", ("e.bin", b"\x00\x01\x02", "application/octet-stream")),
    ]
    r = c.post("/admin/knowledge/upload", files=files, params={"store_target": "local"}, headers=H)
    assert r.status_code == 200
    body = r.json()
    assert len(body["accepted"]) == 4
    assert len(body["rejected"]) == 1
    assert body["rejected"][0]["file"] == "e.bin"

    # 幂等：同内容再传一次，doc_id 不变
    r2 = c.post("/admin/knowledge/upload", files=[files[0]], params={"store_target": "local"}, headers=H)
    assert r2.json()["accepted"][0]["doc_id"] == body["accepted"][0]["doc_id"]


def test_kb_list_and_delete(kb_env):
    main, vs, c, H = kb_env
    c.post("/admin/knowledge/upload", files=[("files", ("x.txt", "保修一年，过保付费维修。", "text/plain"))],
           params={"store_target": "local"}, headers=H)
    lst = c.get("/admin/knowledge/docs", headers=H).json()
    doc_ids = [d["doc_id"] for d in lst["docs"]]
    assert "seed_d1" in doc_ids
    # /docs 返回 chunk 粒度 doc_id（上传入库产生 {doc_id}_chunk_N），
    # 取一个带 _chunk_ 的行做下架，验证 archive 链路。
    kid = [d["doc_id"] for d in lst["docs"] if "_chunk_" in d["doc_id"]][0]
    dr = c.post("/admin/knowledge/archive", json={"doc_ids": [kid]}, headers=H)
    assert dr.status_code == 200 and dr.json()["ok"] is True


def test_kb_search_intuition_then_llm_opt(kb_env):
    main, vs, c, H = kb_env
    c.post("/admin/knowledge/upload", files=[
        ("files", ("r.txt", "退款：原路退回，3-5 个工作日到账。", "text/plain")),
        ("files", ("s.txt", "补发：仓库核对库存后 48 小时内发出。", "text/plain")),
    ], params={"store_target": "local"}, headers=H)

    # 无 LLM：直觉层词法命中
    r = c.post("/admin/knowledge/search", json={"question": "退款多久到账", "use_llm_opt": False}, headers=H)
    assert r.status_code == 200
    hits = r.json()["hits"]
    assert hits and any("_chunk_" in h["doc_id"] for h in hits)  # 上传文档有命中
    assert "intuition" in r.json()["tiers_used"]

    # llm_opt 桩：改写检索词
    class _StubLLM:
        async def ainvoke(self, prompt: str) -> str:
            return "退款 到账 时间"

        async def aclose(self) -> None:
            return None

    main.app.state.llm = _StubLLM()
    b2 = c.post("/admin/knowledge/search", json={"question": "钱什么时候退回来", "use_llm_opt": True}, headers=H).json()
    assert b2["llm_opt_applied"] is True
    assert "llm_opt" in b2["tiers_used"]


def test_archived_doc_excluded_from_search(kb_env):
    """下架后的文档必须从直觉层语料里消失（否则下架形同虚设）。"""
    main, vs, c, H = kb_env
    c.post("/admin/knowledge/upload", files=[
        ("files", ("gone.txt", "补发政策：仓库核对库存后 48 小时内发出。", "text/plain")),
    ], params={"store_target": "local"}, headers=H)

    hit = c.post("/admin/knowledge/search", json={"question": "补发多久发出", "use_llm_opt": False}, headers=H).json()
    ids = [h["doc_id"] for h in hit["hits"]]
    assert ids, "上传后应能检索到"

    c.post("/admin/knowledge/archive", json={"doc_ids": ids, "reason": "test"}, headers=H)
    after = c.post("/admin/knowledge/search", json={"question": "补发多久发出", "use_llm_opt": False}, headers=H).json()
    assert all("补发" not in h["text"] for h in after["hits"]), "下架文档不应再被命中"

