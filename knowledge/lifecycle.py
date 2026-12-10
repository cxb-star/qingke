"""知识库生命周期：30天TTL / 手动下架 / where 过滤。"""
from datetime import datetime, timezone, timedelta
from knowledge.vector_store import VectorStore


def expiry_date() -> str:
    """返回 30 天后的 ISO 字符串。"""
    return (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()


def is_expired(doc_meta: dict) -> bool:
    """判断文档是否已过期（archived 或超过 30 天）。"""
    if doc_meta.get("archived"):
        return True
    exp = doc_meta.get("expiry_date", "")
    if exp:
        return datetime.now(timezone.utc).isoformat() > exp
    return False


def where_filter(tenant_id: str, doc_type: str = "policy") -> dict:
    """where 条件 dict，供 PgVectorStore.search 内部使用。"""
    return {
        "tenant_id": tenant_id,
        "doc_type": doc_type,
        "archived": False,
        "expiry_date": {">=": expiry_date()},
    }


async def archive_document(vector_store: VectorStore, tenant_id: str, doc_ids: list[str],
                           reason: str = "manual", answer_cache=None):
    """手动下架：标记 archived=true，立即失效。"""
    await vector_store.archive(tenant_id, doc_ids, archived=True, answer_cache=answer_cache)
