"""agent/nodes.py + knowledge/retriever.py 单元测试。

运行：cd qingke && python -m pytest tests/test_nodes.py -v

覆盖范围（对应需求确认的 7 条不可变行为 + 新增 LLM 兜底层）：
  行为1  强信号 → ticket，confidence=1.0，不走检索
  行为2  规则层命中 → confidence=1.0 直出
  行为3  retriever=None → retrieve_docs 降级 skipped
  行为4  route_after_retrieve 三段阈值
  行为5  llm=None → generate_answer 返回 "LLM 未配置"
  行为6  ticket_store=None → 降级 skipped_no_store
  行为7  trace 条目含 node/tier/status 字段
  新增A  LLM 兜底成功 → 返回分类结果
  新增B  LLM 抛 LLMUnavailable → 回退 confidence=0.0
  新增C  LLM 输出非法 JSON / 非法 intent → 回退
  新增D  embedding=None → recall 行为与接 embedding 前一致（仅规则路）
  新增E  embedding 有值 → 向量结果进融合
"""
import asyncio
import json

import pytest

from agent.nodes import (
    classify_intent, retrieve_docs, route_after_retrieve,
    generate_answer, ticket_if_needed, _parse_llm_json,
)
from knowledge.retriever import Retriever, RetrievalResult
from knowledge.vector_store import FakeVectorStore
from guardrails.timeout import LLMUnavailable


# ── 测试桩 ───────────────────────────────────────────


def _make_vs(docs: dict) -> FakeVectorStore:
    vs = FakeVectorStore()
    for did, text in docs.items():
        vs.add_docs("t1", {did: {"text": text}})
    return vs

class FakeLLM:
    """模拟 llm.ainvoke，返回预设文本或抛异常。"""

    def __init__(self, reply: str = "", fail: bool = False, delay: float = 0.0):
        self.reply = reply
        self.fail = fail
        self.delay = delay
        self.calls = 0

    async def ainvoke(self, prompt: str) -> str:
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise ConnectionError("llm down")
        return self.reply


class FakeChroma:
    def __init__(self, docs: dict[str, str] | None = None):
        self._docs = docs or {}

    def get_collection(self, name: str):
        return self

    def get(self, ids: list[str]):
        found = {i: self._docs.get(i) for i in ids if i in self._docs}
        if not found:
            return {"documents": []}
        return {"documents": list(found.values())}


class FakeEmbedding:
    """embed(text) -> 伪向量，测试融合路径用。"""

    def __init__(self):
        self._called = False

    def __call__(self, text: str) -> list[float]:
        self._called = True
        return [0.1] * 8


# ── 行为1：强信号直接 ticket ──────────────────────────

@pytest.mark.asyncio
async def test_classify_strong_signal_ticket():
    state = {"question": "我要投诉，转人工！", "tenant_id": "t1"}
    r = await classify_intent(state)
    assert r["intent"] == "ticket"
    assert r["confidence"] == 1.0
    assert r["tier"] == "rule"
    assert r["trace"][0]["result"] == "ticket"


# ── 行为2：规则层命中直出 ─────────────────────────────

@pytest.mark.asyncio
async def test_classify_rule_hit_direct():
    retriever = Retriever(vector_store=_make_vs({"doc1": "退货政策文本"}),
                          embedding_model=None,
                          rule_index={"t1:退货": ["doc1"]})
    state = {"question": "我买的衣服要退货", "tenant_id": "t1", "retriever": retriever}
    r = await classify_intent(state)
    assert r["intent"] == "auto"
    assert r["confidence"] == 1.0
    assert r["tier"] == "rule"
    assert len(r["retrieved_docs"]) == 1
    assert r["retrieved_docs"][0]["text"] == "退货政策文本"
    assert r["sources"] == ["[来源1]"]


# ── 行为3：retriever=None 降级 ─────────────────────────

@pytest.mark.asyncio
async def test_retrieve_docs_retriever_none():
    state = {"question": "任意问题", "tenant_id": "t1"}  # 无 retriever
    r = await retrieve_docs(state)
    assert r["confidence"] == 0.0
    assert r["trace"][0]["status"] == "skipped"


