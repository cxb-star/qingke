"""LangGraph 状态图：节点编排 + 条件路由。"""
from langgraph.graph import StateGraph, START, END
from agent.state import AgentState
from agent.nodes import (
    classify_intent, retrieve_docs, route_after_retrieve,
    generate_answer, clarify_loop, ticket_if_needed, _route_key,
)
from config import settings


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
    tool_routing = bool(getattr(settings, "agent_tool_routing", False))

    def _classify_route(state: AgentState) -> str:
        # 强信号 → 直接建单，不检索
        if state.get("intent") == "ticket":
            return "ticket"
        # 规则层已命中并带回了文档 → 直接生成（原有快路径）
        if state.get("retrieved_docs"):
            return "generate"
        # 未命中：工具路由开启时先让 LLM 规划动作；否则直接检索（旧行为）
        return "plan" if tool_routing else "retrieve"

    g.add_conditional_edges(
        "classify_intent",
        _classify_route,
        ({"ticket": "ticket", "generate": "generate_answer",
          "retrieve": "retrieve_docs", "plan": "plan_action"}
         if tool_routing else
         {"ticket": "ticket", "generate": "generate_answer", "retrieve": "retrieve_docs"}),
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

    if tool_routing:
        from agent.nodes import (
            plan_action, call_tool, generate_from_tool, route_after_plan,
        )
        g.add_node("plan_action", plan_action)
        g.add_node("call_tool", call_tool)
        g.add_node("generate_from_tool", generate_from_tool)

        g.add_conditional_edges(
            "plan_action", route_after_plan,
            {"direct": "generate_from_tool", "tool": "call_tool"},
        )
        # 工具执行后：
        #   lookup_policy → 复用既有置信度路由（≥0.7 生成 / 0.4~0.7 标参考 / <0.4 追问）
        #   search_order / create_ticket → 直接基于工具结果生成
        def _after_tool(state: AgentState) -> str:
            plan = state.get("plan") or {}
            if plan.get("tool") != "lookup_policy":
                return "generate_tool"
            c = state.get("confidence", 0.0)
            if c >= 0.7:
                return "generate"
            if c >= 0.4:
                return "generate_reference"
            return "clarify"

        g.add_conditional_edges(
            "call_tool", _after_tool,
            {"generate": "generate_answer", "generate_reference": "generate_answer",
             "clarify": "clarify_loop", "generate_tool": "generate_from_tool"},
        )
        g.add_edge("generate_from_tool", END)

    return g
