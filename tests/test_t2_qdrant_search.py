"""T2 · QdrantVectorStore 实现契约。

不可变行为（与迁移前保持一致）：
  * search(query: str, tenant_id: str, n: int = 4) -> list[dict]；
  * 返回项只含 {id, score, text}，score 为余弦相似度（越大越相关）；
  * add / archive / list_all / get_text 的入参与返回语义不变。

验证方式：
  * 用 StubQdrantClient 记录发往 Qdrant 的每一次调用，核对 filter / payload / 分页；
  * 用 Python 侧独立计算核对 point id 映射、过期时间换算；
  * Retriever 集成：走 search_by_vector 时只产生一次 embedding。
"""
import time
import types
import uuid
from datetime import datetime, timezone

import pytest

pytest.importorskip("qdrant_client")
from qdrant_client.http import models as qm  # noqa: E402

from knowledge.retriever import Retriever  # noqa: E402
from knowledge.vector_store import (  # noqa: E402
    FAR_FUTURE_TS, FakeVectorStore, QdrantVectorStore, _expiry_ts, _point_id,
    get_vector_store,
)
from tests._qdrant_stub import StubPoint, StubQdrantClient  # noqa: E402


def _store(points=None, exists=True, pages=None, embed_model=None, **kwargs):
    stub = StubQdrantClient(points=points, exists=exists, pages=pages)
    store = QdrantVectorStore("http://qdrant.test:6333", client=stub,
                              embed_model=embed_model, **kwargs)
    return store, stub


# ── point id / 过期时间换算 ────────────────────────────────────


def test_point_id_is_uuid_and_stable_per_tenant():
    a = _point_id("t1", "doc_a")
    b = _point_id("t1", "doc_a")
    c = _point_id("t2", "doc_a")
    uuid.UUID(a)  # 必须是合法 UUID
    assert a == b, "同一 (tenant, doc) 必须映射到同一 point，保证 upsert 幂等"
    assert a != c, "不同租户的同名 doc_id 不能共用一个 point"
    # 与 Python 侧独立计算一致
    assert a == str(uuid.uuid5(uuid.NAMESPACE_URL, "qingke:t1:doc_a"))


def test_expiry_ts_reads_iso_string_and_falls_back_to_far_future():
    assert _expiry_ts({}) == FAR_FUTURE_TS
    assert _expiry_ts({"expiry_date": ""}) == FAR_FUTURE_TS
    assert _expiry_ts({"expiry_date": "not-a-date"}) == FAR_FUTURE_TS
    expected = int(datetime(2030, 1, 1, tzinfo=timezone.utc).timestamp())
    assert _expiry_ts({"expiry_date": "2030-01-01T00:00:00+00:00"}) == expected
    assert _expiry_ts({"expiry_date": "2030-01-01T00:00:00Z"}) == expected


# ── collection 初始化 ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_ensure_collection_creates_vector_params_and_payload_indexes():
    store, stub = _store(exists=False)

    await store.search_by_vector([0.1, 0.2], "t1")

    assert stub.names()[:2] == ["collection_exists", "create_collection"]
    created = stub.kwargs_of("create_collection")
    assert created["collection_name"] == "knowledge_embeddings"
    assert created["vectors_config"].size == 1024
    assert created["vectors_config"].distance == qm.Distance.COSINE
    indexed = {kw["field_name"]: kw["field_schema"] for name, kw in stub.calls
               if name == "create_payload_index"}
    assert list(indexed) == ["tenant_id", "doc_id", "archived", "expiry_ts"]
    assert indexed["archived"] == qm.PayloadSchemaType.BOOL
    assert indexed["expiry_ts"] == qm.PayloadSchemaType.INTEGER


@pytest.mark.asyncio
async def test_ensure_collection_backfills_indexes_on_existing_collection():
    """回归：手工建的 / 老 collection 缺 archived、expiry_ts 索引时，检索会 400。"""
    store, stub = _store(exists=True)

    await store.search_by_vector([0.1], "t1")

    assert stub.count("create_collection") == 0
    indexed = [kw["field_name"] for name, kw in stub.calls if name == "create_payload_index"]
    assert indexed == ["tenant_id", "doc_id", "archived", "expiry_ts"]


