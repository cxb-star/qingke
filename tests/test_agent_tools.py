"""Agent 工具路由（ReAct 升级）测试。

覆盖：
  * tools.run_tool 三个工具的分发 + 未知工具/异常兜底
  * plan_action：LLM 无工具能力 / 抛错 / 返回 tool_calls / 直接回答 四条分支
  * call_tool：lookup_policy 回填 retrieved_docs/confidence；create_ticket 回填工单号
  * graph：AGENT_TOOL_ROUTING 关闭时节点集合与旧版一致（零回归）
"""
import asyncio
import json

import pytest

from agent.tools import TOOL_SCHEMAS, ToolContext, run_tool
from agent.nodes import plan_action, call_tool, generate_from_tool, route_after_plan


class ToolFakeLLM:
    """可控的 LLM 桩：按预设返回 content 或 tool_calls，可模拟不支持 tools。"""

    def __init__(self, tool_calls=None, content="", unsupported=False, fail=False):
        self.tool_calls = tool_calls or []
        self.content = content
        self.unsupported = unsupported
        self.fail = fail
        self.calls = 0

    async def ainvoke(self, prompt):
        self.calls += 1
        return self.content

    async def ainvoke_with_tools(self, prompt, tools):
        self.calls += 1
        if self.unsupported:
            raise NotImplementedError("tools unsupported")
        if self.fail:
            raise ConnectionError("boom")
        return {"content": self.content, "tool_calls": self.tool_calls}


def _tc(name, args):
    return [{"id": "call_1", "function": {"name": name, "arguments": json.dumps(args)}}]


def test_tool_schemas_have_required_three():
    names = {t["function"]["name"] for t in TOOL_SCHEMAS}
    assert names == {"search_order", "lookup_policy", "create_ticket"}


def test_run_tool_unknown_returns_not_ok():
    ctx = ToolContext("t1", "u1", [])
    out = asyncio.run(run_tool("nope", {}, ctx))
    assert out["ok"] is False and "未知工具" in out["error"]


def test_run_tool_search_order_without_service_is_explicit():
    ctx = ToolContext("t1", "u1", [])
    out = asyncio.run(run_tool("search_order", {"order_id": "A1"}, ctx))
    assert out["ok"] is True
    # 未接入订单系统时明确说明，不编造
    assert "未接入" in out["message"]


def test_run_tool_impl_exception_is_swallowed():
    class BoomCtx(ToolContext):
        pass

    ctx = ToolContext("t1", "u1", [])
    # order_service 抛异常时 run_tool 应兜底为 ok=False，不向外抛
    class BadService:
        async def query(self, oid):
            raise RuntimeError("down")

    ctx.order_service = BadService()
    out = asyncio.run(run_tool("search_order", {"order_id": "A1"}, ctx))
    assert out["ok"] is False


def test_plan_action_tools_unsupported_falls_back_to_lookup():
    llm = ToolFakeLLM(unsupported=True)
    out = asyncio.run(plan_action({"question": "退款政策", "llm": llm, "tenant_id": "t1"}))
    assert out["plan"]["tool"] == "lookup_policy"


def test_plan_action_error_falls_back():
    llm = ToolFakeLLM(fail=True)
    out = asyncio.run(plan_action({"question": "x", "llm": llm, "tenant_id": "t1"}))
    assert out["plan"]["tool"] == "lookup_policy"


def test_plan_action_no_llm_defaults_lookup():
    out = asyncio.run(plan_action({"question": "x", "tenant_id": "t1"}))
    assert out["plan"]["tool"] == "lookup_policy"


def test_plan_action_parses_tool_call():
    llm = ToolFakeLLM(tool_calls=_tc("search_order", {"order_id": "A2026"}))
    out = asyncio.run(plan_action({"question": "我的订单 A2026 到哪了", "llm": llm, "tenant_id": "t1"}))
    assert out["plan"]["tool"] == "search_order"
    assert out["plan"]["args"]["order_id"] == "A2026"


def test_plan_action_direct_answer():
    llm = ToolFakeLLM(content="你好，很高兴为您服务")
    out = asyncio.run(plan_action({"question": "你好", "llm": llm, "tenant_id": "t1"}))
    assert out["plan"]["tool"] == "direct_answer"
    assert "你好" in out["content_hint"]


def test_route_after_plan():
    assert route_after_plan({"plan": {"tool": "direct_answer"}}) == "direct"
    assert route_after_plan({"plan": {"tool": "lookup_policy"}}) == "tool"


def test_call_tool_lookup_policy_backfills():
    from knowledge.retriever import Retriever
    from knowledge.vector_store import FakeVectorStore

    vs = FakeVectorStore()
    vs.add_docs("t1", {"d1": {"text": "退款需要 7 天内申请"}})
    r = Retriever(vs, embedding_model=None, rule_index={"t1:退款": ["d1"]})

    state = {"plan": {"tool": "lookup_policy", "args": {"query": "退款"}},
             "tenant_id": "t1", "retriever": r}
    out = asyncio.run(call_tool(state))
    assert out["tool_result"]["ok"] is True
    assert "retrieved_docs" in out
    assert out["confidence"] == pytest.approx(1.0, abs=0.01)


def test_call_tool_create_ticket_backfills_ticket_no():
    class FakeFallback:
        async def handle_user_request_human(self, tenant_id, user_id, question, history):
            return {"ticket_no": "T-ABC123", "message": "已建单"}

    state = {"plan": {"tool": "create_ticket", "args": {"summary": "要投诉"}},
             "tenant_id": "t1", "user_id": "u1", "fallback": FakeFallback()}
    out = asyncio.run(call_tool(state))
    assert out["ticket_no"] == "T-ABC123"
    assert out["created_ticket"] is True
    assert out["need_human"] is True


def test_graph_off_matches_legacy_nodes(monkeypatch):
    import importlib
    import config
    import agent.graph as g

    monkeypatch.setattr(config.settings, "agent_tool_routing", False)
    importlib.reload(g)
    nodes = set(g.build_graph().compile().get_graph().nodes.keys())
    assert "plan_action" not in nodes
    assert {"classify_intent", "retrieve_docs", "generate_answer", "clarify_loop", "ticket"} <= nodes


def test_graph_on_includes_tool_nodes(monkeypatch):
    import importlib
    import config
    import agent.graph as g

    monkeypatch.setattr(config.settings, "agent_tool_routing", True)
    importlib.reload(g)
    nodes = set(g.build_graph().compile().get_graph().nodes.keys())
    assert {"plan_action", "call_tool", "generate_from_tool"} <= nodes
