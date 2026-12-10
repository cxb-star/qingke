"""T2 · 真实 Qdrant 端到端验证（需要 QDRANT_URL）。

流程：
  1. 用 settings 构造 QdrantVectorStore（collection 不存在会自动创建）；
  2. 用真实 Embedding API（BAAI/bge-m3, 1024 维）生成 query/doc 向量；
  3. 写入探针租户：正常 / archived / 已过期 / 其他租户各一条；
  4. search：只返回正常文档，score 与 Python 余弦一致，租户隔离生效；
  5. list_all / get_text 形状与翻页校验；
  6. finally 删除探针租户的全部 point。

运行（在 qingke 目录，先配好 QDRANT_URL / QDRANT_API_KEY）：
  python _verification/verify_t2_qdrant.py
"""
import asyncio
import math
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import settings  # noqa: E402
from knowledge.vector_store import QdrantVectorStore, get_vector_store  # noqa: E402
from llm import build_embedding  # noqa: E402


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb) if na and nb else 0.0


async def _cleanup(store: QdrantVectorStore, tenant_id: str):
    from qdrant_client.http import models as qm
    client = store._get_client()
    await client.delete(
        collection_name=store._collection,
        points_selector=qm.Filter(must=[
            qm.FieldCondition(key="tenant_id", match=qm.MatchValue(value=tenant_id)),
        ]),
        wait=True,
    )


async def _preflight(store: QdrantVectorStore) -> bool:
    """先探一次只读接口，把鉴权/网络问题在写数据之前暴露出来。"""
    from qdrant_client.http.exceptions import UnexpectedResponse
    try:
        await store._get_client().get_collections()
        return True
    except UnexpectedResponse as exc:
        print(f"[blocked] Qdrant 拒绝访问：{exc}")
        print("  请核对 QDRANT_API_KEY：Qdrant Cloud 的 key 是很长的 JWT，"
              "不是 8 位占位符；也确认 QDRANT_URL 带了 :6333。")
        return False
    except Exception as exc:  # 网络/证书/DNS
        print(f"[blocked] 无法连接 Qdrant：{type(exc).__name__}: {exc}")
        return False


async def main() -> int:
    if not settings.qdrant_url:
        print("[blocked] 未配置 QDRANT_URL，跳过真实 Qdrant 验证")
        return 3

    embed = build_embedding()
    if embed is None:
        print("[blocked] 未配置 EMBEDDING_API_KEY / EMBEDDING_BASE_URL")
        return 3

    store = get_vector_store(settings, embed_model=embed.embed)
    if not isinstance(store, QdrantVectorStore):
        print(f"[blocked] 当前向量库是 {type(store).__name__}，请把 VECTOR_BACKEND 设为 qdrant")
        return 3

    if not await _preflight(store):
        await store.aclose()
        await embed.aclose()
        return 2

    tenant = f"verify-{uuid.uuid4().hex[:8]}"
    other = tenant + "-other"
    try:
        doc_vec = await embed.embed("退货政策：签收后 7 天内可无理由退货")
        other_vec = await embed.embed("物流时效：一般 48 小时内发货")
        query_vec = await embed.embed("怎么退货")
        if not doc_vec or not other_vec or not query_vec:
            print("[fail] Embedding API 调用失败")
            return 2

        past = datetime(2000, 1, 1, tzinfo=timezone.utc).isoformat()
        await store.add(tenant, ["ok"], ["退货政策：签收后 7 天内可无理由退货"],
                        [{"doc_type": "policy"}], [doc_vec])
        await store.add(tenant, ["archived"], ["这是一条已下架的旧政策"],
                        [{"doc_type": "policy"}], [other_vec])
        await store.add(tenant, ["expired"], ["这是一条已经过期的政策"],
                        [{"doc_type": "policy", "expiry_date": past}], [doc_vec])
        await store.add(other, ["cross"], ["别的租户的政策"],
                        [{"doc_type": "policy"}], [doc_vec])
        await store.archive(tenant, ["archived"])

        results = await store.search("怎么退货", tenant, 5)
        ids = [r["id"] for r in results]
        print(f"[search] ids={ids} scores={[r['score'] for r in results]}")
        assert "ok" in ids, "正常文档必须被召回"
        assert "archived" not in ids, "已归档文档不得被召回"
        assert "expired" not in ids, "已过期文档不得被召回"
        assert "cross" not in ids, "其他租户文档不得被召回"

        score = next(r["score"] for r in results if r["id"] == "ok")
        # 对照实现：用 query 向量与 doc 向量算余弦（同一段文本的 embedding 应稳定）
        expected = round(cosine(query_vec, doc_vec), 4)
        assert abs(score - expected) < 1e-3, f"score={score} 与余弦对照 {expected} 不一致"
        print(f"[score] got={score} reference={expected}")

        docs = await store.list_all(tenant)
        assert set(docs) == {"ok", "archived", "expired"}, f"list_all 少了文档：{set(docs)}"
        assert docs["archived"]["archived"] is True
        assert set(docs["ok"]) == {"text", "metadata", "embedding", "archived"}

        texts = await store.get_text(tenant, ["ok", "archived", "not-exist"])
        assert set(texts) == {"ok", "archived"}, f"get_text 返回异常：{set(texts)}"
        print(f"[list_all] {len(docs)} docs | [get_text] {len(texts)} hits")
        print("[PASS] 真实 Qdrant 端到端验证通过")
        return 0
    except AssertionError as exc:
        print(f"[fail] {exc}")
        return 1
    finally:
        try:
            await _cleanup(store, tenant)
            await _cleanup(store, other)
            print(f"[cleanup] 已删除探针租户 {tenant} / {other}")
        except Exception as exc:
            print(f"[cleanup] 跳过（{type(exc).__name__}: {str(exc)[:80]}）")
        finally:
            await store.aclose()
            await embed.aclose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
