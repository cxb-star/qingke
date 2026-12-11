# 倾客 · 6 小时 Agent 方向升级记录

> 时间：2026-12-11 · 范围：在既有 RAG 客服系统上朝「Agent」方向增强，保持旧链路零回归。

## 1. 本次做了什么（按价值排序）

### 1.1 ReAct 工具路由（默认关，可灰度）
- 新增 `agent/tools.py`：工具 schema + 本地 dispatcher，三件工具
  `search_order` / `lookup_policy` / `create_ticket`，均为 async、失败返回 `ok=False` 不抛异常。
- `llm.py` 新增 `LLMClient.ainvoke_with_tools(prompt, tools)`：走 OpenAI 兼容 `tools` 参数，
  端点不支持时抛 `NotImplementedError` 由上游降级。
- `agent/nodes.py` 新增节点 `plan_action`（LLM 选工具）、`call_tool`（执行 + 回填）、
  `generate_from_tool`（基于工具结果生成）。
- `agent/graph.py`：`AGENT_TOOL_ROUTING=true` 时在 `classify_intent` 与 `retrieve_docs` 之间插入
  规划节点；关闭时图结构与旧版完全一致（7 节点）。
- 设计要点：规则快路径命中的问题仍然直接生成，不进规划，省 token；`lookup_policy` 回填检索结果后
  继续走原来的置信度三段路由，行为与旧 RAG 一致。

### 1.2 知识库管理面板后端
- 新增 `app/admin_routes.py`，前缀 `/admin/knowledge`：
  - `GET /docs`（分页 + 过滤）、`GET /docs/{id}`（详情）
  - `GET /stats`（总数/归档/按类型）
  - `POST /ingest`、`POST /archive`（受 `ALLOW_LOCAL_ADMIN_OPS` 闸门）
  - `GET /tickets`、`GET /tickets/{no}`（含状态时间线）
- `knowledge/ingestion.py` 增加可选 `metadata_extra`，让 `keyword`/`title` 真正写进 chunk metadata，
  规则索引才可用（这是原本的断链）。

### 1.3 真实多轮对话
- `storage/session.py` 新增 `append_turn` / `get_history`（Redis List，最近 10 轮，随会话 TTL 过期）。
- `app/routes.py`：请求前读取历史注入 state，回答后追加历史；只记录有实际回答的轮次。

### 1.4 工单可追溯
- `storage/ticket.py`：建单记 `created_at`，流转记 `updated_at`，每次状态变更写 `history` 时间线；
  `get()` 统一解码 bytes（真实 Redis 下不再返回 bytes 键）。

### 1.5 SSE 真流式
- `app/routes.py` 新增 `_sse_chunks`：按句读/24 字切片，帧间 10ms，前端可逐句渲染；
  旧的「20 字符二切」实际等于假流式。

### 1.6 工程卫生
- `qingke/` 首次 `git init` + 初始提交（此前零历史）。
- 修 `test_t1_dotenv` 的 `_defaults_without_env` 环境过滤（P0 flaky 根因）。
- 修 `tests/test_kb_control_panel` 的跨文件污染（fixture 退出恢复 `app.state.llm`）。

### 1.7 `/kb/*` 多租户越权修复（安全）
- 前端控制面板调用的 `/kb/upload|list|delete|search` 此前把 `tenant_id` 硬编码为 `"default"`，
  任何持合法 HMAC 凭证的租户都能读写 default 租户的知识库，属于真实的越权漏洞。
- 已改为全部走 `require_tenant`（凭证租户唯一可信），写操作（upload/delete）再加
  `ALLOW_LOCAL_ADMIN_OPS` 闸门。
- 新增 `tests/test_kb_tenant_isolation.py`：无凭证 401、A/B 互相看不到、越权写 403。
- 与本次新增的 `/admin/knowledge/*` 属于两套并行接口（前者给前端面板，后者给通用管理），
  后续建议收敛为一套，避免维护双份。

## 2. 验证

- 新增测试：`test_agent_tools.py`(14)、`test_admin_knowledge.py`(10)、
  `test_session_history.py`(4)、`test_ticket_history.py`(3)。
- 核心回归：nodes/routing/fallback/storage/security/t1/sse/mcp/multitenant 等全绿。

## 3. 还没做（下一步优先级）

1. **工单时间线接前端**：`/admin/knowledge/tickets/{no}` 已有状态时间线，
   把时间线渲染接进 `TicketDetailSheet`。
2. **search_order 接真实订单系统**：`ToolContext.order_service` 预留了接口，
   实现 `query(order_id)` 并注入 `_build_initial_state` 即可，无需改工具层。
3. **LLM 级流式**：当前是"先完整生成再切片"；要真 token 流，需给 `LLMClient` 加
   `stream=True` 的 SSE 解析，并对 `OutputGuard` 做流式适配（有合规风险，需谨慎）。
4. **工单列表索引**：`/admin/knowledge/tickets?status=closed` 目前扫描全部 key，
   数据量大时应维护 `tenant:{tid}:tickets:{status}` 索引集合。
5. **Agent 多个工具调用**：当前只取 `tool_calls[0]`；可扩成循环（多步 ReAct）。

## 5. 后续补丁（同日追加）

- `/kb/*` 收敛完成：`app/routes.py` 删除旧 upload/list/delete/search，
  前端 `kbClient` 全部改走 `/admin/knowledge/*`（多格式上传 + 混合检索 + 下架）。
- 新增 `POST /admin/knowledge/upload`（多格式解析、内容指纹幂等）与
  `GET /admin/knowledge/files`（原文存储目标列表）。
- `tests/test_kb_tenant_isolation.py` 迁移到 `/admin/knowledge/*`，
  全量回归 227 passed / 4 skipped。

## 4. 开关速查

| 变量 | 默认 | 作用 |
| --- | --- | --- |
| `AGENT_TOOL_ROUTING` | false | 开启 ReAct 工具路由 |
| `ALLOW_LOCAL_ADMIN_OPS` | false | 开启知识库写操作（ingest/archive） |
