"""会话持久化：Redis Hash session:{id}，EX 7d；多轮历史另存 List。
兼容 redis.asyncio 和 redis 同步客户端（duck typing）。"""
import json
import redis.asyncio as aioredis


class SessionStore:
    def __init__(self, r, ttl_days: int = 7, history_limit: int = 10):
        self.r = r
        self.ttl = ttl_days * 86400
        # 保留最近 N 轮问答（1 轮 = 1 条 JSON 记录），控制 prompt 体积与成本
        self.history_limit = history_limit

    def _key(self, tenant_id: str, session_id: str) -> str:
        return f"tenant:{tenant_id}:session:{session_id}"

    def _history_key(self, tenant_id: str, session_id: str) -> str:
        return f"tenant:{tenant_id}:session:{session_id}:history"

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

    async def append_turn(self, tenant_id: str, session_id: str, question: str, answer: str) -> None:
        """追加一轮问答到会话历史（List，右进；超过 history_limit 裁剪最旧的）。"""
        key = self._history_key(tenant_id, session_id)
        line = json.dumps({"q": question, "a": answer}, ensure_ascii=False)
        res = self.r.rpush(key, line)
        if hasattr(res, "__await__"):
            await res
        trim = self.r.ltrim(key, -self.history_limit, -1)
        if hasattr(trim, "__await__"):
            await trim
        exp = self.r.expire(key, self.ttl)
        if hasattr(exp, "__await__"):
            await exp

    async def get_history(self, tenant_id: str, session_id: str) -> list[dict]:
        """读取会话历史（旧→新），用于生成节点做多轮上下文。"""
        res = self.r.lrange(self._history_key(tenant_id, session_id), 0, -1)
        if hasattr(res, "__await__"):
            res = await res
        out: list[dict] = []
        for item in res or []:
            if isinstance(item, bytes):
                item = item.decode()
            try:
                out.append(json.loads(item))
            except (json.JSONDecodeError, TypeError):
                continue
        return out
