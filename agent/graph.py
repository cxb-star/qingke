"""LangGraph 状态图：节点编排 + 条件路由。"""
from langgraph.graph import StateGraph, START, END
from agent.state import AgentState
from agent.nodes import (
    classify_intent, retrieve_docs, route_after_retrieve,
    generate_answer, clarify_loop, ticket_if_needed, _route_key,
)


def build_graph() -> StateGraph:
    g = StateGraph(AgentState)

    g.add_node("classify_intent", classify_intent)
    g.add_node("retrieve_docs", retrieve_docs)
    g.add_node("generate_answer", generate_answer)
    g.add_node("clarify_loop", clarify_loop)
    g.add_node("ticket", ticket_if_needed)

    g.add_edge(START, "classify_intent")

    # classify_intent 后三路分流：
    #   规则层命中 ticket 信号 → 直接 ticket
    #   规则层命中关键词      → generate（跳过检索）
    #   未命中               → retrieve_docs → route_after_retrieve
    def _classify_route(state: AgentState) -> str:
        # 强信号 → 直接建单，不检索
        if state.get("intent") == "ticket":
            return "ticket"
        # 规则层已命中并带回了文档 → 直接生成（原有快路径）
        if state.get("retrieved_docs"):
            return "generate"
        # 其余一律先检索：意图分类的 confidence 只说明“问题类型判得准”，
        # 不代表知识库里有答案，不能拿它跳过检索。
        return "retrieve"

    g.add_conditional_edges(
        "classify_intent",
        _classify_route,
        {"ticket": "ticket", "generate": "generate_answer", "retrieve": "retrieve_docs"},
    )

    g.add_conditional_edges(
        "retrieve_docs",
        route_after_retrieve,
        {"generate": "generate_answer", "generate_reference": "generate_answer", "clarify": "clarify_loop"},
    )

    g.add_edge("generate_answer", END)

    g.add_conditional_edges(
        "clarify_loop",
        lambda s: "ticket" if s.get("need_human") else "retrieve_docs",
        {"ticket": "ticket", "retrieve_docs": "retrieve_docs"},
    )

    g.add_edge("ticket", END)
    return g
