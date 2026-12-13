"""向量库抽象层：供 Retriever / Ingestion / Lifecycle 使用。

接口约定（所有实现统一）：
  VectorStore.search(query, tenant_id, n) -> list[dict]
      返回 [{"id": str, "score": float, "text": str}]，score 为余弦相似度（越大越相关）
  VectorStore.add(tenant_id, ids, documents, metadatas, embeddings=None)
  VectorStore.archive(tenant_id, doc_ids, archived=True)
  VectorStore.list_all(tenant_id) -> dict[str, dict]
  VectorStore.get_text(tenant_id, doc_ids) -> dict[str, str]

FakeVectorStore 用于本地开发，QdrantVectorStore 用于生产（Qdrant / Qdrant Cloud）。
"""
from __future__ import annotations
import asyncio
import inspect
import math
import re
import time
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional


DEFAULT_COLLECTION = "knowledge_embeddings"
# 没有过期时间的文档视为永不过期（2100-01-01T00:00:00Z）
FAR_FUTURE_TS = 4102444800

_DISTANCE_ALIASES = {
    "cosine": "cosine", "cos": "cosine",
    "dot": "dot", "ip": "dot",
    "euclid": "euclid", "euclidean": "euclid", "l2": "euclid",
}


def _normalize_distance(name: str) -> str:
    chosen = (name or "cosine").strip().lower()
    if chosen not in _DISTANCE_ALIASES:
        raise ValueError(
            f"未知的 QDRANT_DISTANCE: {name!r}，可选 {sorted(set(_DISTANCE_ALIASES))}"
        )
    return _DISTANCE_ALIASES[chosen]


def _validate_vector(values) -> Optional[list[float]]:
    """把查询/写入向量规整成 list[float]；空值、非数值、NaN/Inf 一律返回 None。"""
    if values is None:
        return None
    try:
        nums = [float(v) for v in values]
    except (TypeError, ValueError):
        return None
    if not nums or not all(math.isfinite(v) for v in nums):
        return None
    return nums


def _coerce_limit(n) -> Optional[int]:
    try:
        limit = int(n)
    except (TypeError, ValueError):
        return None
    return limit if limit > 0 else None


def _point_id(tenant_id: str, doc_id: str) -> str:
    """doc_id -> 稳定 UUID。同一 (tenant, doc) 永远映射到同一 point，写入天然幂等。"""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"qingke:{tenant_id}:{doc_id}"))


_LEXICAL_RE = re.compile(r"[A-Za-z0-9]+|[\u4e00-\u9fff]")


def _lexical_terms(text: str) -> set[str]:
    """轻量分词：英文/数字按整词，中文按单字（中文无空格，不切字就永远匹配不上）。"""
    return set(_LEXICAL_RE.findall((text or "").lower()))


