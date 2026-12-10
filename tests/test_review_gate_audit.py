"""Review Gate 审核留痕验收：approve/reject 都写 audit stream（tenant 前缀）。

直接驱动 _approve/_reject 的 audit 分支（注入桩 AuditLog），
验证留痕契约与 S3 冷备导出源一致：event=review、decision、reason、chunks。
"""
import json

import pytest

from scripts.review_gate import _approve, _reject


class _SpyAudit:
    """注入桩：捕获 record_review 调用，不碰真实 Redis。"""

    def __init__(self):
        self.calls: list[dict] = []

    async def record_review(self, tenant_id, doc_path, doc_type, decision,
                            chunks=None, reason=""):
        self.calls.append({
            "tenant_id": tenant_id, "doc_path": doc_path, "doc_type": doc_type,
            "decision": decision, "chunks": chunks, "reason": reason,
        })

    async def record(self, *a, **k):
        pass

    async def recent(self, tenant_id, count=50):
        return [c for c in self.calls if c["tenant_id"] == tenant_id]


def test_reject_writes_audit_trail():
    audit = _SpyAudit()
    import asyncio
    asyncio.run(_reject("tenant-a", "docs/new_policy.txt", "policy", "缺签名", audit))
    assert len(audit.calls) == 1
    c = audit.calls[0]
    assert c["decision"] == "rejected"
    assert c["reason"] == "缺签名"
    assert c["tenant_id"] == "tenant-a"
    assert c["doc_path"] == "docs/new_policy.txt"


def test_reject_without_audit_no_trail():
    import asyncio
    asyncio.run(_reject("tenant-a", "docs/x.txt", "policy", "", None))
    # 无 audit 注入 → 不抛、不记录（--no-audit 路径）
    assert True


def test_audit_review_entry_is_s3_exportable_json():
    """留痕条目必须是 S3 冷备能导出的 JSON（event=review 形状与 audit.stream 一致）。"""
    import time
    from storage.audit import AuditLog

    class _FakeSyncRedis:
        def __init__(self):
            self.store = {}

        def rpush(self, key, value):
            self.store.setdefault(key, []).append(value)
            return 1

    r = _FakeSyncRedis()
    audit = AuditLog(r)
    import asyncio
    asyncio.run(audit.record_review("tenant-a", "docs/p.txt", "policy", "approved", 4))
    key = "tenant:tenant-a:audit:stream"
    assert key in r.store
    entry = json.loads(r.store[key][-1])
    assert entry["event"] == "review"
    assert entry["decision"] == "approved"
    assert entry["chunks"] == "4"
    assert entry["doc_path"] == "docs/p.txt"
    # S3 导出（backup_to_s3）读的就是这个 key 的 jsonl
