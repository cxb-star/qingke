# 倾客 Qingke · 项目状态与任务清单

> 生成时间：2026-11-10 · 依据：qingke/README.md、docs/SPEC.md、web/docs/QUALITY_REPORT.md、
> deploy/B档_静态托管任务书.md、web/docs/BACKEND_LINK.md、docs/resume_qingke.md 及本机实测

---

## 1. 项目目标

企业级多租户客服 Agent，FastAPI + LangGraph 架构，24h 接管电商/售后一线高频咨询（退款、退货、补发、投诉）。三条核心承诺：

- 高频问题自动应答（规则层覆盖约 80% 请求，不进 LLM，省 token）
- 答不上绝不硬答、安全转人工（低置信度追问 <=2 轮，兜底建工单）
- 多租户 SaaS：跨租户数据零串扰

## 2. 不可变的约束（由测试锁死，改动即破坏契约）

- Settings 字段名、顺序、默认值不可变（test_t1_dotenv.py 三层锁定：声明层 / 契约层 / 同类实现对照）；新增字段只允许追加（allow_dev_token、fallback_webhook_url、fallback_badcase_path）
- _load_sensitive_words() 按逗号切分 + strip + 丢弃空项
- requirements.txt 中 python-dotenv>=1.0 不可缺、不可升降
- 置信度阈值契约：>=0.7 直出 / 0.4~0.7 标注"仅供参考" / <0.4 追问，非可调参数
- Qdrant 距离只允许 cosine（配错 startup 报错）；redis-py 强制 protocol=2（RESP3 HELLO 在老版 Redis 报错）

## 3. 技术方案与七步落地顺序

0 基础设施：Redis(AOF) + Qdrant + Langfuse + Prometheus + Grafana
1 guardrails/：服务治理——限流(令牌桶) + 熔断(连续3败断, 30s半开) + 超时(3s)+重试(5x5s)
2 security/：InputGuard 五关(转义/校验/PII/注入/敏感词) + OutputGuard 三关(来源引用清空/合规替换/敏感词替换)
3 agent/ + knowledge/：规则∥向量双路召回 -> 融合排序 -> 置信度三段路由 -> LLM 生成（带来源约束）
4 observability/：Langfuse 分节点 span(tier/status/latency_ms) + Prometheus 租户分桶指标 + 三层日志
5 app/：FastAPI 路由(/chat /chat/sse /tickets /mcp/* /health /dev/refresh-token) + HMAC 多租户鉴权 + SSE 契约 + B 档静态托管(WEB_DIST_DIR)
6 storage/：Redis 全面替代 SQLite——session/profile/ticket/audit 四类 key，统一 tenant:{tid}:* 前缀
7 scripts/：backup_to_s3.py(审计冷备) + review_gate.py(文档审核门) + reindex.py(索引重建) + secret_scan.py(密钥卫生)

依赖关系：主线串行；1 与 2 可并行；4 嵌套并行（Trace 依赖 3、Prometheus 端点依赖 5）；B 档静态托管依赖第 5 步完成；7 是最后消费方（backup 消费第 6 步审计流、review_gate 消费第 3 步入库链路）。

## 4. 当前进度：已验证 vs 已修改

已验证（2026-11-10 实测复跑）：
- 后端 pytest：188 passed / 4 skipped / 1 failed（flaky 待修）
- 前端 tsc 0 错、vite build 通过、vitest 9/9（SSE 解析器）
- 10 并发压测基线：/chat 0 错误率、/chat/sse QPS≈804、P99 48ms
- QA 脚本验证真实链路 + 401 自愈闭环；B 档静态托管托管生效/降级双路径已验

已修改（工作区内、未提交）：
- app/main.py：WEB_DIST_DIR 静态托管 + 缺目录降级
- README.md：运行链路改为构建前置 + USE_LLM_INTENT 开关说明
- qingke/frontend/ 旧壳已删除
- eval/badcase.jsonl 持续沉淀（测试副产物）

## 5. 剩余问题与收尾任务（按优先级）

1. [P0] 修 flaky 测试：_defaults_without_env() 过滤名单补 ALLOW_DEV_TOKEN（根因：.env 含该键，全量运行时先 import config 灌入 os.environ，子进程继承导致默认值断言失败；单跑通过、全量失败）
2. [P0] qingke/ 首次 git 提交（目前 0 次提交，全部 untracked，无版本锚点；建议先建 codex/ 分支）
3. [P1] B 档验收第 6~8 条收口：换前端最小静态原型做接口中性实测
4. [P1] 前端工程债：useSseChat / useTicketTransition / chatStore 补单测；上 ESLint/Prettier；CI 流水线
5. [P2] 产品边界项：工单状态机 transition() 加前置状态断言；SSE 分片改 token 级（与前端验收清单 §3 联动）
6. [P2] 4 个 skip 的用例需真实外部依赖（真 Qdrant / Langfuse 端点）才能覆盖

## 6. 工作区与版本状态

- 工作区：C:\Users\bin\Documents\ChatGPT\boss专家；项目在 qingke/
- 外层 git 仓库：仅 1 个初始 commit (7f00e7a, 2026-10-10)，只跟踪 agent_knowledge_self_built 子模块指针
- qingke/ 本体：无任何 git 历史，全部文件 untracked；子模块 agent_knowledge_self_built 有 new commits/modified/untracked
- 结论：项目目前只有文件级工作区，无版本历史兜底——收尾任务第 2 条优先级最高

---

关联文档：
- 规格：docs/SPEC.md（v1.1, 2026-11-01）
- 架构与运行：README.md
- 前端质量：web/docs/QUALITY_REPORT.md
- 前后端对接：web/docs/BACKEND_LINK.md
- 部署任务书：deploy/B档_静态托管任务书.md
- 面试口径：docs/resume_qingke.md