def _to_epoch_seconds(value) -> Optional[int]:
    """把 ISO 字符串 / datetime / 数字统一转成 epoch 秒；无法解析返回 None。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _expiry_ts(metadata: dict | None) -> int:
    """payload.expiry_ts：metadata.expiry_date 有值则用它，否则用永不过期哨兵。"""
    ts = _to_epoch_seconds((metadata or {}).get("expiry_date"))
    return ts if ts is not None else FAR_FUTURE_TS


class VectorStore(ABC):
    """抽象基类，强制所有实现提供以下接口。"""

    # True 表示实现支持直接传向量检索（Retriever 可省掉一次 embedding）
    supports_vector_query: bool = False

    @abstractmethod
    async def search(self, query: str, tenant_id: str, n: int = 4) -> list[dict]:
        raise NotImplementedError

    @abstractmethod
    async def add(
        self,
        tenant_id: str,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict] | None = None,
        embeddings: list[list[float]] | None = None,
        answer_cache=None,
    ) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    async def archive(self, tenant_id: str, doc_ids: list[str], archived: bool = True):
        raise NotImplementedError

    @abstractmethod
    async def list_all(self, tenant_id: str) -> dict[str, dict]:
        raise NotImplementedError

    async def get_text(self, tenant_id: str, doc_ids: list[str]) -> dict[str, str]:
        """返回 {doc_id: text}，用于检索后补齐文本内容。"""
        raise NotImplementedError

    async def search_by_vector(self, vector, tenant_id: str, n: int = 4) -> list[dict]:
        """用现成向量检索；默认实现不支持，需实现方显式覆写。"""
        raise NotImplementedError(
            f"{type(self).__name__} 不支持直接传向量检索，请调用 search()"
        )


# ── FakeVectorStore：内存 mock，与原有 FakeChroma 接口等价 ───────────────────────


class FakeVectorStore(VectorStore):
    """开发用内存实现，支持 search / add / get_text。"""

    def __init__(self, embed_model=None):
        self._data: dict[str, dict[str, dict]] = {}  # tenant_id -> {doc_id: {text, metadata, embedding}}
        self._tenant_collections: set[str] = set()
        # 可选：拿到 embedding 客户端时，search() 会用它算真实查询向量做余弦，
        # 而不是以前那个与问题无关的常量伪向量（分数可能为负，直接判成低置信度）。
        self._embed_model = embed_model

    def ensure_tenant(self, tenant_id: str):
        if tenant_id not in self._tenant_collections:
            self._data[tenant_id] = {}
            self._tenant_collections.add(tenant_id)

    def add_docs(self, tenant_id: str, docs: dict[str, dict]):
        """批量注入文档 {doc_id: {"text": ..., "metadata": {...}, "embedding": [...]}}。"""
        self.ensure_tenant(tenant_id)
        enriched = dict(docs)
        for doc_id, payload in enriched.items():
            enriched[doc_id] = dict(payload)
            enriched[doc_id].setdefault("content_version", _content_version(payload.get("text", "")))
        self._data[tenant_id].update(enriched)

    async def search(self, query: str, tenant_id: str, n: int = 4) -> list[dict]:
        docs = self._data.get(tenant_id)
        if not docs:
            return []
        q = await self._embed_query(query)
        if q is None:
            # 没有可用向量（未配 embedding / 文档没向量）：退化成词法打分，
            # 至少让关键词层可用，且分数仍落在 [0,1]。
            return self._search_lexical(query, tenant_id, n)
        return self._search_by_vector(q, tenant_id, n)

    async def _embed_query(self, query: str):
        """把查询转成向量；客户端缺失或调用失败时返回 None（由上层降级）。"""
        if self._embed_model is None:
            return None
        try:
            emb = self._embed_model(query)
            if inspect.isawaitable(emb):
                emb = await emb
            return _validate_vector(emb)
        except Exception:
            return None

    def _search_by_vector(self, q, tenant_id: str, n: int) -> list[dict]:
        """用真实查询向量做余弦相似度检索（与 Qdrant cosine 语义一致）。"""
        docs = self._data.get(tenant_id) or {}
        q = _validate_vector(q)
        if q is None:
            return []
        q_mag = (sum(v * v for v in q) ** 0.5) or 1.0
        results = []
        for doc_id, item in docs.items():
            if item.get("archived"):
                continue
            emb = _validate_vector(item.get("embedding"))
            if emb is None or len(emb) != len(q):
                continue
            dot = sum(a * b for a, b in zip(emb, q))
            mag = (sum(v * v for v in emb) ** 0.5) or 1.0
            score = dot / (mag * q_mag)
            results.append({"id": doc_id, "score": round(score, 4),
                            "text": item.get("text", ""),
                            "content_version": item.get("content_version", 0)})
        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:n]

    def _search_lexical(self, query: str, tenant_id: str, n: int) -> list[dict]:
        """无向量时的词法兜底：英文按词、中文按字，按重合度打分。"""
        docs = self._data.get(tenant_id, {})
        q_words = _lexical_terms(query)
        results = []
        for doc_id, item in docs.items():
            if item.get("archived"):
                continue
            text = item.get("text", "")
            overlap = q_words & _lexical_terms(text)
            if not overlap:
                continue
            score = min(0.9, 0.3 + 0.6 * len(overlap) / max(1, len(q_words)))
            results.append({"id": doc_id, "score": round(score, 4), "text": text,
                            "content_version": item.get("content_version", 0)})
        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:n]

    async def add(
        self,
        tenant_id: str,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict] | None = None,
        embeddings: list[list[float]] | None = None,
        answer_cache=None,
    ) -> list[str]:
        self.ensure_tenant(tenant_id)
        metadata_list = metadatas or [{}] * len(ids)
        embedding_list = embeddings or [None] * len(ids)
        for i, doc_id in enumerate(ids):
            replaced = doc_id in self._data[tenant_id]
            self._data[tenant_id][doc_id] = {
                "text": documents[i],
                "metadata": metadata_list[i],
                "embedding": embedding_list[i],
                "archived": False,
                "content_version": _content_version(documents[i]),
            }
            if replaced and answer_cache is not None:
                await answer_cache.invalidate_sources(tenant_id, {doc_id})
        return list(ids)

    async def archive(self, tenant_id: str, doc_ids: list[str], archived: bool = True,
                      answer_cache=None):
        if tenant_id not in self._data:
            return
        for did in doc_ids:
            if did in self._data[tenant_id]:
                self._data[tenant_id][did]["archived"] = archived
        if answer_cache is not None and archived:
            await answer_cache.invalidate_sources(tenant_id, set(doc_ids))

    async def list_all(self, tenant_id: str) -> dict[str, dict]:
        return {
            doc_id: {
                "text": item.get("text", ""),
                "metadata": item.get("metadata", {}),
                "embedding": item.get("embedding"),
                "archived": item.get("archived", False),
                "content_version": item.get("content_version", _content_version(item.get("text", ""))),
            }
            for doc_id, item in self._data.get(tenant_id, {}).items()
        }

    async def list_tenants(self) -> set[str]:
        return set(self._tenant_collections)

    async def get_text(self, tenant_id: str, doc_ids: list[str]) -> dict[str, str]:
        if tenant_id not in self._data:
            return {}
        return {
            did: self._data[tenant_id][did]["text"]
            for did in doc_ids
            if did in self._data[tenant_id]
        }


# ── QdrantVectorStore：Qdrant / Qdrant Cloud 生产实现 ──────────────────────────


def _tenant_only_filter(tenant_id: str):
    from qdrant_client.http import models as qm
    return qm.Filter(must=[
        qm.FieldCondition(key="tenant_id", match=qm.MatchValue(value=tenant_id)),
    ])


def _tenant_filter(tenant_id: str, now: int | None = None):
    """检索过滤：同租户 + 未归档 + 未过期。"""
    from qdrant_client.http import models as qm
    now = int(time.time()) if now is None else int(now)
    return qm.Filter(must=[
        qm.FieldCondition(key="tenant_id", match=qm.MatchValue(value=tenant_id)),
        qm.FieldCondition(key="archived", match=qm.MatchValue(value=False)),
        qm.FieldCondition(key="expiry_ts", range=qm.Range(gt=now)),
    ])


def _doc_filter(tenant_id: str, doc_ids: list[str]):
    from qdrant_client.http import models as qm
    return qm.Filter(must=[
        qm.FieldCondition(key="tenant_id", match=qm.MatchValue(value=tenant_id)),
        qm.FieldCondition(key="doc_id", match=qm.MatchAny(any=list(doc_ids))),
    ])


def _distance_enum(name: str):
    from qdrant_client.http import models as qm
    return {
        "cosine": qm.Distance.COSINE,
        "dot": qm.Distance.DOT,
        "euclid": qm.Distance.EUCLID,
    }[name]


def _payload_indexes(qm):
    """过滤会用到的字段都要建索引：Qdrant Cloud 对无索引字段过滤直接 400。"""
    return (
        ("tenant_id", qm.PayloadSchemaType.KEYWORD),
        ("doc_id", qm.PayloadSchemaType.KEYWORD),
        ("archived", qm.PayloadSchemaType.BOOL),
        ("expiry_ts", qm.PayloadSchemaType.INTEGER),
    )


async def _ensure_payload_index(client, collection: str, field_name: str, field_schema):
    try:
        await client.create_payload_index(
            collection, field_name=field_name, field_schema=field_schema,
        )
    except Exception as exc:
        # 重复建索引是幂等的；不同版本报错文案不同，这里只吞“已存在”
        if "exist" not in str(exc).lower():
            raise


class QdrantVectorStore(VectorStore):
    """Qdrant 生产实现（Qdrant Cloud / 自托管）。

    设计要点：
      * 单 collection + payload 过滤，不按租户建 collection；
      * point id = uuid5("qingke:{tenant_id}:{doc_id}")，写入走 upsert，重放幂等；
      * payload: {tenant_id, doc_id, text, metadata, archived, expiry_ts}；
        expiry_ts 为 epoch 秒，没有过期时间的文档写 FAR_FUTURE_TS；
      * search 的 score 直接用 Qdrant 的余弦相似度，语义与旧实现一致（越大越相关）。

    维度必须与 embedding 模型一致（bge-m3 = 1024），由 QDRANT_VECTOR_SIZE 控制。
    """

    supports_vector_query = True

    def __init__(self, url: str, api_key: str = "",
                 collection: str = DEFAULT_COLLECTION, vector_size: int = 1024,
                 distance: str = "cosine", timeout: float = 5.0,
                 embed_model=None, prefer_grpc: bool = False, client=None):
        if not url and client is None:
            raise ValueError("QdrantVectorStore 需要 url（或注入 client）")
        self._base = (url or "").rstrip("/")
        self._api_key = api_key or None
        self._collection = collection or DEFAULT_COLLECTION
        self._vector_size = int(vector_size)
        self._distance = _normalize_distance(distance)
        self._timeout = float(timeout)
        self._prefer_grpc = bool(prefer_grpc)
        self._embed_model = embed_model
        self._client = client
        self._ready = False
        self._init_lock = asyncio.Lock()

    # ── 基础设施 ──

    def _get_client(self):
        """延迟创建客户端：只有真正用到 Qdrant 时才 import / 连接。"""
        if self._client is None:
            try:
                from qdrant_client import AsyncQdrantClient
            except ImportError as exc:  # pragma: no cover - 依赖缺失时的明确报错
                raise RuntimeError(
                    "未安装 qdrant-client，请执行 pip install 'qdrant-client>=1.10'"
                ) from exc
            self._client = AsyncQdrantClient(
                url=self._base, api_key=self._api_key,
                timeout=self._timeout, prefer_grpc=self._prefer_grpc,
            )
        return self._client

    async def _ensure_collection(self):
        """首次使用时建 collection + payload 索引；并发下只建一次。"""
        if self._ready:
            return
        async with self._init_lock:
            if self._ready:
                return
            client = self._get_client()
            from qdrant_client.http import models as qm
            if not await client.collection_exists(self._collection):
                await client.create_collection(
                    collection_name=self._collection,
                    vectors_config=qm.VectorParams(
                        size=self._vector_size,
                        distance=_distance_enum(self._distance),
                    ),
                )
            # collection 已存在也要补齐索引：老 collection / 手工建的 collection
            # 可能缺 archived、expiry_ts，检索时会 400。
            for field_name, field_schema in _payload_indexes(qm):
                await _ensure_payload_index(client, self._collection,
                                            field_name, field_schema)
            self._ready = True

    async def _embed(self, query: str) -> Optional[list[float]]:
        if self._embed_model is None:
            return None
        embedding = self._embed_model(query)
        if inspect.isawaitable(embedding):
            embedding = await embedding
        return _validate_vector(embedding)

    # ── 检索 ──

    async def search(self, query: str, tenant_id: str, n: int = 4) -> list[dict]:
        limit = _coerce_limit(n)
        if limit is None:
            return []
        vector = await self._embed(query)
        if vector is None:
            return []
        return await self.search_by_vector(vector, tenant_id, limit)

    async def search_by_vector(self, vector, tenant_id: str, n: int = 4) -> list[dict]:
        """直接传向量检索（Retriever 已算好 embedding 时用，省一次调用）。"""
        limit = _coerce_limit(n)
        if limit is None:
            return []
        vec = _validate_vector(vector)
        if vec is None:
            return []
        await self._ensure_collection()
        response = await self._get_client().query_points(
            collection_name=self._collection,
            query=vec,
            query_filter=_tenant_filter(tenant_id),
            limit=limit,
            with_payload=True,
            with_vectors=False,
        )
        points = getattr(response, "points", response) or []
        results = []
        for point in points:
            payload = getattr(point, "payload", None) or {}
            score = getattr(point, "score", None)
            if score is None:
                continue
            results.append({
                "id": str(payload.get("doc_id", getattr(point, "id", ""))),
                "score": round(float(score), 4),
                "text": payload.get("text", ""),
                "content_version": int(payload.get("content_version", 0)),
            })
        return results

    # ── 写入 / 生命周期 ──

    async def add(self, tenant_id, ids, documents, metadatas=None, embeddings=None, answer_cache=None):
        await self._ensure_collection()
        if embeddings is None:
            raise ValueError("Qdrant 写入必须提供 embeddings：文本向量库里没有向量就无法检索")
        if len(embeddings) != len(ids) or len(documents) != len(ids):
            raise ValueError(
                f"ids/documents/embeddings 长度不一致：{len(ids)}/{len(documents)}/{len(embeddings)}"
            )
        metadata_list = metadatas or [{}] * len(ids)
        from qdrant_client.http import models as qm
        points = []
        for i, doc_id in enumerate(ids):
            vec = _validate_vector(embeddings[i])
            if vec is None:
                raise ValueError(f"第 {i} 条 embedding 非法（空 / NaN / 非数值），doc_id={doc_id}")
            meta = metadata_list[i] or {}
            points.append(qm.PointStruct(
                id=_point_id(tenant_id, doc_id),
                vector=vec,
                payload={
                    "tenant_id": tenant_id,
                    "doc_id": doc_id,
                    "text": documents[i],
                    "metadata": meta,
                    "archived": False,
                    "expiry_ts": _expiry_ts(meta),
                        "content_version": _content_version(documents[i]),
                },
            ))
        await self._get_client().upsert(
            collection_name=self._collection, points=points, wait=True
        )
        return list(ids)

    async def archive(self, tenant_id: str, doc_ids: list[str], archived: bool = True,
                      answer_cache=None):
        if not doc_ids:
            return
        await self._ensure_collection()
        await self._get_client().set_payload(
            collection_name=self._collection,
            payload={"archived": bool(archived)},
            points=[_point_id(tenant_id, d) for d in doc_ids],
            wait=True,
        )
        if answer_cache is not None and archived:
            await answer_cache.invalidate_sources(tenant_id, set(doc_ids))

    async def list_all(self, tenant_id: str) -> dict[str, dict]:
        """返回 {doc_id: {text, metadata, embedding, archived}}。

        embedding 恒为 None：list_all 只服务于关键词索引与生命周期判断，
        不下发 1024 维向量（约 4KB/条），避免启动流量与内存翻倍。
        """
        await self._ensure_collection()
        client = self._get_client()
        docs: dict[str, dict] = {}
        offset = None
        while True:
            points, offset = await client.scroll(
                collection_name=self._collection,
                scroll_filter=_tenant_only_filter(tenant_id),
                limit=256,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for point in points:
                payload = getattr(point, "payload", None) or {}
                doc_id = payload.get("doc_id") or str(getattr(point, "id", ""))
                docs[doc_id] = {
                    "text": payload.get("text", ""),
                    "metadata": payload.get("metadata", {}) or {},
                    "embedding": None,
                    "archived": bool(payload.get("archived", False)),
                "content_version": int(payload.get("content_version", 0)),
                }
            if offset is None:
                break
        return docs

    async def list_tenants(self) -> set[str]:
        tenant_args = getattr(self, "_list_args", [])
        return {args.tenant_id for args in tenant_args} if tenant_args else set()

    async def get_text(self, tenant_id: str, doc_ids: list[str]) -> dict[str, str]:
        wanted = [d for d in doc_ids if d]
        if not wanted:
            return {}
        await self._ensure_collection()
        client = self._get_client()
        texts: dict[str, str] = {}
        for start in range(0, len(wanted), 128):
            batch = wanted[start:start + 128]
            offset = None
            while True:
                points, offset = await client.scroll(
                    collection_name=self._collection,
                    scroll_filter=_doc_filter(tenant_id, batch),
                    limit=max(64, len(batch)),
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )
                for point in points:
                    payload = getattr(point, "payload", None) or {}
                    doc_id = payload.get("doc_id") or str(getattr(point, "id", ""))
                    texts[doc_id] = payload.get("text", "")
                if offset is None:
                    break
        return texts

    async def aclose(self):
        if self._client is not None and hasattr(self._client, "close"):
            await self._client.close()


def get_vector_store(settings, embed_model=None) -> Optional[VectorStore]:
    """工厂：Qdrant 有配置返回 QdrantVectorStore，否则返回 FakeVectorStore（开发用）。

    VECTOR_BACKEND 留空 = 自动：有 QDRANT_URL 用 qdrant，否则 fake；
    也可显式写 qdrant / fake 强制选择。
    """
    backend = (getattr(settings, "vector_backend", "") or "").strip().lower()
    url = (getattr(settings, "qdrant_url", "") or "").strip()
    if backend in ("", "auto"):
        backend = "qdrant" if url else "fake"
    if backend == "qdrant":
        if not url:
            raise ValueError("VECTOR_BACKEND=qdrant 需要配置 QDRANT_URL")
        return QdrantVectorStore(
            url,
            api_key=getattr(settings, "qdrant_api_key", "") or "",
            collection=getattr(settings, "qdrant_collection", DEFAULT_COLLECTION) or DEFAULT_COLLECTION,
            vector_size=getattr(settings, "qdrant_vector_size", 1024),
            distance=getattr(settings, "qdrant_distance", "cosine"),
            timeout=getattr(settings, "qdrant_timeout_s", 5.0),
            embed_model=embed_model,
        )
    if backend == "fake":
        # 传入 embedding 客户端后，Fake 的 search() 能做真实余弦，
        # 否则本地跑起来永远只有词法兜底（分数还可能被判成低置信度）。
        return FakeVectorStore(embed_model=embed_model)
    raise ValueError(f"未知的 VECTOR_BACKEND: {backend!r}（可选 qdrant / fake）")


def _content_version(content: str) -> int:
    from content_versions import content_version
    return content_version(content)
