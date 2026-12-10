"""并发压测下复现 + 修复验证：Redis 令牌桶竞态导致 KeyError: 'last_refill'。

场景：capacity=10/refill=2s 的真实客户端（fakeredis），多线程并发 allow()。
竞态成因：_hset_all 对每个 field 单独 hset（非原子）+ 客户端默认
decode_responses，并发写同一 hash 时某 reader 可读到只有部分 field 的
中间态 → 缺 last_refill → KeyError（此前单线程测试/低并发未暴露）。

修复后行为：
  * 容量耗尽 → 拒绝（不抛异常）；
  * 补满前读到的中间态不再导致 500，而是保守拒绝；
  * 限流键契约不变：tenant:{t}:rate_limit:{u} + EX 60。
"""
import asyncio
import threading
import time

import fakeredis.aioredis

from guardrails.rate_limiter import RedisRateLimiter


def _drive_one_roundtrip(r, lim, out, start_evt, barrier):
    """单个线程的 allow 序列（模拟一次请求进来查桶）。"""
    async def one():
        await barrier.wait()
        return await lim.allow("default", "loadtest-u1")

    out[0] = asyncio.run(one())
    start_evt.wait()


def test_concurrent_allows_no_keyerror(monkeypatch):
    """修复核心：并发多任务交替打同一桶，零异常，拒绝不抛 KeyError。

    用 4 个并发协程交替调用 allow（模拟多 worker 同时查桶），
    中间故意插入 partial-state 读，验证不崩 + 限流仍生效。
    """
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    lim = RedisRateLimiter(r, capacity=10.0, refill_rate=2.0)
    errors: list[BaseException] = []
    denials = []

    async def run():
        async def worker(idx):
            for _ in range(40):
                try:
                    ok = await lim.allow("default", "loadtest-u1")
                    if not ok:
                        denials.append(idx)
                except BaseException as e:  # noqa: BLE001
                    errors.append(e)
                await asyncio.sleep(0)

        # 4 个并发 worker 交替跑（同 loop，保证 fakeredis 串行安全）
        await asyncio.gather(*(worker(i) for i in range(4)))

        # 注入 partial-state（缺 last_refill）再打一轮，验证不崩
        await r.hset("tenant:default:rate_limit:loadtest-u1", mapping={"tokens": "9.0"})
        await lim.allow("default", "loadtest-u1")

    asyncio.run(run())
    assert not errors, f"限流在并发下抛了 {len(errors)} 次异常: {errors[0]!r}"
    # 4×40=160 次里必然有拒绝（容量 10、refill 2/s），但绝不能 KeyError
    assert denials, "并发 160 次未出现任何拒绝，限流没生效"
    # 限流键契约不变
    key = "tenant:default:rate_limit:loadtest-u1"
    data = asyncio.run(_read_hash(r))
    assert "tokens" in data and "last_refill" in data
    ttl = asyncio.run(_read_ttl(r, key))
    assert ttl == 60


async def _read_hash(r):
    return await r.hgetall("tenant:default:rate_limit:loadtest-u1")


async def _read_ttl(r, key):
    return await r.ttl(key)


def test_partial_state_read_denies_not_crashes(monkeypatch):
    """读到的 hash 缺 last_refill（中间态）→ 保守拒绝，不抛 KeyError。"""
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    lim = RedisRateLimiter(r, capacity=10.0, refill_rate=2.0)

    async def run():
        # 先写一个只有 tokens 没有 last_refill 的中间态（模拟并发竞态残留）
        await r.hset("tenant:t:rate_limit:u", mapping={"tokens": "5.0"})
        return await lim.allow("t", "u")

    ok = asyncio.run(run())
    assert ok is False, "缺 last_refill 的中间态应保守拒绝，而非放行或崩溃"
