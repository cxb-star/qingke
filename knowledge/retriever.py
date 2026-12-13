"""检索：规则层 ∥ Embedding层 双路并行召回。

embedding_model 约定：callable(text) -> list[float]，为 None 时向量路返回空（双路退化为单路，行为与接 embedding 前一致）。
"""
import asyncio
import inspect
import logging
from dataclasses import dataclass, field

log = logging.getLogger("qingke.retriever")


@dataclass
class RetrievalResult:
    docs: list[dict] = field(default_factory=list)
    tier: str = ""          # "rule" | "vector" | "fused"
    confidence: float = 0.0
    source_refs: list[str] = field(default_factory=list)


class Retriever:
    def __init__(self, vector_store, embedding_model, rule_index: dict | None = None, top_k: int = 4):
        """
        vector_store: VectorStore 实例（PgVectorStore / FakeVectorStore / None）
        embedding_model: callable(text) -> list[float] | None
        """
        self.vector_store = vector_store
        self.embed = embedding_model
        self.rule_index = rule_index or {}
        self.top_k = top_k

    async def recall(self, query: str, tenant_id: str, top_k: int = 4) -> RetrievalResult:
        k = top_k if top_k else self.top_k
        rule_docs = await self._recall_rule(query, tenant_id)
        vec_docs = await self._recall_vector(query, tenant_id, k)
        # 直觉层补位：未配 embedding（或向量后端是内存 FakeStore、语义盲区）时，
        # 向量路恒为空。此时用全量语料做 TF-IDF 词法召回，否则入库的文档对 /chat 完全不可见。
        if not vec_docs:
            vec_docs = await self._recall_lexical(query, tenant_id, k)
        from knowledge.fusion import merge_and_rerank
        return merge_and_rerank(rule_docs, vec_docs, top_k=k)

    async def _recall_lexical(self, query: str, tenant_id: str, top_k: int) -> list[dict]:
        """词法兜底层：从 vector_store 拉当前租户的未归档语料，用 TF-IDF 打分。"""
        store = self.vector_store
        if store is None or not hasattr(store, "list_all"):
            return []
        try:
            docs = await store.list_all(tenant_id)
            corpus = [
                {"doc_id": did, "text": info.get("text", ""),
                 "content_version": info.get("content_version", 0)}
                for did, info in docs.items()
                if not info.get("archived") and info.get("text")
            ]
            if not corpus:
                return []
            from knowledge.retrieval import IntuitionRanker
            hits = IntuitionRanker(corpus).rank(query, top_k)
            if not hits:
                return []
            # 分数归一到 [0,1]，与向量层同量级，避免影响融合置信度阈值判断
            top = hits[0]["score"] or 1.0
            for h in hits:
                h["score"] = round(h["score"] / top, 4)
                h["via"] = "vector"
            return hits
        except Exception:
            log.warning("lexical_recall_failed tenant=%s", tenant_id)
            return []

    async def _recall_rule(self, query: str, tenant_id: str | None = None) -> list[dict]:
        """规则层：关键词命中 → 直接返回关联文档。"""
        q = query.lower()
        hits: list[dict] = []
        for keyword, doc_ids in self.rule_index.items():
            effective_keyword = keyword.split(":", 1)[-1]
            if effective_keyword in q:
                for did in doc_ids:
                    hits.append({"doc_id": did, "score": 1.0, "via": "rule",
                                 "tenant_id": keyword.split(":", 1)[0]})
        if tenant_id is not None:
            hits = [hit for hit in hits if hit["tenant_id"] == tenant_id]
        return hits

    async def _recall_vector(self, query: str, tenant_id: str, top_k: int) -> list[dict]:
        """Embedding层：向量召回。vector_store 或 embed 任一为 None 则返回空。"""
        if self.embed is None or self.vector_store is None:
            return []
        try:
            emb = self.embed(query)
            if inspect.isawaitable(emb):  # EmbeddingClient.embed 是 async，兼容同步 callable
                emb = await emb
            if emb is None:
                return []
            # 向量库支持直传向量时复用它，避免在 store 内部重复算一次 embedding；
            # 不支持的实现（如 FakeVectorStore）保持原有的 search(query) 调用路径。
            if getattr(self.vector_store, "supports_vector_query", False):
                results = await self.vector_store.search_by_vector(emb, tenant_id, top_k)
            else:
                results = await self.vector_store.search(query, tenant_id, top_k)
            return [
                {"doc_id": r["id"], "score": r["score"], "text": r.get("text", ""),
                "via": "vector",
                "content_version": r.get("content_version", 0)}
                for r in results
            ]
        except Exception:
            log.warning("vector_recall_failed tenant=%s", tenant_id)
            return []
