# 倾客 · 企业级客服 Agent

倾客（qingke）是一个可多租户部署的企业级客服 Agent：用 LangGraph 编排「意图分类 → 检索 → 生成/追问 → 工单」的完整链路，配合 RAG 双路检索、多租户 HMAC 鉴权、限流/熔断/超时护栏、多级人工兜底、Langfuse + Prometheus 可观测，以及一套 S3 审计冷备 / 文档审核闸门 / 重索引的运维脚本。前端是 React + Vite + Tailwind，由后端以静态文件方式托管。

当前版本 **v0.3.0**：前端已整体重做为「石墨控制台」（深色优先，浅色真对应），三个视图共用一套设计语言。视觉决策见 [`DESIGN.md`](DESIGN.md)，产品事实见 [`PRODUCT.md`](PRODUCT.md)，版本与哈希记录见 [`CHANGELOG.md`](CHANGELOG.md)。

> 这份 README 是基于当前代码实际行为写的。各能力「降级而非报错」的设计（没配 LLM / 向量库 / 鉴权时系统仍然能跑起来，只是对应能力关闭）是本项目一个很重要的特性，下文会反复出现。

---

## 目录

- [快速开始](#快速开始)
- [架构总览](#架构总览)
- [目录结构](#目录结构)
- [技术栈](#技术栈)
- [安装与运行](#安装与运行)
- [常见问题](#常见问题)
- [配置（.env）](#配置env)
- [核心链路](#核心链路)
- [API 接口](#api-接口)
- [鉴权契约](#鉴权契约)
- [前端](#前端)
- [运维脚本](#运维脚本)
- [压测](#压测)
- [测试](#测试)
- [生产部署注意项](#生产部署注意项)
- [版本记录](#版本记录)

---

## 快速开始

环境要求：Python 3.10+；Node.js 18+（只有改前端时才需要）。

**第 1 步：安装后端依赖**（项目根目录。已装好依赖可直接跳到第 3 步）

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

macOS / Linux 把前两行换成 `python -m venv .venv && source .venv/bin/activate`。

**第 2 步：准备 `.env`**（根目录，最小可跑三行；外部服务留空即自动降级）

```env
AUTH_SECRET=dev-secret
ALLOW_DEV_TOKEN=true
ALLOW_LOCAL_ADMIN_OPS=true
```

需要对话模型时追加三行（任意 OpenAI 兼容端点）：`LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`。
要完整模板就 `Copy-Item .env.example .env`，但记得把 `REPLACE_WITH_PROVIDER_KEY` 这类占位符**整行删掉或留空**——占位符非空会被当成「已配置」，请求打到假端点后才失败。

改完 `.env` 必须重启后端才生效：配置只在 startup 时读取一次。

**第 3 步：启动**

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

启动日志会打印本次生效的能力组合，可用来确认降级是否符合预期：

```
[startup] redis=fakeredis llm=deepseek-chat embed=none vector=FakeVectorStore langfuse=off rule_index=0 keywords
```

**第 4 步：验证**（浏览器直接打开或 curl 均可）

| 检查 | 期望结果 | 不符时看哪里 |
| --- | --- | --- |
| `GET http://127.0.0.1:8000/health` | `{"status":"ok"}` | 端口占用、启动日志 |
| `GET http://127.0.0.1:8000/mcp/health` | `components` 里 redis / vector_store / ticket_store / auth 为 `true` | 对应组件的 `.env` |
| `GET http://127.0.0.1:8000/capabilities` | `ready: true`；`false` 时看 `blockers` | 缺 `LLM_BASE_URL` / `LLM_API_KEY` |
| 打开 `http://127.0.0.1:8000/` | 石墨控制台页面 | 没有 `web/dist` → 先 `npm run build` |

页面默认是 Mock 模式（纯本地数据，不发请求）。要连真实后端：设置里把「后端模式」切到 Live，粘贴 `AUTH_SECRET` 的**值**（整行 `AUTH_SECRET=xxx` 直接粘贴也行，前端会自动剥掉前缀）点「签发」，前端会用 WebCrypto 生成合法 HMAC 凭证。
签发失败时 toast 会直接说明原因：密钥不符（403）、开关未开（404）、连不上后端。

> 想不动浏览器先试一次对话，用开发凭证直连即可：
>
> ```powershell
> $tok = (Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/dev/refresh-token `
>   -ContentType "application/json" -Body '{"secret":"dev-secret","tenant_id":"dev"}').token
> Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/chat `
>   -Headers @{ Authorization = "Bearer $tok" } -ContentType "application/json" `
>   -Body '{"user_id":"u1","session_id":"s1","question":"你好"}'
> ```

**改前端时**开第二个终端，Vite 代理默认指向 `127.0.0.1:8000`（与上面的启动命令一致）；后端在别的端口时传 `BACKEND_PORT` 覆盖：

```powershell
cd web
npm install
npm run dev    # 打开 http://127.0.0.1:5173/，改代码即时热更新
```

---

## 架构总览

```
                    ┌─────────────────────────────────────────────┐
                    │              FastAPI app (app/main.py)        │
   HTTP/SSE  ──────▶│  /chat /chat/sse /tickets /mcp/* /health /dev │
                    │                                             │
                    │  每个请求：                                   │
                    │   require_tenant (HMAC, 401/403/503)         │
                    │     → 限流 (RedisRateLimiter)               │
                    │     → InputGuard (转义/校验/PII/注入/敏感词)   │
                    │     → 答案缓存 或 LangGraph                  │
                    │     → OutputGuard (来源/合规/敏感词)          │
                    │     → Trace(Langfuse) + Prometheus 指标      │
                    │     → 落 session + audit (Redis)            │
                    └───────────────┬─────────────────────────────┘
                                    │
        ┌───────────────────────────┼───────────────────────────────┐
        ▼                           ▼                               ▼
 LangGraph (agent/graph.py)      检索 (knowledge/)               存储/兜底 (storage/ fallback/)
  classify_intent                 Retriever.recall                  TicketStore (Redis Hash+List)
   ├ ticket → ticket              ├ 规则层(关键词 index)             AuditLog / Session / Profile
   ├ generate(带文档快路径)        │  (metadata.keyword → doc_ids)    MultiLevelFallback
   └ retrieve_docs → route_after_ ├ 向量层(embed → Qdrant search)    clarify ≤2轮 → 建单 → webhook
       retrieve (≥0.7 / ≥0.4 /)   └ merge_and_rerank                 → badcase 沉淀 (eval/badcase.jsonl)
          generate | gen_ref | clarify
          │
          ▼
        generate_answer (LLM, OpenAI 兼容 /chat/completions)
```

几个关键设计取舍（都在代码里能看到）：

- **租户是唯一可信来源**。`require_tenant()` 校验 HMAC 凭证后返回 `trusted` 租户，限流键、session/audit/ticket 的 Redis key（`tenant:{tenant_id}:...`）、向量库的 payload 过滤，全部只用这个返回值，绝不信 body 里的 `tenant_id`（不一致直接 403）。
- **RAG 双路并行**。规则层（关键词 → 文档，快且确定）和向量层（embedding → Qdrant 余弦相似）召回后 `merge_and_rerank`。embedding 或向量库缺失时向量路自动退化为空，规则路照跑。
- **降级优于崩溃**。没配 `AUTH_SECRET` → 鉴权路由返回 503；没配 LLM key → 生成节点返回「LLM 未配置」并 `need_human`；没配 Qdrant → 用内存 `FakeVectorStore`；没配 Redis → 用 `fakeredis`；没配 Langfuse → trace 不上报。主链路始终可用。
- **多级兜底**。低置信度先追问（≤2 轮），仍不行则建工单、推 webhook、把 badcase 写进 `eval/badcase.jsonl` 沉淀，闭环喂回知识库。
- **内容版本化 + 缓存失效**。入库/归档文档时按内容哈希算 `content_version`，文档一变就作废相关热答案缓存，避免答旧内容。

---

## 目录结构

```
qingke/
├─ app/                    # FastAPI 入口与路由
│  ├─ main.py              # 生命周期 / 依赖注入 / 静态托管（最后挂载）
│  ├─ routes.py            # /chat /chat/sse /tickets /dev/refresh-token
│  ├─ admin_routes.py      # /admin/knowledge/*（文档、上传、检索、工单时间线）
│  ├─ auth.py              # HMAC 多租户鉴权（可注入 verifier）
│  └─ mcp_server.py        # /mcp/chat /mcp/tickets /mcp/health
├─ agent/                  # LangGraph 编排
│  ├─ graph.py             # 状态图 + 条件路由
│  ├─ nodes.py             # classify/retrieve/generate/clarify/ticket
│  ├─ state.py             # AgentState（带 trace "add" reducer）
│  └─ prompts.py           # INTENT_CLASSIFY / GENERATE_ANSWER
├─ knowledge/              # 检索与入库
│  ├─ retriever.py         # 双路召回 + 融合
│  ├─ vector_store.py      # VectorStore ABC / Fake / Qdrant 实现
│  ├─ ingestion.py         # 切块(500/50) → embed → 写库
│  ├─ fusion.py            # merge_and_rerank
│  └─ lifecycle.py         # expiry_date
├─ storage/                # Redis 存储层
│  ├─ session.py  profile.py  ticket.py  audit.py
├─ guardrails/             # 护栏
│  ├─ rate_limiter.py     # Redis 令牌桶（可水平扩展、中间态自愈）
│  ├─ circuit_breaker.py
│  └─ timeout.py          # complete_with_retry / LLMUnavailable
├─ security/               # 输入/输出护栏
│  ├─ input_guard.py      # 转义→校验→PII脱敏→注入检测→敏感词
│  └─ output_guard.py     # 来源引用→合规→敏感词
├─ fallback/
│  └─ multi.py            # 多级兜底（追问/建单/webhook/badcase）
├─ observability/
│  ├─ tracer.py           # Langfuse 4.x OpenTelemetry span
│  └─ metrics.py          # Prometheus 指标
├─ answer_cache/
│  └─ store.py            # 热答案缓存（含 source/content_version 失效）
├─ content_versions.py    # 内容哈希 → 版本号
├─ llm.py                 # LLMClient + EmbeddingClient（OpenAI 兼容）
├─ config.py              # Settings dataclass（从 .env 读）
├─ scripts/               # 运维（均受 ALLOW_LOCAL_ADMIN_OPS 闸门）
│  ├─ backup_to_s3.py     # Redis audit → S3/OSS 冷备
│  ├─ review_gate.py      # 文档人工审核 → 自动入库
│  ├─ reindex.py          # 给缺向量的老文档补 embedding
│  └─ secret_scan.py      # 凭据模式扫描
├─ loadtest/              # 零第三方依赖的压测工具
│  ├─ host.py             # 桩 LLM + fake 向量 + HMAC，起 127.0.0.1:8765
│  ├─ drive.py            # 并发打 /chat /chat/sse
│  └─ runner.py           # RunStats / build_report
├─ web/                   # React 18 + Vite + TS + Tailwind + framer-motion + zustand
│  ├─ src/components/     # 壳层（GlobalShell）、图标集、UI 原子件
│  ├─ src/features/       # chat / tickets / knowledge / settings / layout
│  ├─ src/index.css       # 石墨控制台主题令牌（暗色默认 + 亮色）
│  └─ (构建产物 dist/ 由后端静态托管)
├─ tests/                 # pytest（单租户/多租户鉴权/E2E/Qdrant/护栏/兜底/压测等）
├─ PRODUCT.md             # 产品事实（用户、定位、约束）
├─ DESIGN.md              # 视觉世界与主题令牌定义
├─ CHANGELOG.md           # 版本记录 + 提交哈希台账
├─ docs/sample_policy.txt # 入库样例文档
├─ docs/loadtest_baseline.md
├─ .env.example            # 环境变量模板（带详细注释）
└─ requirements.txt
```

---

## 技术栈

后端：FastAPI + uvicorn（async）、LangGraph、Qdrant（`qdrant-client`，余弦）、Redis（`redis>=5`，客户端默认走 RESP2 兼容老 Redis）、httpx（调 OpenAI 兼容 LLM/Embedding）、Prometheus（`prometheus-client`）、Langfuse 4.x（OpenTelemetry 观测模型）、boto3（S3/OSS 冷备）、fakeredis（本地/测试降级）、python-dotenv、pydantic。

前端：React 18、Vite、TypeScript、Tailwind、framer-motion、zustand，产物用后端 `StaticFiles` 托管。
字体使用 Bahnschrift（DIN 风格，本机自带）+ Noto Sans SC 回退，数字与标识符走等宽；图标是自绘的 1.5px 线性图标集，不用 emoji。

---

## 安装与运行

> 只想尽快把页面跑起来，看上面的 [快速开始](#快速开始)；这一节展开每一步的细节和可选外部服务。

### 1. 安装依赖

```bash
cd qingke
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. 准备配置

```bash
cp .env.example .env    # Windows: Copy-Item .env.example .env
# 然后按需求填 .env（最小可用见下方「最小可跑」）
```

> `.env` 含密钥，**不要提交进版本库**。`.env.example` 只放占位符。

**最小可跑（本地、无外部服务）**——留空即可自动降级（fakeredis + FakeVectorStore + 不接 LLM/向量）：

```env
AUTH_SECRET=dev-secret            # 不设则鉴权路由 503，建议设个本地值
ALLOW_DEV_TOKEN=true             # 允许 /dev/refresh-token 发凭证，方便联调
# LLM_API_KEY / LLM_BASE_URL 留空   → 生成节点降级为 need_human
# EMBEDDING_API_KEY / EMBEDDING_BASE_URL 留空 → 向量路关闭，规则路照跑
# QDRANT_URL 留空                  → 用内存 FakeVectorStore
# REDIS_URL 留空                   → 用 fakeredis
```

> 注意当前仓库里的 `.env` 是本地开发态：`AUTH_SECRET=test-secret-for-local-dev`、`ALLOW_DEV_TOKEN=true`、`REDIS_URL=redis://127.0.0.1:6379`。其中 `REDIS_URL` 一旦填了真实地址，`_get_redis()` 就会走**真实 Redis**（不再自动降级成 fakeredis），所以要确保本机 `127.0.0.1:6379` 有 Redis，或把 `REDIS_URL` 留空改用 fakeredis。

### 3. 启动服务

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

启动日志会打印当前能力组合，例如：

```
[startup] redis=real llm=deepseek-chat embed=BAAI/bge-m3 vector=QdrantVectorStore langfuse=off rule_index=N keywords stores=[session,profile,ticket,audit]
```

健康检查：`GET /health` → `{"status": "ok"}`；组件状态：`GET /mcp/health`。

> 向量库距离度量只允许 `cosine`（检索分数契约写死余弦相似度）。`QDRANT_DISTANCE` 配成 `dot`/`euclid` 会在 **startup 直接 `RuntimeError`**，不留归一化口子。

### 4. 可选：外部服务

```bash
# Redis
docker run -p 6379:6379 redis:7
# Qdrant
docker run -p 6333:6333 qdrant/qdrant
```

### 5. 可选：入库一篇文档（真实链路，需 embedding 已配）

```bash
# 审核闸门：approve 时自动切块→embed→写 Qdrant（需 ALLOW_LOCAL_ADMIN_OPS=true）
python -m scripts.review_gate --tenant default --doc docs/sample_policy.txt --action approve
```

---

## 常见问题

**`/health` 正常，但 `/chat`、`/tickets` 卡十几秒后报 500 / `Timeout connecting to server`。**
`.env` 里填了 `REDIS_URL` 但本机没起 Redis。`_get_redis()` 只在 `REDIS_URL` 为空时才降级到 fakeredis，
填了地址就会真的去连。二选一：注释掉 `REDIS_URL` 重启（数据只存内存），或 `docker run -p 6379:6379 redis:7`。
`/health` 只回静态 `ok`，不探下游依赖，所以不能用来判断 Redis 是否可用——看 `/mcp/health`。

**对话返回「已为您建工单」或空答案，而不是模型回答。**
先看 `GET /capabilities`：`ready=false` 表示缺 LLM 配置（`LLM_BASE_URL` / `LLM_API_KEY`），对话页顶部也会给出同样的提示。
改完 `.env` 必须重启后端才生效（配置在 startup 时读取一次）。

**页面 404 或改了前端却没变化。**
后端只托管 `web/dist`。没有该目录时 API 正常但 `/` 返回 404；改过 `web/src` 后必须 `npm run build` 重新生成产物，
开发时更推荐 `npm run dev` 用 Vite 热更新。

**`npm run dev` 打开后接口 404 / 502，设置页显示「后端健康：离线」。**
Vite 代理默认打 `127.0.0.1:8000`。后端跑在别的端口就用 `$env:BACKEND_PORT="8011"; npm run dev` 覆盖，两边端口必须一致。

**知识库上传/下架返回 403。**
写操作受 `ALLOW_LOCAL_ADMIN_OPS` 闸门保护，需要在 `.env` 或启动命令里设为 `true` 并重启。

**启动直接 `RuntimeError: QDRANT_DISTANCE 只允许 cosine`。**
检索分数契约写死余弦相似度，把 `QDRANT_DISTANCE` 改回 `cosine` 即可（换 embedding 模型时还要同步 `QDRANT_VECTOR_SIZE` 并重建 collection）。

---

## 配置（.env）

完整模板与逐行注释见 [`.env.example`](.env.example)。按重要性分组：

**LLM（OpenAI 兼容）**：`LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`（缺省 `deepseek-chat`）。任一缺失时 LLM 调用降级。

**Embedding（OpenAI 兼容 `/v1/embeddings`）**：`EMBEDDING_API_KEY`、`EMBEDDING_BASE_URL`、`EMBEDDING_MODEL`（缺省 `BAAI/bge-m3`，输出维度须与 `QDRANT_VECTOR_SIZE` 一致，默认 1024；换模型要重建 collection）。缺 `key`/`base_url` → `build_embedding()` 返回 `None`，向量路关闭。

**向量库 Qdrant**：`VECTOR_BACKEND`（留空=自动，有 `QDRANT_URL` 走 Qdrant 否则 fake；可显式 `qdrant`/`fake`）、`QDRANT_URL`（只写到端口）、`QDRANT_API_KEY`（云端必填）、`QDRANT_COLLECTION`（单 collection + `tenant_id` payload 过滤，**不要按租户建 collection**）、`QDRANT_VECTOR_SIZE`、`QDRANT_DISTANCE`（仅 `cosine`）、`QDRANT_TIMEOUT_S`。

**鉴权**：`AUTH_SECRET`（HMAC-SHA256 签名密钥，留空=禁用鉴权，路由 503；生产必须强随机值）。多租户：`TENANTS`（逗号分隔，缺省只加载 `default`）。

**护栏/兜底**：限流桶 `capacity`/`refill`（代码里默认 10/2.0，见 `config.py`）；`FALLBACK_WEBHOOK_URL`（留空=不推送）；`FALLBACK_BADCASE_PATH`（默认 `eval/badcase.jsonl`）。

**可观测**：`LANGFUSE_PUBLIC_KEY`/`SECRET_KEY`/`BASE_URL`（不填则不上报 trace，不影响主链路）；`PROMETHEUS_ENABLED`（缺省 true）+ `PROMETHEUS_PORT`（缺省 9090，独立线程暴露 `/metrics`）。

**缓存/敏感词**：`ANSWER_CACHE_ENABLED`（缺省 true）、`SENSITIVE_WORDS`（逗号分隔，喂给 input/output guard）。

**运维开关（生产必须关）**：
- `ALLOW_DEV_TOKEN`：缺省 `false`。开 = 允许 `POST /dev/refresh-token` 用「校验 secret 与 auth_secret 一致」方式签发新 HMAC 凭证；关 = 该端点 404。
- `ALLOW_LOCAL_ADMIN_OPS`：缺省 `false`。所有 `scripts/*`（备份/审核入库/重索引/secret 扫描）都先校验它，未开启直接拒绝执行。

---

## 核心链路

**一次 `/chat` 请求的完整路径**（`app/routes.py:chat`）：

1. `require_tenant` — 校验 `Authorization: Bearer <HMAC凭证>`，取出可信租户；无凭证 401、body 租户不匹配 403、鉴权未配置 503。
2. `RedisRateLimiter.allow(trusted_tenant, user_id)` — 按租户+用户的令牌桶，超出返回限流（`need_human`）。
3. `InputGuard.check(question)` — 转义 → 长度校验 → PII 脱敏（手机/身份证/邮箱）→ 注入特征检测 → 敏感词；任一不过直接拒绝。
4. 答案缓存命中则直接返回；否则跑 LangGraph：
   - `classify_intent`：先规则层——命中「转人工/投诉/…/升级」等强信号直接建单；命中关键词直接带回文档走快路径；否则 LLM 语义分类（`INTENT_CLASSIFY`，容错解析 markdown 包裹的 JSON）。
   - `retrieve_docs` → `route_after_retrieve`：置信度 `≥0.7` 直接生成；`0.4~0.7` 生成但 `marked_reference`（标「仅供参考」）；`<0.4` 进 `clarify_loop`。
   - `generate_answer`：`complete_with_retry`（带重试/超时/熔断）调 LLM；LLM 不可用 → `need_human`。
   - `clarify_loop` / `ticket`：经 `MultiLevelFallback` 统一建单 + webhook + badcase（已建单则幂等跳过，不重复建）。
5. `OutputGuard` — 有来源文档却答案里没 `[来源N]` → 清空答案并 `need_human`（不让 LLM 编造流出）；合规词替换；敏感词二次过滤。
6. `Trace`（classify/retrieve/generate 至少 3 个 span）上报 Langfuse；Prometheus 记延迟/计数/缓存命中/转人工。
7. 落 `session_store` + `audit_log`（失败不阻塞用户，只记 trace）。

返回 `ChatResponse{answer, sources, confidence, ticket_no, need_human, marked_reference}`。

**SSE（`/chat/sse`）** 同一套前处理，结果按 20 字符分片流式吐 `data:` 帧，最后一帧带 `done=true` 及 `confidence/need_human/sources/ticket_no`。

---

## API 接口

> 除 `/health`、`/mcp/health` 外，均需 `Authorization: Bearer <HMAC凭证>`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/chat` | 同步对话。请求 `{user_id, session_id, question, tenant_id?}`；`tenant_id` 可省略（用凭证租户），填了与凭证不符 → 403 |
| POST | `/chat/sse` | 流式对话，SSE 帧（末帧 `done=true`） |
| GET | `/tickets` | 当前可信租户下的 open 工单列表 |
| POST | `/tickets/{ticket_no}` | 工单状态流转（`open→dispatched→resolved→closed`）。body 里再传 `ticket_no` 与路径不一致 → 403 |
| POST | `/dev/refresh-token` | 仅 `ALLOW_DEV_TOKEN=true` 时存在；校验 `secret==auth_secret` 后签发新 HMAC 凭证，缺省 tenant=`dev` |
| POST | `/mcp/chat` | 复用 `/chat` handler，鉴权契约完全一致 |
| POST | `/mcp/tickets` | body `{"ticket_no"}` 查单条，省略则返回 open 列表 |
| GET | `/mcp/health` | 组件注入状态（无鉴权） |
| GET | `/health` | `{"status":"ok"}` |
| GET | `/metrics` | Prometheus 文本（`PROMETHEUS_ENABLED` 时） |

HMAC 凭证格式：`base64url(payload).base64url(sig)`，`payload={"tenant_id": ...}`，`sig=HMAC-SHA256(AUTH_SECRET, payload_b64)`。本地可用 `/dev/refresh-token` 或 `app.auth.create_auth_token(secret, tenant_id)` 生成。

### 知识库管理面板 API（`/admin/knowledge/*`）

面向运营后台的知识库与工单管理接口，全部按 HMAC 凭证隔离租户：

| 方法 | 路径 | 说明 | 闸门 |
| --- | --- | --- | --- |
| GET | `/admin/knowledge/docs?q=&limit=&offset=` | 文档分页列表，按正文/关键词/ID 过滤 | 鉴权 |
| GET | `/admin/knowledge/docs/{doc_id}` | 单篇文档详情（`max_chars` 截断） | 鉴权 |
| GET | `/admin/knowledge/stats` | 概览：总数/已归档/按 doc_type 计数 | 鉴权 |
| POST | `/admin/knowledge/ingest` | 入库文档（切块→embedding→upsert，`keyword` 进规则索引） | 鉴权 + `ALLOW_LOCAL_ADMIN_OPS` |
| POST | `/admin/knowledge/archive` | 下架文档并失效相关答案缓存 | 鉴权 + `ALLOW_LOCAL_ADMIN_OPS` |
| GET | `/admin/knowledge/tickets?status=` | 工单列表（含状态流转时间线） | 鉴权 |
| GET | `/admin/knowledge/tickets/{ticket_no}` | 工单详情 + 全量时间线 | 鉴权 |

> 写操作受 `ALLOW_LOCAL_ADMIN_OPS` 保护（与 `scripts/*` 同一闸门），未开启返回 403；读操作只需租户鉴权。

### Agent 工具路由（ReAct，`AGENT_TOOL_ROUTING=true` 开启）

默认关闭时，链路仍是「规则/向量双路检索 → 置信度三段路由 → 生成」的经典 RAG。
开启后，规则快路径未命中时先插入 `plan_action` 节点，由 LLM 通过 OpenAI 兼容 `tools` 参数在
`search_order` / `lookup_policy` / `create_ticket` / `direct_answer` 之间选择，再执行对应工具：

- `lookup_policy` → 回填检索结果，继续走既有置信度三段路由（行为一致）；
- `search_order` → 未接入订单系统时明确告知「无法自动查询」，不编造；
- `create_ticket` → 复用多级兜底建单（webhook + badcase 不变）；
- `direct_answer` → 仅用于寒暄等无需查库场景。

端点不支持 `tools` 参数时自动降级为「先查知识库」，不影响可用性。多轮上下文来自 Redis 会话历史
（最近 10 轮，`SessionStore.get_history`），已接入生成节点的 prompt。

---

## 鉴权契约

`app/auth.py` 的 `require_tenant(request, body_tenant)` 是**所有租户隔离的唯一权威来源**：

- 缺凭证 / 凭证非法 → **401**
- body 的 `tenant_id` 与凭证租户不一致 → **403**（A 租户读不到 B 租户）
- body 省略或一致 → 返回凭证里的租户（信任值）
- 服务未配置 `AUTH_SECRET` → **503**

verifier 是可注入的（任何实现 `async verify(token) -> {"tenant_id"}` 的对象都挂得上，测试 / JWT 网关场景可替换，路由层零改动）。默认实现 `HmacAuthVerifier` 零第三方依赖。

---

## 前端

`web/` 是 React 18 + Vite + TS + Tailwind 应用。视觉世界是**石墨控制台**：石墨底、1px 发丝线分栏、
单一强调色，语义色只表达状态。完整定义见 [`DESIGN.md`](DESIGN.md)。

> 以下截图取自本地 `dev` 租户，工单与问答均为测试数据。

![对话页：回答下方的证据条（来源、置信度、转人工交接）](docs/images/console-chat-answer.png)

### 设计系统的几条硬约束

改前端时请守住这几条，否则会破坏一致性：

- **颜色只走令牌**。`web/src/index.css` 里的 `--ground / --panel / --raised / --seam / --ink / --ink-2 / --ink-3 / --accent / --live / --hold / --stop`，两套主题（`:root` 暗色、`[data-theme="light"]` 亮色）必须同时成立。不要写死的十六进制。
- **强调色 `--accent` 只用于主操作、当前导航项、焦点环**，同一屏不超过三处。语义色（live / hold / stop）只表达状态，不做装饰。
- **层级靠发丝线 + 一档明度差**，不叠加阴影；面板圆角 8–12px，不嵌套卡片。
- **图标用 `web/src/components/icons.tsx`**，统一 24 网格 / 1.5px 描边。不要引入 emoji 或临时 SVG。
- **文字颜色**：正文 `--ink`，次要 `--ink-2`，元数据 `--ink-3`。三档已按对比度校准，不要自造灰色。
- **动效只有一条曲线** `cubic-bezier(0.2, 0.8, 0.2, 1)`，时长 120 / 220 / 360ms；必须尊重 `prefers-reduced-motion` 与设置里的「减少动态效果」开关。

### 三个视图

| 路由 | 页面 | 关键结构 |
| --- | --- | --- |
| `#chat` | 对话 | 单列可读流；每条回答下有「证据条」——来源 chip、置信度刻度、转人工交接单同一水平带 |
| `#tickets` | 工单 | 账本式列表：固定列头、每行左侧 2px 状态轨；详情面板是四段式进度尺 + 流转时间线 |
| `#kb` | 知识库 | 两列工作台：入库 + 文档账本 ／ 混合检索；下架需二次确认 |

桌面是 220px 导航轨，移动端是顶栏 + 底部 Tab；切换视图时当前项由 2px 强调竖条滑动，内容区沿 1px 发丝线揭开。

**工单：账本 + 详情**

![工单账本：固定列头、逐行状态轨、右端状态对齐](docs/images/console-tickets.png)

![工单详情：四段式进度尺与流转时间线](docs/images/console-ticket-detail.png)

**知识库：两列工作台**

![知识库：入库与文档账本在左，混合检索在右](docs/images/console-kb.png)

浅色主题是同一套令牌的翻转，不是另做一套界面：

![知识库页的浅色主题](docs/images/console-kb-light.png)

**移动端**：导航收进底部 Tab，列表与输入区按 390px 重排。

<p>
  <img src="docs/images/console-chat-mobile.png" alt="移动端对话页" width="300" />
  <img src="docs/images/console-tickets-mobile.png" alt="移动端工单页" width="300" />
</p>

### 开发

```bash
cd web
npm install
npm run dev        # Vite 开发服务，默认代理到 127.0.0.1:8000
npm run build      # 产物写到 web/dist
npm run typecheck  # tsc --noEmit
npm test           # vitest
```

后端端口不是 8000 时，用环境变量覆盖代理目标（[`web/vite.config.ts`](web/vite.config.ts)）：

```bash
# PowerShell
$env:BACKEND_PORT="8011"; npm run dev
```

后端启动时会探测 `WEB_DIST_DIR`（缺省 `web/dist`），存在则以 `StaticFiles` 挂载在 `/`。静态托管**必须最后注册**（在 `/health` 等 API 路由之后），这样 `StaticFiles` 只兜底未匹配的 GET，绝不拦截接口。没构建前端时只是「API 照常、静态 404」，不影响服务。

**改了 `web/src` 一定要重新 `npm run build`**，否则后端托管的还是旧产物——这是最容易踩的坑，会出现「代码改了但页面没变」。

### 连接真实后端

前端默认是 **Mock 模式**（纯本地数据，不发请求）。连真实后端需要两步：

1. 设置里把「后端模式」切到 **Live**；
2. 粘贴后端 `AUTH_SECRET` 并点「签发」，前端会用 WebCrypto 生成合法 HMAC 凭证。

本地跑完整控制台：

```powershell
# 鉴权密钥 + 写操作闸门 + 已构建的前端产物（Windows）
$env:ALLOW_LOCAL_ADMIN_OPS="true"; $env:ALLOW_DEV_TOKEN="true"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# 打开 http://127.0.0.1:8000/#kb
```

macOS / Linux 写法：`ALLOW_LOCAL_ADMIN_OPS=true ALLOW_DEV_TOKEN=true python -m uvicorn app.main:app --port 8000`。

### 知识库控制面板（`#kb`）

两列工作台。左列入库（本地/云端目标可选，支持 txt md csv json html xlsx pdf）与文档账本（带列头的表格，
可多选下架）；右列三层混合检索（语义向量 ∥ 直觉小模型 ∥ 大模型提示词优化），命中结果标注各层来源与相关度。
后端路由统一在 `/admin/knowledge/*`。

注意两点：

- 写操作（上传/下架）受 `ALLOW_LOCAL_ADMIN_OPS` 保护，与 `scripts/*` 一致，生产可关。下架是破坏性操作，界面要求二次点击确认。
- 没配 `EMBEDDING_*` 时仍可入库与检索：走关键词/直觉层，向量层自动跳过；配了 Qdrant 且没 embedding 才会明确报 `503`。

细节见 [`docs/KNOWLEDGE_PANEL.md`](docs/KNOWLEDGE_PANEL.md)。

---

## 运维脚本

> 全部受 `ALLOW_LOCAL_ADMIN_OPS` 闸门保护，未开启会直接拒绝执行（`scripts/secret_scan.py` 除外，它只读扫描凭据模式，发现则 exit 1）。

| 脚本 | 用法 | 作用 |
| --- | --- | --- |
| 审核闸门 | `python -m scripts.review_gate --tenant <t> --doc <path> --action approve\|reject [--doc-type policy] [--reason ...] [--no-audit]` | 运营文档人工审核：approve → 自动切块/embed/入库；reject → 打回；动作都写 audit stream 留痕。approve 需要 embedding 已配，缺则拒绝 |
| S3 冷备 | `python -m scripts.backup_to_s3 --tenant <t> --s3-bucket <b> [--s3-key ...]` | 把该租户 Redis audit stream 全量导出为 jsonl 传到 S3/OSS（bucket 也可用 `S3_BACKUP_BUCKET`） |
| 重索引 | `python -m scripts.reindex [--tenant <t>]` | 给缺 embedding 的老文档补向量并 upsert |
| 密钥扫描 | `python -m scripts.secret_scan` | 扫描工作区凭据模式，发现 → 非零退出 |

---

## 压测

零第三方依赖（仅标准库），分两个角色：

```bash
# 终端 1：起「桩 LLM + fake 向量 + HMAC」的全内存宿主（127.0.0.1:8765，跑完即弃）
python -m loadtest.host
# 它会打印 SECRET 和 token

# 终端 2：打流量（示例 10 并发 / 12s，覆盖 /chat 与 /chat/sse）
python -m loadtest.drive --base-url http://127.0.0.1:8765 \
    --concurrency 10 --duration 12 \
    --token <上面打印的 token> \
    --endpoints chat,chat/sse --out docs/loadtest_baseline.md
```

`drive` 也可以直接打真实服务（设好 `.env` 后 `uvicorn app.main:app &`），把 `--base-url` 指向真实实例。基线数字（见 [`docs/loadtest_baseline.md`](docs/loadtest_baseline.md)）是**相对量级参考**：`/chat` QPS≈73、P99≈660ms（被 Redis 令牌桶卡住，符合既有行为）；`/chat/sse` QPS≈804、P99≈48ms。生产 SLA 要用真实 LLM + Qdrant + Redis 重打，`/chat` 延迟会由真实 LLM 主导。

---

## 测试

```bash
pytest            # 全量
pytest tests/test_multitenant_auth.py   # 多租户鉴验收（401/403/A 读不到 B/SSE/工单流转）
```

覆盖范围包括：多租户鉴权（tenant 只来自凭证）、Qdrant 入库/检索/一致性、护栏（限流并发竞态、熔断、超时重试）、多级兜底、答案缓存失效、工单生命周期、Langfuse span、S3 备份、审核闸门留痕、压测驱动逻辑等。测试通过 `PYTEST_CURRENT_TEST` 自动切到 fakeredis + monkeypatch 桩 LLM/embedding，不依赖外部服务。

---

## 生产部署注意项

- `AUTH_SECRET`：强随机值；不设则所有需鉴权路由 503。
- `ALLOW_DEV_TOKEN` / `ALLOW_LOCAL_ADMIN_OPS`：生产保持 `false`（前者让 `/dev/refresh-token` 404，后者让所有运维脚本拒绝执行）。
- `REDIS_URL`：填真实地址（session/工单/审计/限流/缓存都在 Redis）；老 Redis（<6）客户端已固定 RESP2（`protocol=2`），无需额外处理。
- `QDRANT_DISTANCE` 只可 `cosine`，配错 startup 即报错。
- 换 embedding 模型会改变向量维度，必须同步 `QDRANT_VECTOR_SIZE` 并重建 collection。
- `.env` 含密钥，入库前用 `python -m scripts.secret_scan` 自查；`.env` 本身不要提交。

---

## 版本记录

版本说明与提交哈希见 [`CHANGELOG.md`](CHANGELOG.md)，其中「版本哈希台账」一节记录了三件事：

- **删除**：曾误入库的 `eval/badcase.jsonl`（真实工单号与用户问题原文）、`web/qa/screenshots/`、调试日志与一次性探针，已从全部历史剔除并加入 `.gitignore`。
- **整改**：当前仓库 `b381ac4` 起的完整提交序列。
- **分离**：`boss` 外层仓库解除对 SupportPilot 的子模块指针（`2e6474b3`）。

当前标注版本：`v0.3.0`（石墨控制台前端重做）。查看：

```bash
git show v0.3.0          # 完整版本说明
git log --oneline        # 提交序列
```

**提交前自查**：`python -m scripts.secret_scan`（扫凭据）、`npx tsc --noEmit`（前端类型）、
`python -B -m pytest tests -q`（后端回归）。确认 `git status` 里没有 `eval/badcase.jsonl`、`web/qa/screenshots/` 这类运行态文件。
