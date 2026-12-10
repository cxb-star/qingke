"""T2 · 入库集成：ingest_document → 真实本地 Qdrant 引擎 → 检索 / 幂等 / 对齐。

覆盖迁移时必须保住的两条：
  1. 不同文档的 doc_id 不能互相覆盖（旧实现固定 chunk_{i}_{n} 会撞主键/覆盖）；
  2. 单条 embedding 失败时，text / id / metadata / embedding 仍然严格同序。
"""
import pytest

pytest.importorskip("qdrant_client")

from knowledge.ingestion import ingest_document  # noqa: E402
from knowledge.vector_store import QdrantVectorStore  # noqa: E402
from tests._qdrant_local import AsyncLocalQdrant  # noqa: E402


def _store() -> QdrantVectorStore:
    return QdrantVectorStore("http://local", client=AsyncLocalQdrant(),
                             vector_size=4, collection="ingest")


async def _embed(text):
    return [1.0, float(len(text) % 5), 0.0, 0.0]


@pytest.mark.asyncio
async def test_two_documents_do_not_overwrite_each_other():
    store = _store()
    try:
        await ingest_document(store, "t1", "退货政策正文：7 天无理由", embedding_model=_embed)
        await ingest_document(store, "t1", "发票政策正文：电子发票", embedding_model=_embed)

        docs = await store.list_all("t1")

        assert len(docs) == 2, "旧实现两篇文档共用 chunk_0_1，后一篇会覆盖前一篇"
        assert {d["text"] for d in docs.values()} == {
            "退货政策正文：7 天无理由", "发票政策正文：电子发票",
        }
    finally:
        await store.aclose()


@pytest.mark.asyncio
async def test_reingesting_same_content_is_idempotent():
    store = _store()
    try:
        for _ in range(3):
            await ingest_document(store, "t1", "同一份文档", embedding_model=_embed)

        docs = await store.list_all("t1")
        assert len(docs) == 1, "uuid5(tenant, doc_id) 必须让重放落到同一个 point"
    finally:
        await store.aclose()


@pytest.mark.asyncio
async def test_failed_embedding_keeps_ids_and_texts_aligned():
    calls = {"n": 0}

    async def _flaky(text):
        calls["n"] += 1
        if calls["n"] == 2:      # 中间那条 embedding 失败
            return None
        return [1.0, 0.0, 0.0, 0.0]

    store = _store()
    try:
        await ingest_document(store, "t1", "abc", chunk_size=1, chunk_overlap=0,
                              embedding_model=_flaky)

        docs = await store.list_all("t1")

        assert sorted(d["text"] for d in docs.values()) == ["a", "c"], \
            "失败的 chunk 应被整条丢弃，而不是让后面的文本错位配到前面的向量"
    finally:
        await store.aclose()


@pytest.mark.asyncio
async def test_search_is_isolated_between_tenants_after_ingest():
    store = _store()
    try:
        await ingest_document(store, "t1", "甲租户的政策", embedding_model=_embed)
        await ingest_document(store, "t2", "乙租户的政策", embedding_model=_embed)

        hits = await store.search_by_vector([1.0, 0.0, 0.0, 0.0], "t1", 10)

        assert [h["text"] for h in hits] == ["甲租户的政策"]
    finally:
        await store.aclose()