@pytest.mark.asyncio
async def test_ensure_collection_runs_once_under_repeated_calls():
    store, stub = _store(exists=True)

    await store.search_by_vector([0.1], "t1")
    await store.search_by_vector([0.1], "t1")

    assert stub.count("collection_exists") == 1


# ── 写入 ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_add_upserts_points_with_payload_contract():
    store, stub = _store(exists=True)

    ids = await store.add(
        "t1", ["doc1"], ["退货政策"],
        [{"doc_type": "policy", "expiry_date": "2030-01-01T00:00:00+00:00"}],
        [[0.1, 0.2, 0.3]],
    )

    assert ids == ["doc1"]
    call = stub.kwargs_of("upsert")
    assert call["wait"] is True, "写入必须 wait=True，否则紧接着的检索读不到"
    point = call["points"][0]
    assert point.id == _point_id("t1", "doc1")
    assert point.vector == [0.1, 0.2, 0.3]
    assert point.payload["tenant_id"] == "t1"
    assert point.payload["doc_id"] == "doc1"
    assert point.payload["text"] == "退货政策"
    assert point.payload["archived"] is False
    assert point.payload["metadata"]["doc_type"] == "policy"
    assert point.payload["expiry_ts"] == int(
        datetime(2030, 1, 1, tzinfo=timezone.utc).timestamp())


@pytest.mark.asyncio
async def test_add_without_expiry_uses_far_future_sentinel():
    store, stub = _store(exists=True)

    await store.add("t1", ["d1"], ["text"], [{}], [[0.1]])

    assert stub.kwargs_of("upsert")["points"][0].payload["expiry_ts"] == FAR_FUTURE_TS


@pytest.mark.asyncio
async def test_add_rejects_missing_or_mismatched_embeddings():
    store, stub = _store(exists=True)

    with pytest.raises(ValueError, match="embeddings"):
        await store.add("t1", ["d1"], ["text"], [{}], None)
    with pytest.raises(ValueError, match="长度不一致"):
        await store.add("t1", ["d1", "d2"], ["t"], [{}], [[0.1]])
    with pytest.raises(ValueError, match="embedding 非法"):
        await store.add("t1", ["d1"], ["text"], [{}], [[float("nan")]])
    assert stub.count("upsert") == 0


# ── 检索 ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_search_maps_points_to_id_score_text():
    points = [
        StubPoint("p1", 0.91, {"doc_id": "d1", "text": "退货政策"}),
        StubPoint("p2", 0.4, {"doc_id": "d2", "text": "发票说明"}),
    ]
    store, stub = _store(points=points, exists=True, embed_model=lambda q: [0.1, 0.2])

    results = await store.search("怎么退货", "t1", 2)

    # search 结果统一带 content_version（缓存失效/版本校验用），payload 未提供时为 0
    assert results == [
        {"id": "d1", "score": 0.91, "text": "退货政策", "content_version": 0},
        {"id": "d2", "score": 0.4, "text": "发票说明", "content_version": 0},
    ]
    assert all(set(r) == {"id", "score", "text", "content_version"} for r in results)
    call = stub.kwargs_of("query_points")
    assert call["limit"] == 2
    assert call["with_payload"] is True
    assert call["with_vectors"] is False


@pytest.mark.asyncio
async def test_search_filter_limits_to_tenant_unarchived_unexpired():
    before = int(time.time())
    store, stub = _store(points=[], exists=True, embed_model=lambda q: [0.1])

    await store.search("q", "tenant-1")
    after = int(time.time())

    flt = stub.kwargs_of("query_points")["query_filter"]
    assert isinstance(flt, qm.Filter)
    conditions = {cond.key: cond for cond in flt.must}
    assert set(conditions) == {"tenant_id", "archived", "expiry_ts"}
    assert conditions["tenant_id"].match.value == "tenant-1"
    assert conditions["archived"].match.value is False
    assert before <= conditions["expiry_ts"].range.gt <= after


