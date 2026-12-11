"""混合检索管线：语义向量路 ∥ 直觉小模型路 → 大模型提示词优化层 → 合适数据返回。

三层设计（对应控制面板的"检索器选择"）：

  1. semantic   向量余弦召回（现有 Retriever._recall_vector，bge-m3 1024 维）
  2. intuition  直觉训练类小模型层：TF-IDF 词法排序器（零外部训练、纯标准库）。
                对短 query / 专有名词 / 语义模型"直觉盲区"做词频-逆文档强度打分，
                等价于一个在语料上"预训练"过的轻量排序器（可插拔换真模型）。
  3. llm_opt    普通大模型提示词优化层：用 LLM 把原始问题改写成检索增强 prompt
                （同义扩展 + 关键词抽取），再取一次向量路；LLM 缺失/失败自动降级。

merge：同一 doc 多路命中取 max(score)，最终 top_k 返回。
每路结果都带 via 标签，前端可按来源展示"哪层选的数据"。
"""
from __future__ import annotations

import asyncio
import inspect
import math
import re
from collections import Counter
from dataclasses import dataclass, field


@dataclass
class RetrievalHit:
    doc_id: str
    text: str
    score: float
    via: list[str]      # 命中的层标签 ["semantic","intuition","llm_opt"]
    content_version: int = 0


@dataclass
class RetrievalResult:
    hits: list[RetrievalHit] = field(default_factory=list)
    confidence: float = 0.0
    tiers_used: list[str] = field(default_factory=list)
    llm_opt_applied: bool = False
    optimized_query: str | None = None


_TOKEN_RE = re.compile(r"[A-Za-z0-9\u4e00-\u9fff]+")


def _tokenize(text: str) -> list[str]:
    """中英混合分词：英文按词，中文按单字（轻量，够 TF-IDF 排序用）。"""
    out = _TOKEN_RE.findall(text.lower())
    if not out:
        return []
    # 中文无空格，按单字补一份 token，保证"退货"能匹配"退/货"
    cjk = [ch for tok in out for ch in tok if "\u4e00" <= ch <= "\u9fff"]
    return out + cjk


class IntuitionRanker:
    """TF-IDF 直觉排序小模型：在语料上即时统计 IDF（语料=当前文档集），
    对 query 词打 TF-IDF 分。语料小（知识面板场景），O(N) 可接受。
    可插拔：换成 sklearn TfidfVectorizer 或真训练的小模型只需实现同一接口。"""

    def __init__(self, corpus: list[dict]):
        self._corpus = corpus
        self._df: Counter[str] = Counter()
        self._docs_tokens: list[Counter] = []
        n = len(corpus)
        for doc in corpus:
            tokens = _tokenize(doc.get("text", ""))
            tf = Counter(tokens)
            self._docs_tokens.append(tf)
            for t in tf:
                self._df[t] += 1
        self._n = n

    def _idf(self, term: str) -> float:
        df = self._df.get(term, 0)
        return math.log((self._n + 1) / (df + 1)) + 1.0 if df else 0.0

    def rank(self, query: str, top_k: int = 4) -> list[dict]:
        q_tokens = _tokenize(query)
        q_tf = Counter(q_tokens)
        scored = []
        for i, doc in enumerate(self._corpus):
            tf = self._docs_tokens[i]
            score = 0.0
            for term, qf in q_tf.items():
                if tf.get(term):
                    score += qf * self._idf(term) * min(tf[term], 4)  # tf 饱和防长文刷分
            if score > 0:
                scored.append({"doc_id": doc.get("doc_id", f"doc_{i}"),
                               "text": doc.get("text", ""),
                               "score": round(score, 4),
                               "via": "intuition",
                               "content_version": doc.get("content_version", 0)})
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]


async def expand_query(llm, question: str, docs_sample: list[str]) -> str | None:
    """async 入口：await LLM 调用，供 retriever 层统一消费。"""
    if llm is None:
        return None
    sample = "\n---\n".join(docs_sample[:3])
    prompt = (
        "你是检索查询优化器。给定用户问题和知识库片段，输出 2-3 个同义/近义关键词"
        "（用空格分隔，不超过 12 个字，不要句子，不要解释）。\n"
        f"用户问题：{question}\n知识库片段：\n{sample}\n优化后关键词："
    )
    try:
        # 兼容两种 LLM 形态：本项目统一是 llm.ainvoke(prompt) 对象；
        # 也支持把 async callable(prompt) 直接当 llm 传入的用法。
        if hasattr(llm, "ainvoke"):
            raw = await llm.ainvoke(prompt)
        else:
            raw = await llm(prompt)
        raw = (raw or "").strip()
        return raw[:60] or None
    except Exception:
        return None


