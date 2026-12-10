"""Review Gate：运营文档人工审核 → 通过自动 Ingestion / 不通过打回。

审核动作（approve / reject）都写入 audit stream（tenant:{tid}:audit:stream），
留痕供 S3 冷备导出。用法：
  python -m scripts.review_gate --tenant tenant_001 --doc docs/new_policy.txt --action approve
"""
import argparse
import asyncio
import os
import pathlib

from config import settings
from knowledge.ingestion import ingest_document
from answer_cache import AnswerCache
from knowledge.vector_store import get_vector_store
from llm import build_embedding
from storage.audit import AuditLog


async def _approve(tenant_id: str, doc_path: str, doc_type: str,
                  audit: AuditLog | None = None) -> int:
    content = pathlib.Path(doc_path).read_text(encoding="utf-8")
    embed = build_embedding()
    if embed is None:
        raise SystemExit("未配置 EMBEDDING_API_KEY / EMBEDDING_BASE_URL，无法生成向量，已拒绝入库")
    if not os.getenv("ALLOW_LOCAL_ADMIN_OPS", "").lower() in ("1", "true", "yes"):
        raise SystemExit("拒绝执行：未启用本地管理员模式或未提供有效服务凭证")

    store = get_vector_store(settings, embed_model=embed.embed)
    cache = AnswerCache(redis) if os.getenv("REDIS_URL") else None
    try:
        chunks = await ingest_document(
            store, tenant_id, content, doc_type=doc_type, embedding_model=embed.embed,
            answer_cache=cache,
        )
    finally:
        if hasattr(store, "aclose"):
            await store.aclose()
        await embed.aclose()

    if audit is not None:
        await audit.record_review(tenant_id, doc_path, doc_type, "approved", chunks)
    print(f"[APPROVED] tenant={tenant_id} chunks={len(chunks)} doc={doc_path}")
    return len(chunks)


async def _reject(tenant_id: str, doc_path: str, doc_type: str, reason: str,
                 audit: AuditLog | None = None) -> None:
    if audit is not None:
        await audit.record_review(tenant_id, doc_path, doc_type, "rejected", None, reason)
    print(f"[REJECTED] reason={reason or '未填写'}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--doc", required=True, help="文档文件路径")
    parser.add_argument("--action", choices=["approve", "reject"], required=True)
    parser.add_argument("--doc-type", default="policy", help="入库类型，默认 policy")
    parser.add_argument("--reason", default="", help="不通过时填写原因")
    parser.add_argument("--no-audit", action="store_true", help="跳过审核留痕（仅本地调试）")
    args = parser.parse_args()

    audit = None
    r = None
    if not args.no_audit:
        import os
        import redis.asyncio as _aioredis
        if os.getenv("REDIS_URL"):
            r = _aioredis.from_url(settings.redis_url, decode_responses=True, protocol=2)
        else:
            import fakeredis.aioredis
            r = fakeredis.aioredis.FakeRedis(decode_responses=True)
        audit = AuditLog(r)

    loop = asyncio.new_event_loop()
    try:
        if args.action == "approve":
            loop.run_until_complete(_approve(args.tenant, args.doc, args.doc_type, audit))
        else:
            loop.run_until_complete(_reject(args.tenant, args.doc, args.doc_type, args.reason, audit))
    finally:
        if r is not None and hasattr(r, "aclose"):
            try:
                loop.run_until_complete(r.aclose())
            except Exception:
                pass
        loop.close()


if __name__ == "__main__":
    main()
