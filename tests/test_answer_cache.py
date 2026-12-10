import json

import pytest

from answer_cache.store import AnswerCache, CacheEntry, normalize_question, question_cache_key


class FakeRedis:
    def __init__(self):
        self.data = {}
        self.expires = {}

    def set(self, key, value, ex=None):
        self.data[key] = value
        if ex:
            self.expires[key] = ex
        return True

    def get(self, key):
        return self.data.get(key)

    def delete(self, key):
        return 1 if self.data.pop(key, None) else 0

    def keys(self, pattern):
        return list(self.data)


@pytest.mark.asyncio
async def test_normalize_question_and_stable_key():
    assert normalize_question("  退货   政策  ") == "退货 政策"
    assert question_cache_key("t1", "退货 政策") == question_cache_key("t1", "  退货   政策 ")
    assert question_cache_key("t1", "退货") != question_cache_key("t2", "退货")


@pytest.mark.asyncio
async def test_cache_hit_skips_source_version_mismatch_and_tenant_isolation():
    redis = FakeRedis()
    cache = AnswerCache(redis)
    await cache.set("t1", "退货", "答案", 0.8, ["d1"], {"d1": 2})

    hit = await cache.get("t1", "退货", ["d1"], {"d1": 2})
    assert hit.answer == "答案"

    mismatch = await cache.get("t1", "退货", ["d1"], {"d1": 3})
    assert mismatch is None

    other_tenant = await cache.get("t2", "退货", ["d1"], {"d1": 2})
    assert other_tenant is None


@pytest.mark.asyncio
async def test_invalidate_only_affected_source_entries():
    redis = FakeRedis()
    cache = AnswerCache(redis)
    await cache.set("t1", "问题一", "答案一", 0.8, ["d1"], {"d1": 1})
    await cache.set("t1", "问题二", "答案二", 0.8, ["d2"], {"d2": 1})

    removed = await cache.invalidate_sources("t1", {"d1"})

    assert removed == 1
    assert await cache.get("t1", "问题二", ["d2"], {"d2": 1}) is not None
    assert await cache.get("t1", "问题一", ["d1"], {"d1": 1}) is None
