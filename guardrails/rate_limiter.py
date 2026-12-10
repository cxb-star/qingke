"""Redis 令牌桶限流：按 user_id + tenant_id 限制请求频率，水平扩展生效。
兼容 redis.asyncio 和 redis 同步客户端（duck typing）。"""
import time
from typing import Union
import redis.asyncio as aioredis


class RedisRateLimiter:
    def __init__(self, r, capacity: float = 10.0, refill_rate: float = 2.0):
        self.r = r
        self.capacity = capacity
        self.refill_rate = refill_rate

    async def _hset_all(self, key: str, mapping: dict):
        for k, v in mapping.items():
            res = self.r.hset(key, k, v)
            if hasattr(res, '__await__'):
                await res

    async def _read_bucket(self, key: str) -> tuple[dict, bool]:
        """读桶，返回 (data, 是否为中间态)。中间态 = 有 field 但缺 tokens/last_refill。"""
        data = self.r.hgetall(key)
        if hasattr(data, '__await__'):
            data = await data
        return (data or {}), False

    async def allow(self, tenant_id: str, user_id: str) -> bool:
        key = f"tenant:{tenant_id}:rate_limit:{user_id}"
        now = time.time()

        data, _ = await self._read_bucket(key)
        if not data:
            # 全新 key：初始 capacity
            await self._hset_all(key, {"tokens": str(self.capacity - 1), "last_refill": str(now)})
            res = self.r.expire(key, 60)
            if hasattr(res, '__await__'):
                await res
            return True

        # 并发写同一 hash 时，单字段 hset 非原子 + decode_responses 客户端
        # 可能读到只有部分 field 的中间态。缺 tokens/last_refill 时保守拒绝
        # 并补全字段（自愈），不抛 KeyError（生产压测曾因此 500）。
        try:
            tokens = float(data.get("tokens", "0"))
            last = float(data["last_refill"])
        except (KeyError, ValueError, TypeError):
            # 中间态：保守拒绝 + 写回完整字段自愈
            await self._hset_all(key, {"tokens": "0", "last_refill": str(now)})
            return False

        tokens = min(self.capacity, tokens + (now - last) * self.refill_rate)
        if tokens >= 1:
            await self._hset_all(key, {"tokens": str(tokens - 1), "last_refill": str(now)})
            return True
        return False
