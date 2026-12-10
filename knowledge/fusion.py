"""融合排序：规则层 ∥ 向量层结果合并，按综合置信度排序。

top_k 语义：每路各自保留 top_k（截断前），合并去重后按 score 降序，最后取前 top_k。
"""
from knowledge.retriever import RetrievalResult


def merge_and_rerank(rule_docs: list[dict], vector_docs: list[dict],
                     top_k: int = 4) -> RetrievalResult:
    """
    融合策略：
      rule_score   = 1.0（命中即最高分）
      vector_score = 余弦相似度 [0,1]
      final_score  = max(rule, vector)  # 同一 doc 双路命中取最高
      每路先截断 top_k 再合并，保证单路爆量时不会挤掉另一路的结果
    """
    rule_docs = list(rule_docs)[:top_k]
    vector_docs = list(vector_docs)[:top_k]

    seen: dict[str, dict] = {}
    for d in rule_docs:
        did = d["doc_id"]
        seen[did] = {"doc_id": did, "score": 1.0, "via": "rule",
                     **{k: v for k, v in d.items() if k not in ("doc_id", "score")}}
    for d in vector_docs:
        did = d["doc_id"]
        if did in seen:
            seen[did]["score"] = max(seen[did]["score"], d.get("score", 0.0))
            seen[did]["via"] = "fused"
            for k, v in d.items():
                if k not in ("doc_id", "score", "via"):
                    seen[did][k] = v
        else:
            seen[did] = {"doc_id": did, "score": d.get("score", 0.0), "via": "vector",
                         **{k: v for k, v in d.items() if k not in ("doc_id", "score")}}
    ranked = sorted(seen.values(), key=lambda x: x["score"], reverse=True)[:top_k]
    confidence = ranked[0]["score"] if ranked else 0.0
    source_refs = [f"[来源{i+1}]" for i in range(len(ranked))]
    if not ranked:
        tier = "none"
    elif {d["via"] for d in ranked} >= {"rule", "vector"} or "fused" in {d["via"] for d in ranked}:
        tier = "fused"
    else:
        tier = "single"
    return RetrievalResult(docs=ranked, tier=tier,
                           confidence=confidence, source_refs=source_refs)
