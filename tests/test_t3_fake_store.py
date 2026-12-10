"""T3 · FakeVectorStore.list_all() 改为直接读内存 _data。

不可变行为核对：返回结构必须是 {doc_id: {text, metadata, embedding, archived}}，
与生产实现的 list_all() 字段形状保持一致（含 archived 文档）。

交叉验证：
  * 用 sqlite3（真实关系型存储 + SQL 查询）作为“同类实现”生成同形状结果并逐字段比对；
  * 用 QdrantVectorStore.list_all()（注入假 Qdrant client，不建网络连接）
    做同契约对照。
"""
import json
import sqlite3

import pytest

from knowledge.vector_store import FakeVectorStore, QdrantVectorStore
from content_versions import content_version as _content_version
from tests._qdrant_stub import StubPoint, StubQdrantClient


def _sqlite_reference(rows: list[tuple]) -> dict:
    """同类实现：真实关系库 + SELECT，生成与约定一致的 dict。"""
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute(
            "CREATE TABLE docs (doc_id TEXT PRIMARY KEY, text TEXT, "
            "metadata TEXT, embedding TEXT, archived INTEGER, content_version INTEGER)"
        )
        conn.executemany("INSERT INTO docs VALUES (?, ?, ?, ?, ?, ?)", rows)
        conn.commit()
        return {
            doc_id: {
                "text": text,
                "metadata": json.loads(meta) if meta else {},
                "embedding": json.loads(emb) if emb else None,
                "archived": bool(archived),
                "content_version": content_version,
            }
            for doc_id, text, meta, emb, archived, content_version in conn.execute(
                "SELECT doc_id, text, metadata, embedding, archived, content_version FROM docs"
            )
        }
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_list_all_returns_memory_snapshot_with_exact_shape():
    vs = FakeVectorStore()
    vs.add_docs("t1", {
        "doc_a": {"text": "退货政策", "metadata": {"keyword": "退货"}, "embedding": [0.1, 0.2]},
        "doc_b": {"text": "发票说明", "metadata": {"keyword": "发票"}, "embedding": [0.3, 0.4]},
    })
    await vs.archive("t1", ["doc_b"])

    docs = await vs.list_all("t1")

    assert set(docs) == {"doc_a", "doc_b"}
    assert docs["doc_a"]["text"] == "退货政策"
    assert docs["doc_a"]["metadata"] == {"keyword": "退货"}
    assert docs["doc_a"]["embedding"] == [0.1, 0.2]
    assert docs["doc_a"]["archived"] is False
    # archived 文档仍然出现在 list_all 中，只是标记为 True（生命周期逻辑依赖这一点）
    assert docs["doc_b"]["archived"] is True
    for info in docs.values():
        assert set(info) == {"text", "metadata", "embedding", "archived", "content_version"}


@pytest.mark.asyncio
async def test_list_all_does_not_require_httpx_client():
    """回归：旧实现访问未初始化的 self._client，必然 AttributeError。"""
    vs = FakeVectorStore()
    assert not hasattr(vs, "_client"), "FakeVectorStore 不应依赖 httpx client"
    assert await vs.list_all("missing") == {}


@pytest.mark.asyncio
async def test_list_all_unknown_tenant_is_empty():
    vs = FakeVectorStore()
    await vs.add("t1", ["d1"], ["文本"], [{"k": 1}], [[0.5]])
    assert await vs.list_all("other") == {}


@pytest.mark.asyncio
async def test_list_all_reflects_add_and_archive_round_trip():
    vs = FakeVectorStore()
    await vs.add("t1", ["d1", "d2"], ["文本一", "文本二"],
                 [{"doc_type": "policy"}, {}], [[0.1, 0.9], None])
    await vs.archive("t1", ["d1"])

    docs = await vs.list_all("t1")
    assert set(docs["d1"]) == {"text", "metadata", "embedding", "archived", "content_version"}
    assert docs["d1"]["text"] == "文本一"
    assert docs["d1"]["metadata"] == {"doc_type": "policy"}
    assert docs["d1"]["embedding"] == [0.1, 0.9]
    assert docs["d1"]["archived"] is True
    assert set(docs["d2"]) == {"text", "metadata", "embedding", "archived", "content_version"}
    assert docs["d2"]["text"] == "文本二"
    assert docs["d2"]["metadata"] == {}
    assert docs["d2"]["embedding"] is None
    assert docs["d2"]["archived"] is False


