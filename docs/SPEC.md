# 倾客 Qingke · 项目规格文档

版本：v1.2 | 更新日期：2026-11-10

---

## 目录

1. 系统概述
2. 架构分层
3. 模块规格
4. API 契约
5. 数据契约
6. 配置与部署
7. 质量基线
8. 故障模式与降级

---

## 1. 系统概述

**倾客** 是企业级多租户客服 Agent，跑在 FastAPI + LangGraph 上，
混合检索 + 多级兜底 + 全链路可观测，24h 接管客服一线高频场景。

### 核心设计原则

| 原则 | 落地 |
|------|------|
| 能省则省 | 规则层召回覆盖 ~80% 高频请求，不进 LLM；热点答案走缓存 |
| 绝不编造 | confidence < 0.4 强制追问；输出端无来源引用则清空拒绝出口 |
| 租户隔离 | Qdrant 单 collection + payload tenant_id 过滤；Redis key 前缀 tenant:{id}:* |
| 可观测 | 每次请求全节点上报 Langfuse；Prometheus 按租户分桶监控 |

### 技术栈

FastAPI / LangGraph / Qdrant / Redis(AOF) / Langfuse 4.x / Prometheus / httpx / boto3 / React+TS / SSE / Nginx

---

## 2. 架构分层

```
客户端（Web / 企微 / App / MCP）
   |
   v
API Gateway（/chat /tickets /mcp/* /health）
   |
   v
服务治理层
   |- RedisRateLimiter    令牌桶（tenant+user 粒度，capacity=10，refill=2/s）
   |- CircuitBreaker      LLM 连续 3 次失败后断开，30s 后半开试探
   |- complete_with_retry 超时 3s x 重试 5 次 x 间隔 5s
   |
   v
安全过滤层
   |- InputGuard   转义 -> 校验(<=2000字) -> PII脱敏 -> 注入检测 -> 敏感词
   `- OutputGuard  来源引用检查 -> 合规检查 -> 敏感词二次过滤
   |
   v
混合检索 融合排序
   |- 规则层：keyword -> doc_ids 精确命中（score=1.0，零成本）
   |- 向量层：bge-m3 embedding -> Qdrant 余弦相似度（top_k=4）
   `- Fusion：双路截断 top_k 后合并，同 doc 双路命中取 max score
   |
   v
置信度路由
   >= 0.7  直出（带来源引用）
   0.4~0.7 标注「仅供参考」
   < 0.4   追问（ClarifyLoop <= 2 轮）
   |
   v
多级兜底
   ClarifyLoop -> 仍无结果 -> 建工单（带完整上下文）
   工单 -> intent 映射团队 -> webhook 通知 -> badcase 沉淀
   |
   v
存储
   Redis(AOF)  session / profile / ticket / audit
   S3/OSS      审计日志每日冷备（scripts/backup_to_s3.py）
   |
   v
可观测性
   Langfuse    每节点 span（tier / status / latency_ms）
   Prometheus  QPS / 错误率 / 延迟 P99 / 转人工率 / 缓存命中率
```

---

## 3. 模块规格

### 3.1 agent/ — LangGraph 状态图

#### 节点列表

| 节点 | 职责 | 输出字段 |
|------|------|---------|
| classify_intent | 强信号词命中 -> ticket；规则层命中 -> generate；LLM 兜底分类 -> 检索 | intent, confidence, tier |
| retrieve_docs | 规则 + 向量双路召回 + 融合排序 | retrieved_docs, confidence, sources |
| route_after_retrieve | 按 confidence 决定 generate / generate_reference / clarify | -> generate_answer 或 -> clarify_loop |
| generate_answer | LLM 生成（带来源引用约束） | answer, marked_reference |
| clarify_loop | 低置信度追问（<= 2 轮）-> 转人工 | need_human, ticket_no |
| ticket | 建工单 + webhook + badcase | ticket_no, created_ticket |

#### 条件路由规则