@pytest.mark.asyncio
async def test_search_skips_client_when_embedding_missing_or_invalid():
    store, stub = _store(points=[], exists=True, embed_model=None)
    assert await store.search("q", "t1") == []

    for bad in (lambda q: None, lambda q: [], lambda q: "bad",
                lambda q: [float("inf")], lambda q: ["x"]):
        s, st = _store(points=[], exists=True, embed_model=bad)
        assert await s.search("q", "t1") == []
        assert st.names() == [], "非法 embedding 不应触达 Qdrant"

    assert stub.names() == []


@pytest.mark.asyncio
async def test_search_supports_async_embed_model():
    calls = []

    async def _embed(text):
        calls.append(text)
        return [1.0, 0.0]

    store, _ = _store(points=[StubPoint("p", 1.0, {"doc_id": "d1", "text": "t"})],
                      exists=True, embed_model=_embed)

    results = await store.search("异步 embedding", "t1")

    assert calls == ["异步 embedding"]
    assert results == [{"id": "d1", "score": 1.0, "text": "t", "content_version": 0}]


@pytest.mark.asyncio
async def test_search_handles_limit_edge_cases():
    store, stub = _store(points=[], exists=True, embed_model=lambda q: [0.1])

    assert await store.search("q", "t1", 0) == []
    assert await store.search("q", "t1", "not-int") == []
    await store.search("q", "t1", "2")
    assert stub.kwargs_of("query_points")["limit"] == 2


@pytest.mark.asyncio
async def test_search_by_vector_does_not_call_embed_model():
    def _boom(_):
        raise AssertionError("search_by_vector 不应再调用 embedding")

    store, stub = _store(points=[], exists=True, embed_model=_boom)

    assert await store.search_by_vector([0.5, 0.5], "t1", 3) == []
    assert stub.kwargs_of("query_points")["query"] == [0.5, 0.5]
    assert await store.search_by_vector(None, "t1") == []
    assert await store.search_by_vector([], "t1") == []


# ── 生命周期 ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_archive_sets_payload_on_mapped_point_ids():
    store, stub = _store(exists=True)

    await store.archive("t1", ["d1", "d2"])

    call = stub.kwargs_of("set_payload")
    assert call["payload"] == {"archived": True}
    assert call["points"] == [_point_id("t1", "d1"), _point_id("t1", "d2")]
    assert call["wait"] is True


@pytest.mark.asyncio
async def test_list_all_paginates_and_returns_contract_shape():
    pages = [
        ([StubPoint("p1", payload={"doc_id": "d1", "text": "文本一",
                                   "metadata": {"keyword": "退款"}, "archived": False})], "next"),
        ([StubPoint("p2", payload={"doc_id": "d2", "text": "文本二",
                                   "metadata": {}, "archived": True})], None),
    ]
    store, stub = _store(pages=pages, exists=True)

    docs = await store.list_all("t1")

    for doc in docs.values():
        assert set(doc) == {"text", "metadata", "embedding", "archived", "content_version"}
    assert docs["d1"]["text"] == "文本一"
    assert docs["d1"]["metadata"] == {"keyword": "退款"}
    assert docs["d1"]["archived"] is False
    assert docs["d2"]["text"] == "文本二"
    assert docs["d2"]["metadata"] == {}
    assert docs["d2"]["archived"] is True
    scrolls = [kw for name, kw in stub.calls if name == "scroll"]
    assert len(scrolls) == 2, "超过一页必须继续翻页，不能只取前 256 条"
    assert all(kw["with_vectors"] is False for kw in scrolls)
    assert scrolls[0]["offset"] is None and scrolls[1]["offset"] == "next"
    assert scrolls[0]["scroll_filter"].must[0].key == "tenant_id"


@pytest.mark.asyncio
async def test_get_text_filters_by_tenant_and_doc_ids():
    pages = [([StubPoint("p1", payload={"doc_id": "d1", "text": "文本一"})], None)]
    store, stub = _store(pages=pages, exists=True)

    texts = await store.get_text("t1", ["d1", "d2"])

    assert texts == {"d1": "文本一"}
    flt = stub.kwargs_of("scroll")["scroll_filter"]
    keys = [cond.key for cond in flt.must]
    assert keys == ["tenant_id", "doc_id"]
    assert flt.must[1].match.any == ["d1", "d2"]


@pytest.mark.asyncio
async def test_get_text_empty_ids_short_circuits():
    store, stub = _store(exists=True)
    assert await store.get_text("t1", []) == {}
    assert stub.names() == []