class HybridRetriever:
    """组合 semantic + intuition + llm_opt 三层，输出统一命中列表。"""

    def __init__(self, retriever, vector_store, corpus_loader, llm=None,
                 enable_llm_opt: bool = True, top_k: int = 4):
        self._retriever = retriever          # 现有 Retriever（向量路复用）
        self._vs = vector_store
        self._corpus_loader = corpus_loader   # async (tenant_id) -> list[dict]（list_all 形状）
        self._llm = llm                       # async callable(prompt)->str（完整 LLMClient.ainvoke 包装）
        self.enable_llm_opt = enable_llm_opt
        self.top_k = top_k

    async def retrieve(self, question: str, tenant_id: str = "default") -> RetrievalResult:
        # 1) 语料（intuition 层需要全量小语料；文档量大时由 corpus_loader 做截断）
        docs = await self._corpus_loader(tenant_id)
        # 语料必须排除已归档文档：向量层由 Qdrant payload 过滤，
        # 直觉层直接读全量 list_all，这里不滤就会把下架文档捞回来。
        corpus = [{"doc_id": did, "text": info.get("text", ""),
                   "content_version": info.get("content_version", 0)}
                  for did, info in docs.items()
                  if not info.get("archived")]

        # 2) llm_opt：提示词优化（改写检索词），失败降级用原问题
        optimized = None
        if self.enable_llm_opt:
            sample_texts = [d["text"] for d in corpus if d["text"]][:3]
            optimized = await expand_query(
                self._llm, question, sample_texts) if self._llm else None
        probe = optimized or question
        llm_opt_ok = bool(optimized) and optimized.lower() != question.lower()

        # 3) 三路并行召回
        async def _semantic(text: str) -> list[dict]:
            try:
                return await self._retriever._recall_vector(text, tenant_id, self.top_k)
            except Exception:
                return []

        intuition_ranker = IntuitionRanker(corpus) if corpus else None

        results: list[dict] = []
        tiers: list[str] = []
        sem_hits = await _semantic(question)
        if sem_hits:
            results.extend(sem_hits)
            tiers.append("semantic")
        if optimized and optimized.lower() != question.lower():
            opt_hits = await _semantic(optimized)
            for h in opt_hits:
                h["via"] = "llm_opt"
            results.extend(opt_hits)
            tiers.append("llm_opt")
            if not self._retriever.embed:  # 向量路没配时，llm_opt 改写词走直觉层补位
                opt_rank = IntuitionRanker(corpus).rank(optimized, self.top_k) if corpus else []
                for h in opt_rank:
                    h["via"] = "llm_opt"
                results.extend(opt_rank)
        if intuition_ranker:
            int_hits = intuition_ranker.rank(probe, self.top_k)
            results.extend(int_hits)
            tiers.append("intuition")

        # 4) 合并：同 doc 多路 max(score)，intuition 层分数归一到 [0,1]（相对最高分）
        max_int = max((h["score"] for h in results if h.get("via") == "intuition"), default=0.0)
        merged: dict[str, RetrievalHit] = {}
        for h in results:
            did = h.get("doc_id", "")
            score = float(h.get("score", 0.0))
            if h.get("via") == "intuition" and max_int > 0:
                score = round(score / max_int, 4)  # 直觉层分数与向量层同量级化
            via = h.get("via", "unknown")
            cur = merged.get(did)
            if cur is None:
                merged[did] = RetrievalHit(doc_id=did, text=h.get("text", ""),
                                           score=score, via=[via],
                                           content_version=h.get("content_version", 0))
            else:
                cur.score = max(cur.score, score)
                if via not in cur.via:
                    cur.via.append(via)

        hits = sorted(merged.values(), key=lambda x: x.score, reverse=True)[:self.top_k]
        used_tiers: list[str] = []
        for t in tiers:
            if any(hit.via and any(v == t for v in hit.via) or (t == "intuition" and any("intuition" in v for v in hit.via)) for hit in hits):
                used_tiers.append(t)
        return RetrievalResult(
            hits=hits,
            confidence=hits[0].score if hits else 0.0,
            tiers_used=used_tiers,
            llm_opt_applied=llm_opt_ok,
            optimized_query=optimized if llm_opt_ok else None,
        )