# ── 行为4：路由三段阈值 ───────────────────────────────

@pytest.mark.asyncio
async def test_route_thresholds():
    assert await route_after_retrieve({"confidence": 0.8}) == "generate"
    assert await route_after_retrieve({"confidence": 0.5}) == "generate_reference"
    assert await route_after_retrieve({"confidence": 0.1}) == "clarify"
    assert await route_after_retrieve({}) == "clarify"  # 缺省 0.0


# ── 行为5：llm=None 时 generate_answer 兜底 ───────────

@pytest.mark.asyncio
async def test_generate_llm_none():
    state = {"question": "q", "retrieved_docs": [], "llm": None}
    r = await generate_answer(state)
    assert "LLM 未配置" in r["answer"]
    assert r["need_human"] is True


# ── 行为6：ticket_store=None 降级 ──────────────────────

@pytest.mark.asyncio
async def test_ticket_store_none():
    state = {"user_id": "u1", "tenant_id": "t1", "question": "q"}
    r = await ticket_if_needed(state)
    assert r["created_ticket"] is False
    assert r["trace"][0]["status"] == "skipped_no_store"


# ── 新增A：LLM 兜底成功 ────────────────────────────────

@pytest.mark.asyncio
async def test_classify_llm_fallback_success():
    llm = FakeLLM(reply=json.dumps({"intent": "refund", "confidence": 0.85, "reason": "x"}))
    retriever = Retriever(vector_store=None, embedding_model=None, rule_index={})  # 规则层 miss
    state = {"question": "我上个月的钱能退吗", "tenant_id": "t1",
             "retriever": retriever, "llm": llm}
    r = await classify_intent(state)
    assert r["intent"] == "refund"
    assert r["confidence"] == 0.85
    assert r["tier"] == "llm"
    assert r["trace"][0]["node"] == "classify_intent"
    assert r["trace"][0]["tier"] == "llm"


# ── 新增B：LLM 失败回退 ────────────────────────────────

@pytest.mark.asyncio
async def test_classify_llm_failure_fallback(monkeypatch):
    """LLMUnavailable → 回退 confidence=0.0（行为3延伸，降级不中断主链路）。"""
    llm = FakeLLM(fail=True)

    # 缩短重试间隔，加快测试
    import config
    monkeypatch.setattr(config.settings, "max_retries", 1)
    monkeypatch.setattr(config.settings, "retry_delay_s", 0.01)

    retriever = Retriever(vector_store=None, embedding_model=None, rule_index={})
    state = {"question": "随便问问", "tenant_id": "t1", "retriever": retriever, "llm": llm}
    r = await classify_intent(state)
    assert r["confidence"] == 0.0
    assert r["tier"] == "rule"
    assert r["trace"][0]["result"] == "miss"
    assert llm.calls >= 1  # 确实尝试过 LLM


# ── 新增C：非法输出回退 ────────────────────────────────

@pytest.mark.asyncio
async def test_classify_llm_invalid_json():
    llm = FakeLLM(reply="这不是JSON")
    retriever = Retriever(vector_store=None, embedding_model=None, rule_index={})
    state = {"question": "x", "tenant_id": "t1", "retriever": retriever, "llm": llm}
    r = await classify_intent(state)
    assert r["confidence"] == 0.0  # 回退，不中断


@pytest.mark.asyncio
async def test_classify_llm_invalid_intent():
    llm = FakeLLM(reply=json.dumps({"intent": "unknown_category", "confidence": 0.9}))
    retriever = Retriever(vector_store=None, embedding_model=None, rule_index={})
    state = {"question": "x", "tenant_id": "t1", "retriever": retriever, "llm": llm}
    r = await classify_intent(state)
    assert r["confidence"] == 0.0  # 白名单外 → 视为 LLM 失败回退


