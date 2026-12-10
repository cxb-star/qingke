"""T2 · 同类实现对照：真实 Qdrant 本地引擎 vs Python 暴力检索。

qdrant-client 的本地模式（QdrantClient(location=":memory:")）跑的是真实引擎，
只是不经过网络。这里用一层 async 适配器把它接到 QdrantVectorStore，再与
Python 侧独立实现的余弦检索逐条比对：命中的 id、排序、分数、过滤条件、
以及 list_all 的翻页完整性。

对照组不是 mock：它是另一个实现（Rust 引擎），所以能证明 store 的 filter /
payload / 分页约定与真实 Qdrant 行为一致，而不是只跟自己的假设一致。
"""
import math
import time
from datetime import datetime

import pytest

pytest.importorskip("qdrant_client")

from knowledge.vector_store import QdrantVectorStore  # noqa: E402
from tests._qdrant_local import AsyncLocalQdrant  # noqa: E402


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb) if na and nb else 0.0


def _is_expired(meta):
    raw = meta.get("expiry_date")
    if not raw:
        return False
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp() <= time.time()


def _reference(query, docs, top_k):
    """独立实现：纯 Python 余弦 + 过滤 archived / expired / 其他租户。"""
    scored = []
    for doc_id, (tenant, vec, meta, archived) in docs.items():
        if tenant != "t1" or archived:
            continue
        if _is_expired(meta):
            continue
        scored.append({"id": doc_id, "score": round(_cosine(query, vec), 4)})
    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:top_k]


async def _seed_store():
    client = AsyncLocalQdrant()
    store = QdrantVectorStore("http://local", client=client, vector_size=2,
                              collection="parity")
    docs = {
        "d1": ("t1", [1.0, 0.0], {}, False),
        "d2": ("t1", [0.9, 0.1], {}, False),
        "d3": ("t1", [0.0, 1.0], {}, True),                      # 已归档
        "d4": ("t1", [1.0, 0.0], {"expiry_date": "2000-01-01T00:00:00+00:00"}, False),  # 已过期
        "d5": ("t1", [-1.0, 0.0], {}, False),                    # 反方向
        "x1": ("t2", [1.0, 0.0], {}, False),                     # 其他租户
    }
    await store.add(
        "t1", [k for k, v in docs.items() if v[0] == "t1"],
        [f"text-{k}" for k, v in docs.items() if v[0] == "t1"],
        [v[2] for v in docs.values() if v[0] == "t1"],
        [v[1] for v in docs.values() if v[0] == "t1"],
    )
    await store.add("t2", ["x1"], ["text-x1"], [{}], [[1.0, 0.0]])
    await store.archive("t1", ["d3"])
    return store, docs


@pytest.mark.asyncio
async def test_search_matches_independent_cosine_reference():
    store, docs = await _seed_store()
    try:
        query = [1.0, 0.0]
        results = await store.search_by_vector(query, "t1", 4)
        expected = _reference(query, docs, 4)

        assert [r["id"] for r in results] == [r["id"] for r in expected]
        assert results[0]["id"] == "d1"
        assert "d3" not in [r["id"] for r in results], "归档文档不得出现在检索结果"
        assert "d4" not in [r["id"] for r in results], "过期文档不得出现在检索结果"
        assert "x1" not in [r["id"] for r in results], "其他租户不得出现在检索结果"
        for got, want in zip(results, expected):
            assert got["score"] == pytest.approx(want["score"], abs=1e-3)
            assert got["text"] == f"text-{got['id']}"
    finally:
        await store.aclose()


@pytest.mark.asyncio
async def test_list_all_reads_every_page_and_matches_fake_contract():
    """300 条 > 单页 256：必须翻页读全，且返回形状与 FakeVectorStore 一致。"""
    client = AsyncLocalQdrant()
    store = QdrantVectorStore("http://local", client=client, vector_size=2,
                              collection="paging")
    try:
        ids = [f"doc{i:03d}" for i in range(300)]
        await store.add("t1", ids, ["text"] * 300, [{}] * 300, [[1.0, 0.0]] * 300)

        docs = await store.list_all("t1")

        assert len(docs) == 300, "旧实现会被单页上限截断，必须翻页读全"
        assert set(docs) == set(ids)
        sample = docs["doc000"]
        assert set(sample) == {"text", "metadata", "embedding", "archived", "content_version"}
        assert sample == {"text": "text", "metadata": {}, "embedding": None,
                          "archived": False, "content_version": sample["content_version"]}

        texts = await store.get_text("t1", ["doc001", "doc299", "missing"])
        assert texts == {"doc001": "text", "doc299": "text"}
    finally:
        await store.aclose()
