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
        """该租户的 open 工单号（按入队顺序，新→旧）。

        注意：SCAN 的 ``tenant:{tid}:ticket:*`` 会同时命中 ``...:T-X`` 与其
        ``...:T-X:history`` 子键，必须区分 hash 主键与历史子键，并且对外只回
        短工单号（``T-X``），绝不能把完整 Redis key 漏给调用方。
        """
        prefix = self._key(tenant_id, "")
        open_ids: list[str] = []
        if hasattr(self.r, "scan_iter"):
            async for item in self.r.scan_iter(match=prefix + "*"):
                no = _short_id(_decode(item), prefix)
                if not no or ":" in no:
                    continue
                data = self.r.hgetall(self._key(tenant_id, no))
                if hasattr(data, "__await__"):
                    data = await data
                if data and _decode(data.get("status", "")) == "open":
                    open_ids.append(no)

        known = set(open_ids)
        res = self.r.lrange(self._list_key(tenant_id), 0, -1)
        if hasattr(res, "__await__"):
            res = await res
        queued = [_decode(item) for item in res or []]

        # 队列里保留仍为 open 的项（维持入队顺序），清掉已流转的陈旧项
        ordered = [no for no in queued if no in known]
        seen = set(ordered)
        for no in queued:
            if no not in known:
                lr = self.r.lrem(self._list_key(tenant_id), 0, no)
                if hasattr(lr, "__await__"):
                    await lr
        # 补回扫描到但队列缺失的 open 工单（自愈；lpush 保持与新建一致的新→旧）
        for no in sorted(known - seen):
            lres = self.r.lpush(self._list_key(tenant_id), no)
            if hasattr(lres, "__await__"):
                await lres
            ordered.insert(0, no)
        return ordered

    async def get(self, tenant_id: str, no: str) -> dict | None:
        data = self.r.hgetall(self._key(tenant_id, no))
        if hasattr(data, "__await__"):
            data = await data
        return {_decode(k): _decode(v) for k, v in data.items()} if data else None

    async def list_ids(self, tenant_id: str) -> list[str]:
        """该租户全部工单号（不区分状态）。SCAN 会同时命中 ``:history`` 子键，需过滤。"""
        ids: list[str] = []
        prefix = self._key(tenant_id, "")
        if hasattr(self.r, "scan_iter"):
            async for item in self.r.scan_iter(match=prefix + "*"):
                no = _short_id(_decode(item), prefix)
                if no and ":" not in no and no not in ids:
                    ids.append(no)
        return ids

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


def _short_id(key: str, prefix: str) -> str:
    """从 SCAN 结果里取短工单号；兼容完整 key 与本项目测试 FakeRedis 的短名。

    完整 key：``tenant:{tid}:ticket:T-X`` / ``...:T-X:history``；
    短名：``T-X:history`` / ``T-X``。``:history`` 子键一律不是工单主键。
    """
    tail = key[len(prefix):] if key.startswith(prefix) else key
    if tail.endswith(":history"):
        return ""
    return tail
