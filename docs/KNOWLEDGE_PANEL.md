# 知识库控制面板（/kb/*）

面向"纯知识库管理"的运营界面：上传多格式文件、选择落到本地或云端、用三层混合检索
决定返回哪段知识。前端入口是 `#kb`（顶栏「知识库」Tab）。

## 后端端点

| 端点 | 方法 | 作用 |
| --- | --- | --- |
| `/kb/upload` | POST (multipart) | 多文件上传 → 解析 → 切块 → 入库 → 原文落盘 |
| `/kb/list` | GET | 列出当前租户文档（含 `content_version`、归档态） |
| `/kb/search` | POST | 三层混合检索，返回命中片段与所属层 |
| `/kb/delete` | POST | 下架：向量库 archive + 原文删除 + 缓存失效 |

全部走 `require_tenant` HMAC 鉴权，租户隔离与 `/chat` 一致。

## 上传：支持格式与存储目标

解析器 `knowledge/parsers.py` 支持 `.txt .md .csv .tsv .json .html .xlsx .pdf`。
标准库覆盖前六种；`xlsx`/`pdf` 需要可选依赖：

```bash
pip install openpyxl pdfplumber
```

存储目标由请求参数 `store_target` 决定（`local` / `s3`），未传时用 `.env` 的
`KB_STORE_TARGET`：

- `local`：写到 `knowledge/store_targets/local/{tenant}/kb_{digest}`（已被 git 忽略）
- `s3`：写到 `S3_KNOWLEDGE_BUCKET`，支持 `S3_ENDPOINT` 指向 OSS/MinIO；
  boto3 缺失或凭据不全时自动降级为本地，并在响应 `store_target=local_degraded` 中体现

原文按内容指纹命名，同一文件重复上传幂等。

## 三层混合检索

`knowledge/retrieval.py` 的 `HybridRetriever` 把三路结果合并：

| 层 | 标识 | 机制 | 缺失时 |
| --- | --- | --- | --- |
| 语义向量 | `semantic` | embedding + 余弦召回（Qdrant / Fake） | 自动跳过 |
| 直觉小模型 | `intuition` | 语料级 TF-IDF 词法排序器（零外部训练） | 恒可用 |
| 提示词优化 | `llm_opt` | 用大模型把问题改写成检索关键词，再召回一次 | 无 LLM key 时自动跳过 |

合并规则：同一文档多路命中取最高分；直觉层分数按当次最高分归一，和向量层同量级。
响应里的 `via` 字段标明每个片段由哪几层选中，`tiers_used` 是本次实际生效的层，
`optimized_query` 在提示词优化真正改写成功时返回改写后的词。

只有同时配置了 `LLM_API_KEY` 与 `LLM_BASE_URL` 才启用 `llm_opt`（否则不发无谓请求）。
换真训练的小模型时，只需实现 `rank(query, top_k) -> list[dict]`，替换 `IntuitionRanker`。

## 一次上传的内部流程

```
UploadFile → extract_text(格式解析)
          → sha1 内容指纹 → doc_id = kb_{digest}
          → ingest_document: 500/50 切块 + embed + 写向量库（doc_{digest}_chunk_N）
          → KnowledgeFileStore.put: 原文 KB_{digest} 落到目标存储
```

下架时按 `doc_{digest}_chunk_N` 反推原文键 `kb_{digest}`，保证向量与原文一起清掉。
