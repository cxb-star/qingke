import json
import os

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.auth import create_auth_token
from content_versions import content_version
from answer_cache.store import AnswerCache
from knowledge.vector_store import FakeVectorStore


class RedisLikeStore:
    def __init__(self):
        self.data = {}

    def set(self, key, value, ex=None):
        self.data[key] = value
        return True

    def get(self, key):
        return self.data.get(key)

    def delete(self, key):
        return 1 if self.data.pop(key, None) is not None else 0

    def keys(self, pattern):
        return list(self.data)


@pytest.mark.asyncio
async def test_rule_source_cache_hit_skips_llm_graph():
    from app.routes import _cache_answer_sources
    from answer_cache.store import AnswerCache

    vector_store = FakeVectorStore()

    class Retriever:
        def __init__(self):
            self.vector_store = vector_store

        async def _recall_rule(self, question, tenant_id=None):
            return [{"doc_id": "d1", "score": 1.0, "via": "rule"}]

    await vector_store.add("t1", ["d1"], ["退货政策"], [{"keyword": "退货"}], [[0.1]])
    redis = RedisLikeStore()
    await AnswerCache(redis).set("t1", "退货", "缓存 [来源1]", 1.0, ["d1"], {"d1": content_version("退货政策")})
    cache = AnswerCache(redis)
    sources, refs, versions = await _cache_answer_sources(Retriever(), "t1", "退货")
    entry = await cache.get("t1", "退货", [d["doc_id"] for d in sources], versions)
    assert entry is not None
    assert entry.answer == "缓存 [来源1]"


@pytest.mark.asyncio
async def test_chat_and_sse_share_answer_cache(monkeypatch):
    calls = []
    import fakeredis.aioredis
    monkeypatch.setattr(main, "build_embedding", lambda: None)
    main.settings.auth_secret = "cache-contract-secret"
    main.settings.langfuse_public_key = ""
    main.settings.langfuse_secret_key = ""
    vector_store = FakeVectorStore()
    await vector_store.add("tenant-cache", ["d1"], ["退货政策"], [{"keyword": "退货"}], [[0.1]])
    monkeypatch.setattr(main, "get_vector_store", lambda settings, embed_model=None: vector_store)

    class StubLLM:
        async def ainvoke(self, prompt):
            calls.append(prompt)
            return "退货已处理 [来源1]"

        async def aclose(self):
            return None

    async def _fake_build_rule_index(vector_store, tenant_id="default", tenants=None):
        return {"tenant-cache:退货": ["d1"]}

    monkeypatch.setattr(main, "_build_rule_index", _fake_build_rule_index)

    with TestClient(main.app) as client:
        monkeypatch.setattr(os, "environ", dict(os.environ, PYTEST_CURRENT_TEST="1"))
        main.app.state.llm = StubLLM()
        main.app.state.redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        main.app.state.answer_cache = AnswerCache(main.app.state.redis)
        main.app.state.session_store.r = main.app.state.redis
        main.app.state.ticket_store.r = main.app.state.redis
        main.app.state.audit_log.r = main.app.state.redis
        main.app.state.rate_limiter.r = main.app.state.redis
        token = create_auth_token("cache-contract-secret", "tenant-cache")
        headers = {"Authorization": f"Bearer {token}"}
        body = {"user_id": "u1", "session_id": "s1", "question": "退货"}

        first = client.post("/chat", headers=headers, json=body)
        assert first.status_code == 200
        assert first.json()["answer"] == "退货已处理 [来源1]"

        sse = client.post("/chat/sse", headers=headers, json=body)
        assert sse.status_code == 200
        frames = [json.loads(line[6:]) for line in sse.text.splitlines() if line.startswith("data: ")]
        assert "".join(frame["chunk"] for frame in frames[:-1]) == "退货已处理 [来源1]"
        assert frames[-1]["done"] is True

        second = client.post("/chat", headers=headers, json=body)
        assert second.status_code == 200
        assert second.json()["answer"] == "退货已处理 [来源1]"
        assert len(calls) == 1