```
classify_intent:
  intent == "ticket"               -> ticket（强信号词，不检索）
  retrieved_docs 非空（规则命中）  -> generate_answer（快路径）
  其余                             -> retrieve_docs

retrieve_docs:
  confidence >= 0.7              -> generate_answer
  0.4 <= confidence < 0.7        -> generate_answer（marked_reference=True）
  confidence < 0.4               -> clarify_loop

clarify_loop:
  need_human == True             -> ticket
  else                           -> retrieve_docs（重新检索）
```

#### AgentState 核心字段

```python
class AgentState(TypedDict, total=False):
    # 输入
    user_id, tenant_id, session_id, question, trace_id
    # 意图
    intent: str          # refund|return|reship|compensate|promo|ticket|clarify|auto
    tier: str            # rule | vector | fused | llm | none
    confidence: float    # 0.0 ~ 1.0
    # 检索
    retrieved_docs: Annotated[list[dict], add]
    sources: Annotated[list[str], add]
    # 生成
    answer: str
    marked_reference: bool
    # 兜底
    clarify_round: int
    need_human: bool
    ticket_no: str | None
    # 运行时注入（不进 LangGraph 序列化）
    llm, retriever, ticket_store, fallback: object
```

---

### 3.2 knowledge/ — 混合检索

#### Retriever.recall() 流程

```
1. 规则层：query.lower() 遍历 rule_index（keyword -> doc_ids）
   命中 -> score=1.0，via="rule"
2. 向量层：embed(query) -> Qdrant 余弦相似度 top_k=4
   失败 / 未配置 -> 返回空（双路退化为单路，行为不变）
3. Fusion：
   每路截断 top_k -> 合并去重（同 doc 双路命中取 max score，via="fused"）
   按 score 降序取 top_k -> 输出 RetrievalResult
```

#### 知识库生命周期

| 操作 | 行为 |
|------|------|
| 入库 | 切块（500字/重叠50字）-> embed -> 写入 Qdrant，带 expiry_ts=now+30d |
| 过期 | 检索时 expiry_ts < now 的文档被 where 过滤掉 |
| 手动下架 | archive_document() 标记 archived=true，立即失效 |

---

### 3.3 guardrails/ — 服务治理

#### RedisRateLimiter（令牌桶）

```
key:        tenant:{tid}:rate_limit:{uid}
初始容量:   10 tokens
补充速率:   2 tokens/s
TTL:        60s

并发竞态防护：
  读到 Hash 中间态（有 field 但缺 tokens/last_refill）时：
    -> 保守拒绝（return False）
    -> 写回完整字段自愈
    -> 不抛 KeyError（生产压测曾因此 500）
```

#### CircuitBreaker（LLM 熔断）

```
状态机：CLOSED -> OPEN（连续失败>=3）-> HALF_OPEN（30s后试探）-> CLOSED
打开时 complete_with_retry 直接抛 LLMUnavailable，不等超时
```

#### complete_with_retry

```
超时:  3s（settings.llm_timeout_s）
重试:  5 次 x 固定间隔 5s（settings.max_retries / retry_delay_s）
全部失败 -> 抛 LLMUnavailable -> generate_answer 节点返回 need_human=True
```

---

### 3.4 security/ — 双过滤

#### InputGuard 五关

