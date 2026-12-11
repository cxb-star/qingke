"""SessionStore 多轮历史：append_turn / get_history 往返 + 裁剪 + TTL。"""
import fakeredis.aioredis
import pytest

from storage.session import SessionStore


@pytest.mark.asyncio
async def test_append_and_get_history_roundtrip():
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    store = SessionStore(r, history_limit=5)
    await store.append_turn("t1", "s1", "Q1", "A1")
    await store.append_turn("t1", "s1", "Q2", "A2")
    hist = await store.get_history("t1", "s1")
    assert [h["q"] for h in hist] == ["Q1", "Q2"]
    assert hist[0]["a"] == "A1"
    await r.aclose()


@pytest.mark.asyncio
async def test_history_trimmed_to_limit():
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    store = SessionStore(r, history_limit=3)
    for i in range(6):
        await store.append_turn("t1", "s1", f"Q{i}", f"A{i}")
    hist = await store.get_history("t1", "s1")
    assert len(hist) == 3
    assert [h["q"] for h in hist] == ["Q3", "Q4", "Q5"]
    await r.aclose()


@pytest.mark.asyncio
async def test_history_isolated_by_tenant_and_session():
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    store = SessionStore(r)
    await store.append_turn("t1", "s1", "Q1", "A1")
    await store.append_turn("t2", "s1", "Q-other", "A-other")
    await store.append_turn("t1", "s2", "Q-s2", "A-s2")
    h1 = await store.get_history("t1", "s1")
    assert [x["q"] for x in h1] == ["Q1"]
    await r.aclose()


@pytest.mark.asyncio
async def test_history_ttl_set():
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    store = SessionStore(r, ttl_days=7)
    await store.append_turn("t1", "s1", "Q", "A")
    ttl = await r.ttl("tenant:t1:session:s1:history")
    assert ttl > 7 * 86400 - 60
    await r.aclose()
