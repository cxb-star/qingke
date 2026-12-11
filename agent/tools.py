"""Agent 工具目录：供 ReAct 工具路由节点（plan_action / call_tool）使用。

设计：
  * 工具 schema 与实现分离：TOOL_SCHEMAS 给 LLM（OpenAI 兼容 tools 参数），
    run_tool() 是本地 dispatcher，按名字分发到具体实现；
  * 每个工具都是 async，失败不抛出，而是返回 {"ok": False, "error": ...}
    让 LLM 自己决定下一步（而非整条链路 500）；
  * 工具体本身不碰 LLM——工具只是"能力"，"什么时候用哪个工具"由 plan_action
    节点的 LLM 决定，二者解耦，方便单独测试 / 灰度。

工具清单（客服域最小集合）：
  search_order   查订单/查物流（占位实现：无订单系统接入时返回明确说明，
                 而非编造，符合"答不上绝不硬答"的项目原则）
  lookup_policy  显式查知识库（等价于把隐式 RAG 检索暴露成可被 LLM 选用的工具；
                 内部复用 Retriever.recall，不重复造轮子）
  create_ticket  主动建工单（复用 MultiLevelFallback.handle_user_request_human，
                 幂等、webhook、badcase 全链路不变）
"""
from typing import Any, Awaitable, Callable

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_order",
            "description": "查询订单 / 物流状态。需要一个订单号参数 order_id。"
            "（当前为占位实现：若未接入订单系统，会明确告知无法查询，不会编造。）",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "订单号，如 A20260101001"},
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_policy",
            "description": "检索知识库文档（政策/规则/FAQ）。输入自然语言查询，返回相关文档片段与置信度。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索用的自然语言问题"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_ticket",
            "description": "为用户创建人工客服工单（转人工）。需要用户问题摘要。",
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string", "description": "工单摘要，供人工客服快速了解诉求"},
                },
                "required": ["summary"],
            },
        },
    },
]

# 工具名 -> 实现。ctx 是运行时注入的依赖包（见 agent/nodes.py plan_action 节点）。
ToolImpl = Callable[..., Awaitable[dict]]


async def _tool_search_order(tenant_id: str, args: dict, ctx: "ToolContext") -> dict:
    order_id = str(args.get("order_id", "")).strip()
    if not order_id:
        return {"ok": False, "error": "缺少 order_id 参数"}
    # 占位实现：没有接入订单/物流系统前，明确告知而非编造。
    # 未来接真实系统时，只需替换此实现（ctx 已预留 order_service 字段）。
    service = getattr(ctx, "order_service", None)
    if service is not None:
        return await service.query(order_id)
    return {
        "ok": True,
        "result": None,
        "message": f"订单 {order_id}：暂未接入订单查询系统，无法自动查询，已建议转人工客服核实。",
    }


async def _tool_lookup_policy(tenant_id: str, args: dict, ctx: "ToolContext") -> dict:
    query = str(args.get("query", "")).strip()
    if not query:
        return {"ok": False, "error": "缺少 query 参数"}
    retriever = ctx.retriever
    if retriever is None:
        return {"ok": False, "error": "知识库未配置"}
    result = await retriever.recall(query, tenant_id)
    docs = []
    if retriever.vector_store is not None:
        from agent.nodes import _fetch_doc_texts
        filled = await _fetch_doc_texts(retriever, result.docs, tenant_id)
        docs = [
            {"doc_id": d.get("doc_id"), "text": d.get("text", ""), "score": d.get("score")}
            for d in filled
        ]
    return {
        "ok": True,
        "result": docs,
        "confidence": result.confidence,
        "message": f"检索到 {len(docs)} 篇相关文档，最高置信度 {result.confidence:.2f}",
    }


async def _tool_create_ticket(tenant_id: str, args: dict, ctx: "ToolContext") -> dict:
    summary = str(args.get("summary", "")).strip()
    if not summary:
        return {"ok": False, "error": "缺少 summary 参数"}
    fallback = ctx.fallback
    if fallback is None:
        return {"ok": False, "error": "工单服务未配置"}
    result = await fallback.handle_user_request_human(
        tenant_id=tenant_id,
        user_id=ctx.user_id,
        question=summary,
        history=ctx.history,
    )
    return {
        "ok": True,
        "result": {"ticket_no": result.get("ticket_no", "")},
        "message": result.get("message", ""),
        "ticket_no": result.get("ticket_no", ""),
    }


_TOOL_REGISTRY: dict[str, ToolImpl] = {
    "search_order": _tool_search_order,
    "lookup_policy": _tool_lookup_policy,
    "create_ticket": _tool_create_ticket,
}


class ToolContext:
    """工具执行所需的运行时依赖包，由 plan_action / call_tool 节点组装。"""

    def __init__(self, tenant_id: str, user_id: str, history: list[dict],
                 retriever: Any = None, fallback: Any = None,
                 order_service: Any = None):
        self.tenant_id = tenant_id
        self.user_id = user_id
        self.history = history
        self.retriever = retriever
        self.fallback = fallback
        self.order_service = order_service


async def run_tool(name: str, args: dict, ctx: ToolContext) -> dict:
    """按名字分发到具体工具实现；未知工具 / 实现失败统一返回 ok=False，不抛异常。"""
    impl = _TOOL_REGISTRY.get(name)
    if impl is None:
        return {"ok": False, "error": f"未知工具: {name}", "tool": name}
    try:
        result = await impl(ctx.tenant_id, args, ctx)
        result.setdefault("tool", name)
        return result
    except Exception as e:
        return {"ok": False, "error": f"工具 {name} 执行异常: {e}", "tool": name}
