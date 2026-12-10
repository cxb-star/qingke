"""管理操作授权 + reindex/备份契约验收（5.2 / 5.3）。

覆盖：
  * reindex.py 无 ALLOW_LOCAL_ADMIN_OPS → 拒绝执行（fail-closed）
  * backup_to_s3.py 无 ALLOW_LOCAL_ADMIN_OPS → parser.error（fail-closed）
  * backup_to_s3.py 有 ALLOW_LOCAL_ADMIN_OPS 但无 bucket → parser.error
  * review_gate.py approve/reject 写 audit stream（已有 test_review_gate_audit.py）
"""
import asyncio
import os
import sys
import types

import pytest


# ══ 5.2 管理操作授权 ═════════════════════════════════════════


def test_reindex_refuses_without_admin_ops_env(monkeypatch):
    """reindex.py main() 无 ALLOW_LOCAL_ADMIN_OPS → 拒绝执行，不抛异常。"""
    monkeypatch.delenv("ALLOW_LOCAL_ADMIN_OPS", raising=False)
    monkeypatch.setattr(sys, "argv", ["reindex", "--tenant", "tenant-a"])

    import scripts.reindex as reindex_mod

    # main() 是 async，用 asyncio.run 驱动
    # 无 ALLOW_LOCAL_ADMIN_OPS → 打印拒绝信息后 return（不抛异常）
    asyncio.run(reindex_mod.main())  # should not raise


def test_reindex_allows_with_admin_ops_env(monkeypatch):
    """reindex.py 有 ALLOW_LOCAL_ADMIN_OPS=true → 进入执行路径（不抛异常）。"""
    monkeypatch.setenv("ALLOW_LOCAL_ADMIN_OPS", "true")
    monkeypatch.setattr(sys, "argv", ["reindex", "--tenant", "tenant-a"])

    # Stub vector store + embedding to avoid real I/O
    from knowledge.vector_store import FakeVectorStore
    vs = FakeVectorStore()
    vs.add_docs("tenant-a", {
        "d1": {"text": "test doc", "metadata": {}, "embedding": [0.1]},
    })
    monkeypatch.setattr("scripts.reindex.get_vector_store", lambda settings, embed_model=None: vs)

    # Stub embedding to None → reindex skips (no embedding configured)
    monkeypatch.setattr("scripts.reindex.build_embedding", lambda: None)

    import scripts.reindex as reindex_mod
    asyncio.run(reindex_mod.main())  # should not raise


def test_backup_refuses_without_admin_ops_env(monkeypatch):
    """backup_to_s3.py main() 无 ALLOW_LOCAL_ADMIN_OPS → parser.error (SystemExit)."""
    monkeypatch.delenv("ALLOW_LOCAL_ADMIN_OPS", raising=False)
    monkeypatch.setattr(sys, "argv", ["backup_to_s3", "--tenant", "tenant-a"])

    from scripts.backup_to_s3 import main
    with pytest.raises(SystemExit):
        main()


def test_backup_refuses_without_bucket(monkeypatch):
    """backup_to_s3.py 有 ALLOW_LOCAL_ADMIN_OPS 但无 bucket → parser.error."""
    monkeypatch.setenv("ALLOW_LOCAL_ADMIN_OPS", "true")
    monkeypatch.setenv("S3_BACKUP_BUCKET", "")
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setattr(sys, "argv", ["backup_to_s3", "--tenant", "tenant-a"])

    from scripts.backup_to_s3 import main
    with pytest.raises(SystemExit):
        main()


# ══ 5.3 reindex/备份 ════════════════════════════════════════


def test_reindex_processes_docs_without_embedding(monkeypatch):
    """reindex.py: docs with embedding=None → embed → upsert back."""
    monkeypatch.setenv("ALLOW_LOCAL_ADMIN_OPS", "true")
    monkeypatch.setattr(sys, "argv", ["reindex", "--tenant", "tenant-a"])

    from knowledge.vector_store import FakeVectorStore
    vs = FakeVectorStore()
    # Doc without embedding → reindex should fill it
    vs.add_docs("tenant-a", {
        "d1": {"text": "需要重建索引的文档", "metadata": {"keyword": "重建"}, "embedding": None},
    })
    monkeypatch.setattr("scripts.reindex.get_vector_store", lambda settings, embed_model=None: vs)

    class _StubEmbed:
        async def embed(self, text):
            return [0.5, 0.5]

        async def aclose(self):
            return None

    monkeypatch.setattr("scripts.reindex.build_embedding", lambda: _StubEmbed())

    import scripts.reindex as reindex_mod
    asyncio.run(reindex_mod.main())

    # Verify the doc now has an embedding
    all_docs = asyncio.run(vs.list_all("tenant-a"))
    assert all_docs["d1"]["embedding"] is not None
    assert all_docs["d1"]["embedding"] == [0.5, 0.5]


def test_reindex_skips_docs_with_embedding(monkeypatch):
    """reindex.py: docs already with embedding → skip (no re-embed)."""
    monkeypatch.setenv("ALLOW_LOCAL_ADMIN_OPS", "true")
    monkeypatch.setattr(sys, "argv", ["reindex", "--tenant", "tenant-a"])

    from knowledge.vector_store import FakeVectorStore
    vs = FakeVectorStore()
    vs.add_docs("tenant-a", {
        "d1": {"text": "已有向量的文档", "metadata": {}, "embedding": [0.1, 0.2]},
    })
    monkeypatch.setattr("scripts.reindex.get_vector_store", lambda settings, embed_model=None: vs)

    embed_calls = []

    class _SpyEmbed:
        async def embed(self, text):
            embed_calls.append(text)
            return [0.5]

        async def aclose(self):
            return None

    monkeypatch.setattr("scripts.reindex.build_embedding", lambda: _SpyEmbed())

    import scripts.reindex as reindex_mod
    asyncio.run(reindex_mod.main())

    assert embed_calls == [], "docs with embedding should not be re-embedded"
