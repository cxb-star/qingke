# 变更记录

## v0.2.0 — 2026-12-11

在既有 RAG 客服系统上向「Agent」方向升级，同时补齐知识库控制面板与工单治理，
旧链路保持零回归（全量 `227 passed / 4 skipped`）。

### 新增能力

| 能力 | 说明 |
| --- | --- |
| ReAct 工具路由 | `agent/tools.py` 三件工具（查订单 / 查政策 / 建工单）。`AGENT_TOOL_ROUTING=true` 时在意图分类与检索之间插入规划节点；默认关闭，图结构与旧版一致 |
| 知识库管理 API | `/admin/knowledge/*`：文档分页/详情/统计、多格式上传入库、原文存储列表、混合检索、下架归档 |
| 多轮对话 | 会话历史写入 Redis List（最近 10 轮），随会话 TTL 过期；请求前注入、回答后追加 |
| 工单可追溯 | 建单/流转记录时间戳与状态时间线，旧工单无历史时按时间戳合成最小时间线 |
| SSE 真流式 | 按句读切片逐帧推送（帧间 10ms），替代原先固定 20 字符二切 |

### 本轮修复

- **工单列表泄漏 Redis 键名**：`list_open` 曾把 `tenant:{tid}:ticket:T-X:history` 等完整键当工单号返回，
  前端无法渲染。现区分 hash 主键与 `:history` 子键，对外只返回短工单号；新增 `list_ids` 统一供管理端使用。
- **前后端工单状态机不一致**：前端原用 5 态（`open/assigned/in_progress/resolved/closed`），
  后端权威为 4 态（`open → dispatched → resolved → closed`），步进条必然错位。已统一为后端词表。
- **工单流转在 live 模式走 mock**：`useTicketTransition` 现按后端模式分流，真实调用 `/tickets/{no}`。
- **工单详情入场动画卡死**：Sheet 手势用了 `style={{y}}`，子块再动 `y` 且带 `delay` 会永久停在
  `opacity: 0`，导致步进条与主按钮不可见。改为不带延迟的透明度淡入。
- **步进点颜色不刷新**：`backgroundColor` 动画与 `background` 内联样式冲突，现将颜色交给动画统一驱动。
- **知识库多租户越权**：`/kb/*` 曾硬编码 `tenant_id="default"`。已收敛到 `/admin/knowledge/*`，
  租户一律取自 HMAC 凭证，写操作受 `ALLOW_LOCAL_ADMIN_OPS` 闸门约束。
- **开发代理缺失**：Vite 只转发 `/chat`、`/tickets`、`/mcp`，补上 `/admin`、`/dev`，并支持 `BACKEND_PORT` 覆盖。

### 隐私与仓库整理

- 从全部提交历史中剔除 `eval/badcase.jsonl`（真实工单号与用户问题原文）、`web/qa/screenshots/`（55 张 QA 截图）、
  运行日志与一次性脚本；`.gitignore` 同步加固，上述内容不再入库。
- 历史因重写而哈希变化，对照见下表（左：清理前，右：清理后）。

| 清理前 | 清理后 | 提交 |
| --- | --- | --- |
| `8c79746` | `9c226e5` | 基线快照：既有 RAG 客服系统 |
| `3be3467` | `08ed59a` | 移除误入索引的根 `node_modules` |
| `c9baa71` | `69d761b` | ReAct 工具路由 + 知识库管理 API + 多轮历史 |
| `ba3ca88` | `77f67f2` | 忽略根 `node_modules` |
| `c0eb9d8` | `39b8bd1` | `/kb/*` 收敛到 `/admin/knowledge/*` + 前端接线 |
| `bbea62c` | `0e045d6` | 升级文档补充 |
| `18ee85f` | `1294793` | 知识库面板文档、工单状态机对齐、隐私清理 |
| `1ad2234` | `0b6f90a` | 移除未使用的 `staggerDelay` 导入 |
| `82f3831` | `a7a9d99` | QA 覆盖真实工单流转 |
| `6f5eb65` | `5d8718c` | 步进点颜色改为动画驱动 |
| `1556f2a` | `99aff39` | 工单列表不泄漏 `:history` 子键 |
| `01cba53` | `1138aff` | QA 选择任意未关闭工单 |
| `c3096ea` | `f425c06` | 旧工单合成最小时间线 |
| `caa5def` | `c056c07` | 停止跟踪运行态数据与 QA 截图 |

### 验证

- 后端：`python -B -m pytest tests -q` → 227 passed / 4 skipped
- 前端：`npx tsc --noEmit` 无错误；Playwright 实机验证工单时间线与真实流转（控制台 0 错误）

### 开关

| 变量 | 默认 | 作用 |
| --- | --- | --- |
| `AGENT_TOOL_ROUTING` | `false` | 开启 ReAct 工具路由 |
| `ALLOW_LOCAL_ADMIN_OPS` | `false` | 开启知识库写操作（上传/入库/归档） |
| `ALLOW_DEV_TOKEN` | `false` | 开发环境换取 HMAC token（生产必须关闭） |
