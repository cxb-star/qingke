"""路由回归：意图分类的 confidence 不得跳过检索。

修复前：classify_intent 返回 LLM 的意图置信度（常见 0.8~1.0），
        `_classify_route` 用它和 0.7 比较 → 直接 generate，向量库一次都不查。
修复后：只有“规则层已命中并带回文档”或“ticket 强信号”才跳过检索。

这些用例直接跑编译后的 LangGraph，覆盖三条分支：
  1. 高意图置信度 + 无规则命中 → 必须检索；
  2. 规则层命中 → 保持原快路径，不检索；
  3. 强信号 → 直接建单，不检索。
"""
import pytest

from agent.graph import build_graph
from knowledge.vector_store import FakeVectorStore


class _StubLLM:
    """意图分类返回固定高置信度；生成阶段返回固定答案。"""

    def __init__(self, intent_confidence=0.95):
        self.intent_confidence = intent_confidence
        self.prompts = []

    async def ainvoke(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if "intent" in prompt.lower():
            return '{"intent":"return","confidence":%s}' % self.intent_confidence
        return "退货政策：签收后 7 天内可无理由退货。"


class _SpyStore(FakeVectorStore):
    """记录检索次数；按预设结果返回，不依赖 embedding 打分。"""

    def __init__(self, hits=None):
        super().__init__()
        self.hits = hits if hits is not None else []
        self.search_calls = 0

    async def search(self, query, tenant_id, n=4):
        self.search_calls += 1
        return list(self.hits)

    async def get_text(self, tenant_id, doc_ids):
        return {d: "退货政策：签收后 7 天内可无理由退货。" for d in doc_ids}


def _retriever(store, rule_index=None):
    from knowledge.retriever import Retriever
    return Retriever(vector_store=store, embedding_model=lambda q: [0.1],
                     rule_index=rule_index or {})


async def _run(question, store, rule_index=None):
    llm = _StubLLM()
    retriever = _retriever(store, rule_index)
    graph = build_graph().compile()
    result = await graph.ainvoke({
        "question": question, "tenant_id": "t1", "user_id": "u1",
        "session_id": "s1", "llm": llm, "retriever": retriever,
        "ticket_store": None,
    })
    return result, store, llm


@pytest.mark.asyncio
async def test_high_intent_confidence_still_retrieves():
    """核心回归：LLM 说“我很确定这是退货意图”，也必须先去检索。"""
    store = _SpyStore([{"id": "d1", "score": 0.82, "text": "退货政策：签收后 7 天内可无理由退货。"}])

    result, store, _ = await _run("我要退货", store)

    assert store.search_calls >= 1, "意图置信度 0.95 不能成为跳过检索的理由"
    nodes = [t.get("node") for t in result.get("trace", [])]
    assert "retrieve_docs" in nodes
    assert result["confidence"] == pytest.approx(0.82, abs=1e-3)
    assert "7 天" in result["answer"]


@pytest.mark.asyncio
async def test_rule_hit_keeps_fast_path_without_retrieval():
    """规则层命中是原有快路径，不能被这次修复破坏。"""
    store = _SpyStore()
    store.add_docs("t1", {"d1": {"text": "退货政策文本", "metadata": {}}})

    result, store, _ = await _run("我要退货", store, rule_index={"t1:退货": ["d1"]})

    assert store.search_calls == 0, "规则层已命中时不应再打向量库"
    assert result["confidence"] == 1.0
    assert result["answer"]


@pytest.mark.asyncio
async def test_ticket_signal_skips_retrieval():
    store = _SpyStore()
    result, store, _ = await _run("我要转人工", store)
    assert store.search_calls == 0
    nodes = [t.get("node") for t in result.get("trace", [])]
    assert "ticket" in nodes


@pytest.mark.asyncio
async def test_high_confidence_with_empty_knowledge_does_not_generate_blind():
    """空库 + 高意图置信度：不能直接生成，要落到追问/转人工。"""
    store = _SpyStore([])

    result, store, _ = await _run("我要退货", store)

    assert store.search_calls >= 1
    assert result.get("need_human") is True
    assert result.get("answer") in (None, "")
