# 静态托管接入方案（接口中性 · 可复用）

> 定位：给 `qingke` 后端加一个**与具体前端实现解耦**的静态托管能力——任何符合本文"前端接口契约"的构建产物，改一个路径即可挂上去用。
> 生成时间：2026-11-01 · 工作区：`C:\Users\bin\Documents\ChatGPT\boss专家\qingke`
> 当前默认前端：`qingke/web`（React + Vite，构建产物 `web/dist`），仅作"一个符合契约的实现"示例，**非唯一依赖**。

---

## 一、设计原则

1. **接口中性**：后端静态托管只认"一个含 `index.html` 的静态目录"，不关心前端用什么框架、怎么构建、怎么路由。
2. **路径可配**：静态目录通过环境变量 `WEB_DIST_DIR` 指定，缺省 `web/dist`。换一套前端 → 只改这一个值。
3. **API 优先**：静态兜底只接"未匹配任何 API 路由的 GET"，绝不拦截后端接口。
4. **缺目录降级**：目标目录不存在时，API 照常跑、静态请求 404，app 不崩。
5. **构建不进后端**：`uvicorn` 启动不触发任何前端构建，只读现成产物；构建是部署文档里的**前置步骤**。

---

## 二、后端对外的接口契约（前端只需对接这些）

> 前端实现（任何框架）只需调下面这些端点 + 遵守鉴权头，即可被后端服务托管。契约与 `qingke/web` 一致，也兼容未来其他实现。

### 2.1 鉴权（所有 API 必带）
- 请求头：`Authorization: Bearer <HMAC token>`
- token 结构：`base64url(payload).base64url(HMAC_SHA256(secret, payload_b64))`，payload 为 `{"tenant_id":"<id>"}`
- 缺失/无效 → `401`；body `tenant_id` 与凭证 tenant 不一致 → `403`
- 签发密钥来自后端 `AUTH_SECRET`；`ALLOW_DEV_TOKEN=true` 时可用 `POST /dev/refresh-token`（校验 secret）换 token

### 2.2 端点
| 方法 路径 | 用途 | 关键返回 |
|---|---|---|
| `POST /chat` | 同步对话 | `answer, sources[], confidence, need_human, ticket_no, marked_reference` |
| `POST /chat/sse` | 流式对话（SSE） | 逐帧 `data: {chunk, done}`，收尾帧带 `confidence/need_human/sources/ticket_no`；错误帧 `data: {error, done:true}` |
| `GET /tickets` | open 工单列表 | `{tickets: [...]}` |
| `POST /tickets/{ticket_no}` | 工单状态流转 | `{ok, ticket_no, status}` |
| `GET /mcp/health` | 健康探活（无鉴权） | `{status: ok/degraded, components{...}}` |
| `POST /mcp/chat` `POST /mcp/tickets` | MCP 别名层（与 `/chat` `/tickets` 同结构） | 同左 |
| `POST /dev/refresh-token` | 401 自愈换 token（仅 `ALLOW_DEV_TOKEN=true`） | `{token, tenant_id}`；secret 不符 → `403` |

### 2.3 SSE 帧契约（前端解析必须遵守）
- 传输：`fetch + ReadableStream`（`EventSource` 无法带 `Authorization` 头，**禁用**）
- 帧分隔：`data: <json>\n\n`；一个网络 chunk 可能含多帧（粘包）或半帧（需 buffer 拼接）
- 中间帧：`{"chunk":"...","done":false}`
- 收尾帧：`{"chunk":"","done":true,"confidence":0.x,"need_human":bool,"sources":[...],"ticket_no":"..."}`
- 错误帧：`{"error":"rate_limited|unauthorized|...","done":true,"retry_after_ms":1500}`
- 流读完但无收尾帧 = 断流，前端自行兜底

### 2.4 错误码语义
| 状态 | 语义 | 前端处理 |
|---|---|---|
| `401` | 鉴权失效 | 触发重鉴权（`/dev/refresh-token` 或宿主发 token）后重发一次 |
| `429` | 限流 | 读 `Retry-After` 退避重试 |
| `5xx` | 服务不可用 | 友好兜底 + 不白屏 |

---

## 三、后端静态托管实现（要动的文件）

