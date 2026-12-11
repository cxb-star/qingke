"""TicketStore 状态流转历史：create 记 open，每次 transition 追加一条，时间线可读。"""
import pytest

from storage.ticket import TicketStore


class FakeRedis:
    def __init__(self):
        self.hashes = {}
        self.lists = {}

    def hset(self, key, field, value):
        self.hashes.setdefault(key, {})[field] = value
        return 1

    def hgetall(self, key):
        return self.hashes.get(key, {})

    def lpush(self, key, value):
        self.lists.setdefault(key, []).insert(0, value)
        return 1

    def rpush(self, key, value):
        self.lists.setdefault(key, []).append(value)
        return 1

    def lrem(self, key, count, value):
        self.lists[key] = [x for x in self.lists.get(key, []) if x != value]
        return 0

    def lrange(self, key, start, stop):
        items = self.lists.get(key, [])
        return items[start:] if stop == -1 else items[start:stop + 1]

    async def scan_iter(self, match=None):
        prefix = match[:-1] if match and match.endswith("*") else match
        for key in self.hashes:
            if key.startswith(prefix):
                yield key.rsplit(":", 1)[-1]


@pytest.mark.asyncio
async def test_ticket_history_records_each_transition():
    store = TicketStore(FakeRedis())
    no = await store.create("t1", "u1", "退款", team="aftersales")
    await store.transition("t1", no, "dispatched")
    await store.transition("t1", no, "resolved")
    await store.transition("t1", no, "closed")

    hist = await store.history("t1", no)
    assert [h["status"] for h in hist] == ["open", "dispatched", "resolved", "closed"]
    assert all("at" in h for h in hist)


@pytest.mark.asyncio
async def test_ticket_created_and_updated_timestamps():
    store = TicketStore(FakeRedis())
    no = await store.create("t1", "u1", "退款")
    data = await store.get("t1", no)
    assert data["status"] == "open"
    assert data["created_at"].isdigit()
    await store.transition("t1", no, "dispatched")
    data2 = await store.get("t1", no)
    assert int(data2["updated_at"]) >= int(data["created_at"])


@pytest.mark.asyncio
async def test_history_isolated_across_tenants():
    store = TicketStore(FakeRedis())
    no = await store.create("t1", "u1", "退款")
    assert await store.history("t2", no) == []