| 顺序 | 关 | 行为 |
|------|----|------|
| 1 | 转义 | 反斜杠 / 双引号 转义 |
| 2 | 校验 | 长度 <= 2000 字，非空 |
| 3 | PII 脱敏 | 手机/身份证/邮箱 -> 首末位保留，中间打码 |
| 4 | 注入检测 | ignore previous instructions / eval( / __import__( 等模式 |
| 5 | 敏感词 | 从 SENSITIVE_WORDS 读取，命中即拒绝 |

#### OutputGuard 三关

| 顺序 | 关 | 行为 | 命中后处理 |
|------|----|------|-----------|
| 1 | 来源引用 | 有候选文档但答案无 [来源N] | **清空答案**（text=""），need_human=True |
| 2 | 合规检查 | 命中 _COMPLIANCE_FORBIDDEN（立即到账 / 绝对没问题 等 4 类绝对化承诺语） | **替换**为"（已按政策核实）"，不整句删除 |
| 3 | 敏感词 | 命中 SENSITIVE_WORDS | **逐字替换**为 *，其余内容保留 |

> 注意：关2 / 关3 是**字符串替换**，不是清空整段答案；只有关1 触发才清空。
> 关2 并非预留扩展位——当前已实际生效，默认拦截 4 类绝对化承诺语。

---

### 3.5 fallback/ — 多级兜底

```
handle_low_confidence（追问入口）
  clarify_round < 2  -> 返回追问 prompt，clarify_round += 1
  clarify_round >= 2 -> _create_ticket()

handle_user_request_human（用户主动转人工）
  直接 _create_ticket()

_create_ticket
  1. TicketStore.create()   -> 工单号 T-{8位大写HEX}（uuid4.hex[:8].upper()）
  2. webhook 通知           -> POST FALLBACK_WEBHOOK_URL（5s 超时，静默失败）
  3. badcase 沉淀          -> 追加 eval/badcase.jsonl（原话 + 历史 + 置信度）

工单 team 映射：
  refund / return / reship  -> aftersales
  compensate                -> quality
  promo                     -> ops
  ticket / clarify / auto   -> general
```

---

### 3.6 app/ — HTTP 接口

#### 路由列表

| 端点 | 方法 | 说明 |
|------|------|------|
| /chat | POST | 同步 chat（完整 graph 链路） |
| /chat/sse | POST | SSE 流式 chat（done 帧带 confidence / sources / ticket_no） |
| /tickets | GET | 列出当前租户 open 工单 |
| /tickets/{no} | POST | 工单状态流转 |
| /mcp/chat | POST | 复用 /chat 全链路（MCP 别名层，零新增依赖） |
| /mcp/tickets | POST | 复用 /tickets 逻辑（MCP 别名层） |
| /mcp/health | GET | 探活 + 组件注入状态（无需鉴权） |
| /health | GET | 基础探活（仅返回 {"status":"ok"}，**不检查**下游依赖状态；组件健康检查请用 /mcp/health） |
| /dev/refresh-token | POST | dev/内网专用：校验 secret -> 签发新 HMAC token（ALLOW_DEV_TOKEN=true 才挂载） |

#### /chat 请求 / 响应契约

```json
// Request
{
  "user_id": "u1",
  "session_id": "s1",
  "question": "我的退款怎么还没到账？",
  "tenant_id": null
}

// Response（200 正常）
{
  "answer": "您的退款已于 3 天前发起，预计 7 个工作日内到账 [来源1]",
  "sources": ["[来源1]"],
  "confidence": 0.82,
  "ticket_no": null,
  "need_human": false,
  "marked_reference": false
}

// Response（429 限流）
{ "answer": "", "sources": [], "confidence": 0.0, "need_human": true }
```

#### /chat/sse SSE 帧格式

```
data: {"chunk": "...", "done": false}

data: {"chunk": "", "done": true,
       "confidence": 0.82, "need_human": false,
       "sources": ["[来源1]"], "ticket_no": null}

> 分片实现：当前按 answer[:20] + answer[20:] 切两块推送，
> 是固定 20 字符边界，**不是 token 级流式**。
> 前端 UI 节奏设计应基于此实现，不可假设逐 token 到达。

// 错误帧
data: {"error": "rate_limited", "done": true}
data: {"error": "input_rejected", "done": true}

> 错误帧与正常 done 帧结构不同：无 confidence / sources / ticket_no 字段，
> 前端 SSE 解析器必须做字段可选处理，不可假设所有 done 帧都有完整结构。
```

---

### 3.7 多租户鉴权

凭证格式：Authorization: Bearer <base64url(payload).base64url(hmac_sha256_sig)>

```
payload = {"tenant_id": "t1"}  ->  base64url 编码
sig     = HMAC-SHA256(AUTH_SECRET, payload_b64)  ->  base64url 编码
token   = "{payload_b64}.{sig_b64}"
```

鉴权失败码：

| 场景 | 状态码 |
|------|--------|
| AUTH_SECRET 未配置 | 503 |
| 无 Authorization 头 / 签名无效 | 401 |
| body.tenant_id 与凭证 tenant 不匹配 | 403 |

**契约**：require_tenant() 返回的 tenant 是下游所有 key 的唯一可信来源
（Redis 前缀、Qdrant payload 过滤、限流 key 必须全部使用此返回值）。

---

## 4. API 契约

### 4.1 /chat 完整处理链路

```
POST /chat
  1. require_tenant            鉴权，tenant 唯一可信来源
  2. _check_rate_limit        Redis 令牌桶
  3. _input_guard.check       五关过滤
  4. build_graph().ainvoke()  classify_intent -> [retrieve_docs ->] generate_answer / clarify_loop / ticket
  5. _output_guard.check      三关过滤（has_docs 来自 graph 结果）
  6. Trace.report             Langfuse 全节点 span
  7. _persist                 session + audit 落 Redis（失败不阻塞）
  8. return ChatResponse
```

### 4.2 工单生命周期

```
create（Agent 自动 或 用户主动）
  status="open"，入 List tickets:open
  webhook 通知（静默失败）
  badcase 追加 eval/badcase.jsonl

POST /tickets/{no}  status="dispatched"
POST /tickets/{no}  status="resolved"
POST /tickets/{no}  status="closed"

> 状态机说明：transition() 目前**不校验状态顺序**，
> 任意状态可直接跳到任意状态（含 open -> closed 跳级）。
> 如需强制状态机，需在 TicketStore.transition() 加前置状态断言。
```

---

## 5. 数据契约

### 5.1 Redis Key 命名空间

| Key 模式 | 类型 | TTL | 说明 |
|---------|------|-----|------|
| tenant:{tid}:session:{sid} | Hash | 7d | 会话历史 |
| tenant:{tid}:profile:{uid} | Hash | 永久 | 用户画像 |
| tenant:{tid}:ticket:{no} | Hash | 永久 | 工单详情 |
| tenant:{tid}:tickets:open | List | 永久 | open 工单队列 |
| tenant:{tid}:audit:stream | Stream | AOF | 审计日志 |
| tenant:{tid}:rate_limit:{uid} | Hash | 60s | 令牌桶状态 |
| tenant:{tid}:cache:{q_hash} | String | 1h | 热点缓存 |

### 5.2 Qdrant 数据模型

| 字段 | 说明 |
|------|------|
| id | uuid5(qingke:tenant_id:doc_id)，重放幂等 |
| vector | 1024 维（bge-m3） |
| payload.tenant_id | 租户过滤主键 |
| payload.doc_id | 文档 ID |
| payload.text | 原文 |
| payload.doc_type | policy / kb 等 |
| payload.archived | 手动下架标记 |
| payload.expiry_ts | 过期时间（epoch 秒），FAR_FUTURE_TS=2100-01-01 等价永久 |

### 5.3 Badcase 格式（eval/badcase.jsonl）

```json
{"ticket_no": "T-ABCD1234",
 "question": "原始问题",
 "history": [{"q":"...", "a":"..."}],
 "confidence": 0.23}
```

---

## 6. 配置与部署

### 6.1 环境变量

完整模板见 .env.example。

核心必填项：

| 变量 | 说明 |
|------|------|
| LLM_API_KEY + LLM_BASE_URL | LLM 端点（国内/国际均可） |
| AUTH_SECRET | 多租户 HMAC 鉴权密钥（不配置则路由 503 拒绝） |

可选项（不配置则自动降级）：

| 变量 | 说明 | 不配置时 |
|------|------|---------|
| REDIS_URL | 真实 Redis 地址 | 自动用 fakeredis |
| QDRANT_URL | 向量库地址 | 自动用内存 FakeVectorStore |
| EMBEDDING_API_KEY + EMBEDDING_BASE_URL | Embedding 端点 | 向量路返回空，检索退化为规则层 |
| LANGFUSE_PUBLIC_KEY + LANGFUSE_SECRET_KEY | 可观测 | trace 不上报，主链路无影响 |
| FALLBACK_WEBHOOK_URL | 工单 webhook | 静默建单，不推送 |
| S3_BACKUP_BUCKET + S3_ENDPOINT | 审计冷备 | 备份脚本需显式传参 |
| ALLOW_DEV_TOKEN | 开启 dev token 刷新端点 | /dev/refresh-token 返回 404 |
| WEB_DIST_DIR | 前端静态产物目录（接口中性：任意含 index.html 的目录可挂载，nginx 之外的后端托管路径） | 缺省 web/dist；目录不存在时静态请求 404（API 照常），app 不崩 |

### 6.2 本地开发

```bash
cp .env.example .env
pip install -r requirements.txt

# 前端生产构建（web/dist，后端与 nginx 均读现成产物；换前端框架只改 WEB_DIST_DIR）
cd web && npm install && npm run build

# 启动后端
python -m uvicorn app.main:app --port 8000

# 启动前端（React + Vite，mock 模式，不碰后端）
cd web && npm install && npm run dev
# 切 live 模式：设置 Sheet -> 粘贴 AUTH_SECRET -> 签发 -> 打 127.0.0.1:8000
```

### 6.3 生产部署

> **Redis 协议版本**：redis-py >= 5 默认协商 RESP3（HELLO 命令），
> Redis 4 / 5 会报 unknown command 'HELLO'。
> 代码已在 _get_redis() 硬编码 protocol=2（RESP2），无需额外配置；
> 升级 redis-py 或改用其他客户端时务必保持 protocol=2。

- 部署方式二选一：
  - **Nginx 反代**（deploy/nginx.conf）：
    - 静态文件：web/dist
    - 反代 /chat /tickets /mcp /dev -> 127.0.0.1:8000
    - SSE 必须 proxy_buffering off（否则流式被缓冲）
    - ALLOW_DEV_TOKEN=false（/dev/refresh-token 404，重鉴权改由宿主/网关注入）
  - **后端直接托管**（app/main.py）：uvicorn 启动时按 WEB_DIST_DIR（缺省 web/dist）挂载静态产物。API 路由先注册、静态只兜底未匹配 GET；目录不存在时降级为只提供 API（静态请求 404，app 不崩）。前提：前端先构建（见 6.2），uvicorn 不触发 npm。

### 6.4 运维脚本

```bash
# 文档入库（审核通过后写 Qdrant）
python -m scripts.review_gate --tenant tenant_001 --doc docs/new_policy.txt --action approve

# 全量重建索引
python -m scripts.reindex --tenant tenant_001

# 审计日志冷备（每日 cron）
python -m scripts.backup_to_s3 --tenant tenant_001 --s3-bucket qingke-audit
```

---

## 7. 质量基线

### 7.1 压测（10 并发）

| 端点 | 总请求 | 错误率 | P99 |
|------|-------|--------|-----|
| /chat | 2046 | 0% | — |
| /chat/sse | 9655 | 0% | 48ms |

限流约束下 /chat QPS 约 73；/chat/sse QPS 约 804。

> **环境说明**：以上基线用桩 LLM + FakeVectorStore + 本地 Redis 跑出，
> 数字是**相对量级参考**，不能直接当生产 SLA 用。
> 生产环境 /chat P99 会被真实 LLM 延迟主导，需重新压测。
> 复现方法见 docs/loadtest_baseline.md。

### 7.2 测试覆盖

| 测试文件 | 覆盖内容 |
|---------|---------|
| test_p0_unified.py | 端到端：HTTP + fakeredis + 桩 LLM + 节点契约 |
| test_t1_dotenv.py | 环境变量 / dotenv 加载契约 |
| test_e2e_real.py | 真实外部依赖端到端（真 Qdrant / Langfuse） |
| test_multitenant_auth.py | HMAC 鉴权：401 / 403 / 503 各路径 |
| test_fallback.py | 多级兜底：追问 -> 建单 -> webhook -> badcase |
| test_t2_qdrant_search.py | Qdrant 对拍：真实 client stub + 距离 guard |
| test_t2_qdrant_ingestion.py | Qdrant 入库：写入 / payload 过滤 / 生命周期 |
| test_t2_qdrant_parity.py | Qdrant 与内存店检索同层对拍 |
| test_t3_fake_store.py | fakeredis / FakeVectorStore 与真实后端同层契约 |
| test_t4_langfuse.py | Langfuse 上报链路（假端点对拍） |
| test_storage_guardrails.py | 限流并发竞态 + 熔断器状态机 |
| test_s3_backup.py | S3 冷备：stub client 注入 |
| test_mcp_server.py | MCP 别名层：/mcp/chat 全链路复用 |
| test_trace_chat.py | Langfuse 4.x span 上报契约 |
| test_runtime_observability.py | Prometheus 生命周期 + 租户计数透传 + 限流响应契约 |
| test_chat_sse_observability.py | SSE 边界帧格式 + 短/长答案分片 + 错误帧契约 |
| test_admin_ops.py | 管理操作授权 + reindex/备份契约 |
| test_answer_cache_integration.py | 答案缓存：/chat 与 /chat/sse 共享缓存 |
| test_secret_hygiene.py | 密钥卫生：secret_scan 拒绝合成凭证 |
| test_review_gate_audit.py | Review Gate 审核留痕 + S3 导出格式 |
| test_ticket_lifecycle.py | 工单状态流转 + 多租户隔离 |
| test_security.py | 输入/输出双过滤五关三关 |
| test_answer_cache.py | 热点缓存 hit/miss/过期/版本失效 |
| test_routing.py | 置信度三段路由 + 条件路由表 |
| test_nodes.py | LangGraph 各节点独立契约 |
| test_rate_limiter_concurrency.py | 限流并发竞态复现 + 修复验证 |
| test_qdrant_distance_guard.py | QDRANT_DISTANCE 只允许 cosine |
| test_loadtest.py | 10 并发压测基线（0 错误率） |

### 7.3 已知边界

- 401 重鉴权依赖 /dev/refresh-token（dev/内网），生产需宿主网关注入 token
- 单 bundle 未拆路由 chunk（gzip 约 105KB），首屏可优化
- 前端测试覆盖：SSE 解析器 + 适配器有单测；useSseChat / useTicketTransition 无单测
- 静态托管：WEB_DIST_DIR 指向不存在目录时降级为只提供 API（静态请求 404，app 不崩）；Nginx 反代与后端直接托管二选一
- test_t1_dotenv 全量跑时 1 例 flaky（_defaults_without_env 过滤名单漏 ALLOW_DEV_TOKEN，import config 注入 os.environ 所致）；单独跑通过，非产品 bug

---

## 8. 故障模式与降级

| 故障 | 降级行为 |
|------|---------|
| Redis 不可用 | 启动失败（生产）/ fakeredis（开发） |
| LLM 超时 / 不可达 | generate_answer 节点捕获 LLMUnavailable -> 返回 answer=""，need_human=True；**不建单、不追问**，用户拿到空答案 + 转人工标记 |
| Embedding 未配置 | 向量路返回空，检索退化为规则层单路 |
| Qdrant 不可达 | 启动不阻塞（rule_index scan 失败 -> 空 index），检索退化为规则层 |
| OutputGuard 拒绝 | answer 清空，need_human=True |
| Webhook 超时 | 静默失败，工单已建（ticket_no 正常返回） |
| Langfuse 不可达 | langfuse=None，trace 不上报，主链路无影响 |
| AUTH_SECRET 未配置 | 所有需鉴权路由返回 503 |

---

## 附：目录结构

```
qingke/
├── agent/          LangGraph 状态图 / 节点 / Prompt
├── app/            FastAPI 入口 + 路由 + MCP + 鉴权
├── guardrails/     限流 / 熔断 / 超时重试
├── security/       输入 / 输出双过滤
├── knowledge/      向量库 / 检索 / 融合 / 入库 / 生命周期
├── fallback/       多级兜底（追问 -> 建单 -> webhook -> badcase）
├── storage/        Redis 存储（session / profile / ticket / audit）
├── observability/  Langfuse Trace + Prometheus 指标
├── scripts/        运维脚本（冷备 / 审核门 / 重建索引）
├── tests/          测试
├── web/            前端（React + Vite + TS + Zustand）
├── deploy/         Nginx 配置
├── docs/           文档（含本规格）
├── eval/           badcase 评估集
└── _verification/  真实 Qdrant / Langfuse 端到端验证脚本
```