@pytest.mark.asyncio
async def test_aclose_closes_underlying_client():
    store, stub = _store(exists=True)
    await store.aclose()
    assert stub.names() == ["close"]


# ── 工厂 ─────────────────────────────────────────────────────


def _settings(**overrides):
    base = dict(vector_backend="", qdrant_url="", qdrant_api_key="",
                qdrant_collection="knowledge_embeddings", qdrant_vector_size=1024,
                qdrant_distance="cosine", qdrant_timeout_s=5.0)
    base.update(overrides)
    return types.SimpleNamespace(**base)


def test_installed_qdrant_client_supports_query_points():
    """requirements 下限必须覆盖代码用到的 query_points（1.10 才引入）。"""
    from importlib.metadata import version

    from qdrant_client import AsyncQdrantClient

    parts = tuple(int(p) for p in version("qdrant-client").split(".")[:2])
    assert parts >= (1, 10), f"已安装 qdrant-client {version('qdrant-client')}，不满足 >=1.10"
    assert hasattr(AsyncQdrantClient, "query_points")


def test_factory_selects_qdrant_when_url_present():
    store = get_vector_store(_settings(qdrant_url="http://q:6333"), embed_model=None)
    assert isinstance(store, QdrantVectorStore)
    assert store._base == "http://q:6333"
    assert store._collection == "knowledge_embeddings"


def test_factory_passes_config_and_embed_model():
    embed = lambda q: [0.1]  # noqa: E731
    store = get_vector_store(_settings(
        qdrant_url="https://x.cloud.qdrant.io:6333/", qdrant_api_key="k",
        qdrant_collection="kb", qdrant_vector_size=512,
        qdrant_distance="euclid", qdrant_timeout_s=3,
    ), embed_model=embed)
    assert store._base == "https://x.cloud.qdrant.io:6333"
    assert store._api_key == "k"
    assert store._collection == "kb"
    assert store._vector_size == 512
    assert store._distance == "euclid"
    assert store._timeout == 3.0
    assert store._embed_model is embed


def test_factory_falls_back_to_fake():
    assert isinstance(get_vector_store(_settings()), FakeVectorStore)
    assert isinstance(get_vector_store(_settings(vector_backend="fake",
                                                 qdrant_url="http://q:6333")),
                      FakeVectorStore)


def test_factory_rejects_inconsistent_or_unknown_backend():
    with pytest.raises(ValueError, match="QDRANT_URL"):
        get_vector_store(_settings(vector_backend="qdrant"))
    with pytest.raises(ValueError, match="VECTOR_BACKEND"):
        get_vector_store(_settings(vector_backend="pinecone"))


# ── Retriever 集成：只算一次 embedding ────────────────────────


@pytest.mark.asyncio
async def test_retriever_uses_search_by_vector_and_embeds_once():
    calls = []

    async def _embed(text):
        calls.append(text)
        return [0.9, 0.1]

    points = [StubPoint("p1", 0.8, {"doc_id": "d1", "text": "向量文档"})]
    store, stub = _store(points=points, exists=True, embed_model=_embed)

    retriever = Retriever(vector_store=store, embedding_model=_embed, rule_index={})
    result = await retriever.recall("退货怎么办", "t1")

    assert calls == ["退货怎么办"], "Retriever 算过的向量应直接复用，不能再 embedding 一次"
    assert stub.count("query_points") == 1
    assert result.docs[0]["doc_id"] == "d1"
    assert result.docs[0]["text"] == "向量文档"
    assert result.docs[0]["via"] == "vector"


@pytest.mark.asyncio
async def test_retriever_keeps_old_call_path_for_stores_without_vector_query():
    class _Store(FakeVectorStore):
        def __init__(self):
            super().__init__()
            self.search_calls = 0

        async def search(self, query, tenant_id, n=4):
            self.search_calls += 1
            return [{"id": "d1", "score": 0.9, "text": "规则"}]

    store = _Store()
    retriever = Retriever(vector_store=store, embedding_model=lambda q: [0.1],
                          rule_index={})
    result = await retriever.recall("q", "t1")

    assert store.search_calls == 1
    assert result.docs[0]["doc_id"] == "d1"
