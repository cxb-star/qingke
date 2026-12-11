"""文档入库：上传 -> 切块 -> Embedding -> 写入 VectorStore（tenant 隔离）。"""
import hashlib

from knowledge.vector_store import VectorStore


async def ingest_document(vector_store: VectorStore, tenant_id: str,
                          content: str, doc_type: str = "policy",
                          doc_ids: list[str] | None = None,
                          chunk_size: int = 500, chunk_overlap: int = 50,
                          embedding_model=None, answer_cache=None,
                          metadata_extra: dict | None = None):
    """切块 -> Embed -> 写入 VectorStore。
    doc_type 用于后续 where 过滤：doc_type=policy AND archived=false AND expiry_date > NOW()
    metadata_extra：追加进每块 metadata 的字段（如 keyword/title），默认 None 不改变旧行为。
    """
    from knowledge.lifecycle import expiry_date
    chunks = _chunk(content, chunk_size, chunk_overlap)
    # doc_id 带上内容指纹：同一份文档重放幂等，不同文档不会互相覆盖
    # （旧实现固定 chunk_{i}_{n}，第二篇文档会撞主键 / 覆盖前一篇）
    digest = hashlib.sha1(content.encode("utf-8")).hexdigest()[:12]
    ids = doc_ids or [f"doc_{digest}_chunk_{i}" for i in range(len(chunks))]
    # 内容版本：整篇文档哈希，所有 chunk 共享同一 content_version（缓存失效用）
    from content_versions import content_version
    cv = content_version(content)
    base_meta = {"doc_type": doc_type, "archived": False, "expiry_date": expiry_date(),
                 "content_version": cv}
    if metadata_extra:
        base_meta.update(
            {k: v for k, v in metadata_extra.items() if v not in (None, "")}
        )
    metadatas = [dict(base_meta) for _ in chunks]
    embeddings = None
    if embedding_model is not None:
        import asyncio
        embeddings = await asyncio.gather(*[embedding_model(c) for c in chunks])
        # 只保留成功的那几条，并保持 text / id / metadata / embedding 严格同序
        keep = [i for i, e in enumerate(embeddings) if e is not None]
        chunks = [chunks[i] for i in keep]
        ids = [ids[i] for i in keep]
        metadatas = [metadatas[i] for i in keep]
        embeddings = [embeddings[i] for i in keep]
    await vector_store.add(tenant_id, ids, chunks, metadatas, embeddings,
                           answer_cache=answer_cache)
    return chunks


def _chunk(text: str, size: int, overlap: int) -> list[str]:
    """滑动窗口切块。"""
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end])
        start += size - overlap
    return chunks