| 文件 | 动作 |
|---|---|
| `app/main.py` | 启动时读 `WEB_DIST_DIR`（缺省 `web/dist`）；目录存在则 `StaticFiles` 挂 `/`，配 `html=True`；**API 路由已先注册 → 静态自动兜底未匹配 GET**；目录不存在则跳过（降级 404） |
| `app/routes.py` | 无需改（API 路由优先级天然高于挂载的 `StaticFiles("/")`） |
| `qingke/frontend/` | **删除**（旧单文件演示壳，删前 `rg` 扫引用确认无硬依赖） |
| `README.md` | 运行章节改新链路，写死前置：`cd web && npm run build` → `uvicorn app.main:app` |

### 实现要点（伪代码，落到 `app/main.py`）
```python
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import os

dist_dir = os.getenv("WEB_DIST_DIR", os.path.join(os.path.dirname(__file__), "..", "web", "dist"))
if os.path.isdir(dist_dir):
    # 先 ensure API 路由（router / mcp_router）已 include，再挂静态 → API 优先
    app.mount("/", StaticFiles(directory=dist_dir, html=True), name="web")   # 兜底
```
- **SPA 说明**：`web` 用 hash 路由（`#chat`/`#tickets`），hash 不触发服务端路由 → `StaticFiles(html=True)` 直接命中 `index.html` 即可，**无需 path rewrite**。（未来若前端改 BrowserRouter/path 路由，才需加 `/{full_path:path}` 兜底返回 `index.html`，见"扩展"节）

---

## 四、验收标准（可测 · 与具体前端实现解耦）

> 以下验收只依赖"接口契约 + 一个含 `index.html` 的静态目录"，不绑定 `web` 的实现细节。

1. **托管生效**：`WEB_DIST_DIR` 指向某前端产物目录 → `uvicorn --port 8000` → 开 `:8000` 加载该前端首页（`index.html`）
2. **SSE 不被吃**：页面发对话 → `/chat/sse` 真实逐字流式（静态兜底未拦截）
3. **API 优先**：直连 `:8000/chat`、`:8000/tickets`、`:8000/mcp/health`（带 token）→ 返回 API JSON，**非**静态文件
4. **降级**：`WEB_DIST_DIR` 指向不存在目录 → API 全照常、`GET /` 404，app 不崩
5. **回归**：`pytest tests` 保持 155 基线不新增失败
6. **可换前端**：把 `WEB_DIST_DIR` 指向**另一套**符合 §二契约的静态产物 → 不改后端代码即可托管成功（证明接口中性）
7. **旧壳清除**：`qingke/frontend/` 删净；README 运行章节更新为"先 build 再 uvicorn"

---

## 五、执行顺序

1. `rg` 全项目扫 `frontend/` 引用 → 确认删除安全
2. `app/main.py` 加静态托管（`WEB_DIST_DIR` 可配 + API 优先 + 缺失降级）
3. 核对 API 路由不被吃（`:8000/chat` 等仍返 JSON）
4. `cd web && npm run build`，`uvicorn` 起 → 实测验收 1–5
5. `pytest tests` → 验收 6
6. 删 `qingke/frontend/` + 更新 README（前置构建写死）→ 验收 7
7. 验收 8（可换前端）：用一个最小静态目录（仅 `index.html` + 一段按 §二契约调 API 的原型 JS）验证"换前端不改后端"

---

## 六、已定决定

1. **旧 `frontend/` 直接删**——不留 `DEPRECATED.md`，扫清引用后删整个目录
2. **构建写进 README 作前置步骤**——`uvicorn` 启动不碰 npm，只读现成产物

---

## 七、扩展位（未来按需，不阻塞本次）

- **换前端框架**：契约（§二）不变，改 `WEB_DIST_DIR` 即可；`web/` 只是当前实现
- **改 path 路由**：若某套前端用 BrowserRouter，加一条 `@app.get("/{full_path:path}")` 兜底返回 `index.html`（仍排在 API 路由之后）
- **多前端/多租户皮肤**：`WEB_DIST_DIR` 可按 tenant 分目录，路由层按可信 tenant 选目录（需另开任务）
- **生产部署**：见 `deploy/nginx.conf`（同源反代 + SSE `proxy_buffering off`）

---

## 关联文档

- 部署模板：`deploy/nginx.conf`（生产反代 + SSE 缓冲坑）
- 前后端对接（鉴权 / 401 自愈 / live 切换）：`web/docs/BACKEND_LINK.md`
- 前端质量报告：`web/docs/QUALITY_REPORT.md`
