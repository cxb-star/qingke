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
        before = len(self.lists.get(key, []))
        self.lists[key] = [x for x in self.lists.get(key, []) if x != value]
        return before - len(self.lists[key])

    def lrange(self, key, start, stop):
        items = self.lists.get(key, [])
        if stop == -1:
            return items[start:]
        return items[start:stop + 1]

    async def scan_iter(self, match=None):
        prefix = match[:-1] if match and match.endswith("*") else match
        for key in self.hashes:
            if key.startswith(prefix):
                yield key.rsplit(":", 1)[-1]


@pytest.mark.asyncio
async def test_strict_forward_transition_and_queue_removal():
    store = TicketStore(FakeRedis())
    no = await store.create("t1", "u1", "退款")
    await store.transition("t1", no, "dispatched")
    assert (await store.get("t1", no))["status"] == "dispatched"
    assert await store.list_open("t1") == []


@pytest.mark.asyncio
async def test_missing_invalid_and_backward_transitions_fail():
    store = TicketStore(FakeRedis())
    with pytest.raises(LookupError):
        await store.transition("t1", "missing", "dispatched")
    no = await store.create("t1", "u1", "退款")
    with pytest.raises(ValueError):
        await store.transition("t1", no, "invalid")
    await store.transition("t1", no, "dispatched")
    with pytest.raises(ValueError):
        await store.transition("t1", no, "open")


@pytest.mark.asyncio
async def test_tenant_isolation_returns_not_found():
    store = TicketStore(FakeRedis())
    no = await store.create("t1", "u1", "退款")
    assert await store.get("t2", no) is None
    with pytest.raises(LookupError):
        await store.transition("t2", no, "dispatched")


@pytest.mark.asyncio
async def test_list_open_repairs_missing_queue_entry():
    store = TicketStore(FakeRedis())
    no = await store.create("t1", "u1", "退款")
    store.r.lists[store._list_key("t1")] = []
    assert await store.list_open("t1") == [no]
    assert await store.list_open("t1") == [no]