def test_parse_llm_json_markdown_wrapped():
    raw = '```json\n{"intent": "promo", "confidence": 0.9}\n```'
    data = _parse_llm_json(raw)
    assert data is not None
    assert data["intent"] == "promo"


# ── 新增D：embedding=None 行为不变 ─────────────────────

@pytest.mark.asyncio
async def test_recall_without_embedding_single_path():
    """embed=None：向量路返回空，结果只含规则路，tier=rule 语义不变。"""
    retriever = Retriever(vector_store=None, embedding_model=None,
                          rule_index={"t1:退款": ["doc_r1"]})
    r = await retriever.recall("我要退款", "t1")
    assert len(r.docs) == 1
    assert r.docs[0]["via"] == "rule"
    assert r.docs[0]["score"] == 1.0
    assert r.confidence == 1.0
    assert r.source_refs == ["[来源1]"]


# ── 新增E：embedding 有值时双路融合 ────────────────────

@pytest.mark.asyncio
async def test_recall_vector_path_fused():
    class _Col:
        def query(self, *, query_embeddings, n_results, **_kw):
            """Chroma 真实签名是 keyword-only 参数。"""
            return {"ids": [["doc_v1", "doc_v2"]],
                    "distances": [[0.2, 0.6]],
                    "documents": [["向量文档A", "向量文档B"]]}

    class _VecStore(FakeVectorStore):
        async def search(self, query, tenant_id, n=4):
            return [
                {"id": "doc_v1", "score": 0.8, "text": "向量文档A"},
                {"id": "doc_v2", "score": 0.4, "text": "向量文档B"},
            ]

    embed = FakeEmbedding()
    retriever = Retriever(vector_store=_VecStore(), embedding_model=embed,
                          rule_index={"t1:退款": ["doc_r1"]})
    r = await retriever.recall("退款怎么办", "t1")
    assert embed._called  # embedding 被调用了
    vias = {d["via"] for d in r.docs}
    assert "rule" in vias and "vector" in vias
    # 融合后 top1 应是规则命中的 doc_r1（score=1.0 > 向量 0.8）
    assert r.docs[0]["doc_id"] == "doc_r1"
    assert r.tier == "fused"


# ── 行为7：trace 字段结构 ─────────────────────────────

@pytest.mark.asyncio
async def test_trace_shape_consistent():
    """所有节点 trace 条目必须含 node 字段；分类/检索条目含 tier。"""
    retriever = Retriever(vector_store=_make_vs({"doc1": "退货政策文本"}), embedding_model=None,
                          rule_index={"t1:退货": ["d1"]})
    r = await classify_intent({"question": "退货", "tenant_id": "t1", "retriever": retriever})
    for t in r["trace"]:
        assert "node" in t
    r2 = await retrieve_docs({"question": "退货", "tenant_id": "t1", "retriever": retriever})
    for t in r2["trace"]:
        assert "node" in t and "tier" in t

# -- 新增 F：embedding 有值 + vector_store 有向量 -> recall 命中向量路
@pytest.mark.asyncio
async def test_recall_vector_with_embedding_and_docs():
    vs = FakeVectorStore()
    vs.add_docs('t1', {'doc_v': {'text': 'vector doc', 'embedding': [0.7, 0.7]}})
    embed = FakeEmbedding()
    retriever = Retriever(vector_store=vs, embedding_model=embed, rule_index={})
    r = await retriever.recall('vector related', 't1')
    assert embed._called
    assert len(r.docs) >= 1
    assert r.tier in ('single', 'vector', 'fused')


# -- 新增 G：embedding 有值但 vector_store 无向量数据 -> 向量路降级空
@pytest.mark.asyncio
async def test_recall_vector_empty_when_no_vectors():
    vs = FakeVectorStore()
    embed = FakeEmbedding()
    retriever = Retriever(vector_store=vs, embedding_model=embed, rule_index={'t1:refund': ['doc_r1']})
    r = await retriever.recall('i want refund', 't1')
    assert len(r.docs) == 1
    assert r.docs[0]['via'] == 'rule'
    assert r.confidence == 1.0
    assert r.tier == 'single'

