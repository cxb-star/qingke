"""MCP 标准化接口：换 App 零代码改动。

每个 tenant 独立 Redis key 命名空间；向量数据用 Qdrant payload ``tenant_id`` 过滤隔离。
换客户只换配置，代码不改。

三个 HTTP 端点（``/mcp/*``），与 ``/chat`` ``/tickets`` 共享 ``app.state`` 的
graph / ticket_store / auth，全部走 ``require_tenant`` 多租户鉴权：

* ``POST /mcp/chat``     → 调用 agent graph（复用 /chat 全链路：限流+guard+trace+落库）
* ``POST /mcp/tickets``  → 工单查询（open 列表 / 单条详情，与 /tickets 同源）
* ``GET  /mcp/tickets``  → 工单列表（与 ``GET /tickets`` 完全等价，支持 status 过滤）
* ``GET  /mcp/tickets/{ticket_no}`` → 单条详情（与 ``GET /tickets/{ticket_no}`` 等价）
* ``GET  /mcp/health``   → 健康检查（无鉴权，返回 app.state 组件注入状态）

协议层复用现有 HTTP + 多租户鉴权，零新增第三方依赖。
"""
from fastapi import APIRouter, Request

from app.auth import require_tenant
from app.routes import (
    ChatRequest,
    TicketTransitionRequest,
    chat as _chat_impl,
    get_ticket as _get_ticket_impl,
    list_tickets as _list_tickets_impl,
    transition_ticket as _transition_ticket_impl,
)

mcp_router = APIRouter(prefix="/mcp")


@mcp_router.get("/capabilities")
async def mcp_capabilities(request: Request):
    """能力体检（MCP 别名）：与 GET /capabilities 等价，供前端经 /mcp 代理访问。"""
    from app import capabilities as caps
    return caps.check(request.app.state)


@mcp_router.get("/health")
async def mcp_health(request: Request):
    """MCP 客户端探活：与 /health 等价，额外返回服务组件注入状态。"""
    st = request.app.state
    components = {
        "redis": hasattr(st, "redis"),
        "llm": hasattr(st, "llm"),
        "vector_store": hasattr(st, "vector_store"),
        "ticket_store": hasattr(st, "ticket_store"),
        "auth": getattr(st, "auth", None) is not None,
    }
    ok = all(components.values())
    return {"status": "ok" if ok else "degraded", "components": components}


@mcp_router.post("/chat")
async def mcp_chat(req: ChatRequest, request: Request):
    """MCP chat：直接复用 /chat 的 handler（同一签名：ChatRequest + Request）。

    鉴权契约与 /chat 完全一致：无凭证 401、tenant mismatch 403、
    限流 / guard / graph / trace / 落库 全链路共享。
    """
    return await _chat_impl(req, request)


@mcp_router.post("/tickets")
async def mcp_tickets(req: dict | None = None, request: Request = None):
    """MCP tickets：查询该可信 tenant 下工单。

    body 形如 ``{"ticket_no": "TK-1"}`` 查单条；省略 / 不传则返回 open 列表。
    鉴权与 /tickets 一致：无凭证 401、越权 403。
    """
    trusted = await require_tenant(request, None)
    store = request.app.state.ticket_store
    if req and req.get("ticket_no"):
        data = await store.get(trusted, str(req["ticket_no"]))
        return {"ticket_no": str(req["ticket_no"]), "ticket": data}
    open_ids = await store.list_open(trusted)
    return {"open": open_ids}


@mcp_router.get("/tickets")
async def mcp_list_tickets(request: Request, status: str = "open"):
    """MCP 工单列表：直接复用 /tickets 的 handler，返回 {tickets: [...]} 与前端契约一致。"""
    return await _list_tickets_impl(request, status)


@mcp_router.get("/tickets/{ticket_no}")
async def mcp_get_ticket(ticket_no: str, request: Request):
    """MCP 单条工单：直接复用 /tickets/{ticket_no} 的 handler（含 history）。"""
    return await _get_ticket_impl(ticket_no, request)


@mcp_router.post("/tickets/{ticket_no}")
async def mcp_transition_ticket(ticket_no: str, req: dict, request: Request):
    """MCP 工单流转：与 POST /tickets/{ticket_no} 等价（状态机校验同源）。"""
    transition_req = TicketTransitionRequest(**req, ticket_no=ticket_no)
    return await _transition_ticket_impl(ticket_no, transition_req, request)
