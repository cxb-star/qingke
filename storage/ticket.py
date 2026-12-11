"""工单：Redis Hash ticket:{no} + List tickets:open。
兼容 redis.asyncio 和 redis 同步客户端（duck typing）。"""
import json
import time
import redis.asyncio as aioredis
import uuid


class TicketStore:
    def __init__(self, r):
        self.r = r

    def _key(self, tenant_id: str, no: str) -> str:
        return f"tenant:{tenant_id}:ticket:{no}"

    def _list_key(self, tenant_id: str) -> str:
        return f"tenant:{tenant_id}:tickets:open"

    def _history_key(self, tenant_id: str, no: str) -> str:
        return f"tenant:{tenant_id}:ticket:{no}:history"

    async def _hset_all(self, key: str, mapping: dict):
        for k, v in mapping.items():
            res = self.r.hset(key, k, v)
            if hasattr(res, "__await__"):
                await res

    async def create(self, tenant_id: str, user_id: str, question: str,
                    team: str = "general", priority: str = "normal",
                    context: dict | None = None) -> str:
        no = f"T-{uuid.uuid4().hex[:8].upper()}"
        now = int(time.time())
        await self._hset_all(self._key(tenant_id, no), {
            "no": no, "user_id": user_id, "question": question,
            "team": team, "priority": priority, "status": "open",
            "context": str(context or {}),
            "created_at": str(now), "updated_at": str(now),
        })
        await self._append_history(tenant_id, no, "open", at=now)
        res = self.r.lpush(self._list_key(tenant_id), no)
        if hasattr(res, "__await__"):
            await res
        return no

    async def _append_history(self, tenant_id: str, no: str, status: str, at: int | None = None):
        line = json.dumps({"status": status, "at": int(at or time.time())}, ensure_ascii=False)
        res = self.r.rpush(self._history_key(tenant_id, no), line)
        if hasattr(res, "__await__"):
            await res

    async def history(self, tenant_id: str, no: str) -> list[dict]:
        """工单状态流转历史（旧→新），供管理面板时间线展示。"""
        res = self.r.lrange(self._history_key(tenant_id, no), 0, -1)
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

    async def list_open(self, tenant_id: str) -> list[str]:
        open_tickets = []
        if hasattr(self.r, "scan_iter"):
            async for item in self.r.scan_iter(match=self._key(tenant_id, "*")):
                if isinstance(item, bytes):
                    item = item.decode()
                open_tickets.append(item)
        await self._repair_open_queue(tenant_id, open_tickets)
        res = self.r.lrange(self._list_key(tenant_id), 0, -1)
        if hasattr(res, "__await__"):
            res = await res
        return [_decode(item) for item in res]

    async def _repair_open_queue(self, tenant_id: str, ticket_ids: list[str]) -> None:
        queued = set(ticket_ids)
        for no in ticket_ids:
            data = self.r.hgetall(self._key(tenant_id, no))
            if hasattr(data, "__await__"):
                data = await data
            if data and _decode(data.get("status", "")) != "open":
                queued.discard(no)
        res = self.r.lrange(self._list_key(tenant_id), 0, -1)
        if hasattr(res, "__await__"):
            res = await res
        current = {_decode(item) for item in res or []}
        missing = queued - current
        if missing:
            for no in sorted(missing):
                lres = self.r.lpush(self._list_key(tenant_id), no)
                if hasattr(lres, "__await__"):
                    await lres

    async def get(self, tenant_id: str, no: str) -> dict | None:
        data = self.r.hgetall(self._key(tenant_id, no))
        if hasattr(data, "__await__"):
            data = await data
        return {_decode(k): _decode(v) for k, v in data.items()} if data else None

    async def transition(self, tenant_id: str, no: str, status: str) -> str:
        if status not in ("dispatched", "resolved", "closed"):
            raise ValueError(f"invalid ticket status: {status}")
        data = self.r.hgetall(self._key(tenant_id, no))
        if hasattr(data, "__await__"):
            data = await data
        if not data:
            raise LookupError("ticket not found")
        current = _decode(data.get("status", "")) if not isinstance(data, dict) else _decode(data.get("status", ""))
        order = ["open", "dispatched", "resolved", "closed"]
        if current not in order or order.index(status) != order.index(current) + 1:
            raise ValueError(f"invalid transition: {current} -> {status}")
        now = int(time.time())
        await self._hset_all(self._key(tenant_id, no), {
            "status": status, "updated_at": str(now)})
        await self._append_history(tenant_id, no, status, at=now)
        if status != "open":
            lr = self.r.lrem(self._list_key(tenant_id), 0, no)
            if hasattr(lr, "__await__"):
                await lr
        return status


def _decode(value):
    return value.decode() if isinstance(value, bytes) else value
