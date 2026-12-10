"""Redis hot-answer cache with normalized keys and source-scoped invalidation."""

import hashlib
import json
import unicodedata


class CacheEntry:
    def __init__(self, answer: str, confidence: float, source_ids: list[str],
                 content_versions: dict[str, int]):
        self.answer = answer
        self.confidence = confidence
        self.source_ids = source_ids
        self.content_versions = content_versions

    def matches_sources(self, source_ids: list[str],
                        content_versions: dict[str, int]) -> bool:
        return set(self.source_ids) == set(source_ids) and self.content_versions == content_versions


def normalize_question(question: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", question).split())


def question_cache_key(tenant_id: str, question: str) -> str:
    normalized = normalize_question(question)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"tenant:{tenant_id}:cache:{digest}"


class AnswerCache:
    TTL_SECONDS = 3600

    def __init__(self, redis_client, ttl_seconds: int = TTL_SECONDS):
        self._redis = redis_client
        self._ttl = ttl_seconds

    async def _call(self, method_name: str, *args, **kwargs):
        result = getattr(self._redis, method_name)(*args, **kwargs)
        if hasattr(result, "__await__"):
            return await result
        return result

    async def get(self, tenant_id: str, question: str,
                  source_ids: list[str], content_versions: dict[str, int]):
        key = question_cache_key(tenant_id, question)
        raw = await self._call("get", key)
        if not raw:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        entry = CacheEntry(**json.loads(raw))
        if entry.matches_sources(source_ids, content_versions):
            return entry
        await self._call("delete", key)
        return None

    async def store(self, tenant_id: str, question: str, answer: str, confidence: float,
                  source_ids: list[str], content_versions: dict[str, int]) -> None:
        key = question_cache_key(tenant_id, question)
        payload = CacheEntry(answer, confidence, source_ids, content_versions)
        await self._call("set", key, json.dumps(
            {
                "answer": payload.answer,
                "confidence": payload.confidence,
                "source_ids": payload.source_ids,
                "content_versions": payload.content_versions,
            },
            ensure_ascii=False,
        ), ex=self._ttl)

    async def invalidate_sources(self, tenant_id: str, source_ids: set[str]) -> int:
        prefix = f"tenant:{tenant_id}:cache:"
        keys = await self._call("keys", prefix + "*")
        if isinstance(keys, bytes):
            keys = [keys]
        removed = 0
        for key in keys:
            if isinstance(key, bytes):
                key = key.decode("utf-8")
            raw = await self._call("get", key)
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            if not raw:
                continue
            try:
                entry = CacheEntry(**json.loads(raw))
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if set(entry.source_ids) & source_ids:
                await self._call("delete", key)
                removed += 1
        return removed

    # External callers continue to use set(...); the implementation method keeps
    # a distinct name so the builtin set type remains available in annotations.
    set = store
