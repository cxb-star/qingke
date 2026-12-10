"""会话持久化：Redis Hash session:{id}，EX 7d。
兼容 redis.asyncio 和 redis 同步客户端（duck typing）。"""
import redis.asyncio as aioredis


class SessionStore:
    def __init__(self, r, ttl_days: int = 7):
        self.r = r
        self.ttl = ttl_days * 86400

    def _key(self, tenant_id: str, session_id: str) -> str:
        return f"tenant:{tenant_id}:session:{session_id}"

    async def _hset_all(self, key: str, mapping: dict):
        for k, v in mapping.items():
            res = self.r.hset(key, k, v)
            if hasattr(res, "__await__"):
                await res

    async def save(self, tenant_id: str, session_id: str, user_id: str,
                   question: str, answer: str, intent: str = "", confidence: float = 0.0):
        key = self._key(tenant_id, session_id)
        await self._hset_all(key, {
            "user_id": user_id, "question": question, "answer": answer,
            "intent": intent, "confidence": str(confidence),
        })
        res = self.r.expire(key, self.ttl)
        if hasattr(res, "__await__"):
            await res

    async def load(self, tenant_id: str, session_id: str) -> dict | None:
        data = self.r.hgetall(self._key(tenant_id, session_id))
        if hasattr(data, "__await__"):
            data = await data
        return {k: v for k, v in data.items()} if data else None
