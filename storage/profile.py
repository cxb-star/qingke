"""用户画像：Redis Hash profile:{user_id}，永久。
兼容 redis.asyncio 和 redis 同步客户端（duck typing）。"""
import redis.asyncio as aioredis


class ProfileStore:
    def __init__(self, r):
        self.r = r

    def _key(self, tenant_id: str, user_id: str) -> str:
        return f"tenant:{tenant_id}:profile:{user_id}"

    async def upsert(self, tenant_id: str, user_id: str, **fields):
        key = self._key(tenant_id, user_id)
        for k, v in fields.items():
            res = self.r.hset(key, k, v)
            if hasattr(res, "__await__"):
                await res

    async def get(self, tenant_id: str, user_id: str) -> dict:
        res = self.r.hgetall(self._key(tenant_id, user_id))
        if hasattr(res, "__await__"):
            res = await res
        return res