@pytest.mark.asyncio
async def test_list_all_matches_sqlite_reference_implementation():
    """同一批文档：内存实现 vs 真实 SQL 查询实现，结果必须逐字段一致。"""
    vs = FakeVectorStore()
    await vs.add("t1", ["d1", "d2"], ["文本一", "文本二"],
                 [{"keyword": "退款"}, {"keyword": "物流"}], [[0.1, 0.2], [0.3, 0.4]])
    await vs.archive("t1", ["d2"])

    expected = _sqlite_reference([
        ("d1", "文本一", json.dumps({"keyword": "退款"}), json.dumps([0.1, 0.2]), 0,
         _content_version("文本一")),
        ("d2", "文本二", json.dumps({"keyword": "物流"}), json.dumps([0.3, 0.4]), 1,
         _content_version("文本二")),
    ])
    assert await vs.list_all("t1") == expected


@pytest.mark.asyncio
async def test_fake_and_qdrant_list_all_share_contract():
    """同契约对照：Fake 内存实现 vs Qdrant 实现（假 client，不联网）返回同形状数据。"""
    pages = [([
        StubPoint("p1", payload={"doc_id": "d1", "text": "文本一",
                                 "metadata": {"keyword": "退款"}, "archived": False}),
        StubPoint("p2", payload={"doc_id": "d2", "text": "文本二",
                                 "metadata": {}, "archived": True}),
    ], None)]

    fake = FakeVectorStore()
    await fake.add("tenant-x", ["d1"], ["文本一"], [{"keyword": "退款"}], [[0.1, 0.2]])
    await fake.add("tenant-x", ["d2"], ["文本二"], [{}], [None])
    await fake.archive("tenant-x", ["d2"])

    qdrant = QdrantVectorStore("http://stub",
                               client=StubQdrantClient(pages=pages, exists=True))
    qdrant_result = await qdrant.list_all("tenant-x")

    fake_result = await fake.list_all("tenant-x")
    assert set(qdrant_result) == set(fake_result)
    for doc_id, expected in fake_result.items():
        got = qdrant_result[doc_id]
        assert set(got) == {"text", "metadata", "embedding", "archived", "content_version"}
        assert got["text"] == expected["text"]
        assert got["metadata"] == expected["metadata"]
        assert got["archived"] == expected["archived"]
        # Qdrant 不下发向量：list_all 只为建关键词索引/生命周期用，
        # 拉 1024 维（约 4KB/条）会让启动流量和内存成倍增长。
        assert got["embedding"] is None


@pytest.mark.asyncio
async def test_abstract_base_list_all_is_not_implemented():
    """抽象基类不再保留依赖 self._client 的“半实现”，调用即显式 NotImplementedError。"""
    from knowledge.vector_store import VectorStore

    with pytest.raises(NotImplementedError):
        await VectorStore.list_all(object(), "t1")


@pytest.mark.asyncio
async def test_startup_rule_index_built_from_fake_list_all():
    """app.main._build_rule_index 依赖 list_all：验证修复后能真实构建关键词索引。"""
    import app.main as main

    vs = FakeVectorStore()
    await vs.add("default", ["d1", "d2"], ["t1", "t2"],
                 [{"keyword": "退款"}, {"keyword": "物流"}], [[0.1], [0.2]])

    index = await main._build_rule_index(vs, "default")
    assert index == {"default:退款": ["d1"], "default:物流": ["d2"]}
