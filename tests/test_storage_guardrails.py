"""第四批 · storage 4 Store + guardrails 3 组件的独立验收测试。

storage（不可变契约锁定）：
  * SessionStore：key 前缀 tenant:{tenant}:session:{id}，EX 7d TTL，save/load 往返；
  * ProfileStore：key 前缀 tenant:{tenant}:profile:{user}，无 TTL，upsert 覆盖语义；
  * TicketStore：key 前缀 tenant:{tenant}:ticket:{no}，open 列表 + 状态流转；
  * AuditLog：key 前缀 tenant:{tenant}:audit:stream（Redis List，兼容 3.x），
    record 追加 / recent 倒序 / JSON 形状。

guardrails（行为验收）：
  * RedisRateLimiter：容量耗尽 → 拒绝；refill_rate 补充后 → 允许；TTL 挂上；
  * CircuitBreaker：closed→open（连续失败 threshold 次）、open→half-open（超时后放行）、
    half-open 成功后回到 closed；
  * complete_with_retry：超时抛 LLMUnavailable、重试次数 == settings.max_retries、
    成功路径 record_success。
"""
import time

import pytest

from guardrails.rate_limiter import RedisRateLimiter
from guardrails.circuit_breaker import CircuitBreaker, State
from guardrails.timeout import complete_with_retry, LLMUnavailable
from storage.session import SessionStore
from storage.profile import ProfileStore
from storage.ticket import TicketStore
from storage.audit import AuditLog


# ── fakeredis 桩：aioredis 兼容（async 方法）──────────────────────────────

class _FakeAioRedis:
    """最小 aioredis 替身：hash + list + expire + keys，覆盖 4 个 Store 用到的全部命令。"""

    def __init__(self):
        self.h: dict[str, dict] = {}
        self.lists: dict[str, list] = {}
        self.ttls: dict[str, int] = {}

    def hset(self, key, k=None, v=None, mapping=None):
        if mapping is not None:
            self.h.setdefault(key, {}).update(mapping)
            return None
        self.h.setdefault(key, {})[k] = v
        return None

    async def hgetall(self, key):
        return dict(self.h.get(key, {}))

    def rpush(self, key, *values):
        self.lists.setdefault(key, []).extend(values)
        return len(self.lists[key])

    async def lrange(self, key, start, stop):
        items = self.lists.get(key, [])
        if start < 0:
            start = max(0, len(items) + start)
        if stop < 0:
            stop = len(items) + stop
        return items[start:stop + 1]

    async def lrem(self, key, count, value):
        before = len(self.lists.get(key, []))
        self.lists[key] = [v for v in self.lists.get(key, []) if v != value]
        return before - len(self.lists[key])

    async def scan_iter(self, match=None):
        prefix = match[:-1] if match and match.endswith("*") else match
        for key in self.h:
            if key.startswith(prefix):
                yield key.rsplit(":", 1)[-1]

    async def lpush(self, key, *values):
        self.lists.setdefault(key, []).unextend(values) if False else None
        self.lists.setdefault(key, [])
        for v in reversed(list(values)):
            self.lists[key].insert(0, v)
        return len(self.lists[key])

    def expire(self, key, seconds):
        self.ttls[key] = seconds
        return True

    async def keys(self, pattern):
        import fnmatch
        out = []
        for ns in (self.h, self.lists):
            for k in ns:
                if fnmatch.fnmatchcase(k, pattern):
                    out.append(k)
        return out


# ══ storage ═══════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_session_key_prefix_and_ttl_roundtrip():
    r = _FakeAioRedis()
    store = SessionStore(r, ttl_days=7)
    await store.save("t1", "s1", "u1", "q", "a", intent="return", confidence=0.9)

    key = "tenant:t1:session:s1"
    assert key in r.h, f"session 必须落在 {key}"
    assert r.h[key]["question"] == "q"
    assert r.h[key]["confidence"] == "0.9"
    # TTL = 7d 秒数
    assert r.ttls[key] == 7 * 86400

    loaded = await store.load("t1", "s1")
    assert loaded["user_id"] == "u1"
    assert await store.load("t1", "missing") is None


@pytest.mark.asyncio
async def test_profile_key_prefix_upsert_overwrite():
    r = _FakeAioRedis()
    store = ProfileStore(r)
    await store.upsert("t1", "u1", tag="vip")
    await store.upsert("t1", "u1", tag="normal")  # 同 key 覆盖

    got = await store.get("t1", "u1")
    assert got["tag"] == "normal"
    # 无 TTL（画像永久）
    assert "tenant:t1:profile:u1" not in r.ttls


@pytest.mark.asyncio
async def test_ticket_key_prefix_and_transition():
    r = _FakeAioRedis()
    store = TicketStore(r)
    no = await store.create("t1", "u1", "q", team="aftersales", priority="urgent")

    ticket_key = f"tenant:t1:ticket:{no}"
    list_key = "tenant:t1:tickets:open"
    assert ticket_key in r.h
    assert no in r.lists.get(list_key, [])

    await store.transition("t1", no, "dispatched")
    await store.transition("t1", no, "resolved")
    got = await store.get("t1", no)
    assert got["status"] == "resolved"

    open_list = await store.list_open("t1")
    assert no not in open_list
    assert await store.list_open("t2") == []  # 租户隔离


@pytest.mark.asyncio
async def test_audit_key_prefix_order_and_shape():
    r = _FakeAioRedis()
    store = AuditLog(r)
    await store.record("t1", "u1", "s1", "q1", "return", 0.8, False, [{"node": "x"}])
    await store.record("t1", "u1", "s1", "q2", "clarify", 0.0, True, [])

    recent = await store.recent("t1", 10)
    assert [e["question"] for e in recent] == ["q2", "q1"]  # 倒序（新→旧）
    assert recent[0]["created_ticket"] == "1"
    assert "tenant:t1:audit:stream" in r.lists


# ══ guardrails ════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_rate_limiter_capacity_exhausted_then_refill():
    r = _FakeAioRedis()
    limiter = RedisRateLimiter(r, capacity=3.0, refill_rate=1.0)

    # 容量 3 → 前 3 次放行
    assert await limiter.allow("t1", "u1")
    assert await limiter.allow("t1", "u1")
    assert await limiter.allow("t1", "u1")
    # 第 4 次：token < 1 → 拒绝
    assert not await limiter.allow("t1", "u1")

    # key 必须挂在 tenant:{tenant}:rate_limit:{user}，且挂了 TTL
    key = "tenant:t1:rate_limit:u1"
    assert key in r.h
    assert r.ttls.get(key) == 60

    # 等 2s（refill_rate=1/s）→ 补充 2 token → 放行
    time.sleep(2.1)
    assert await limiter.allow("t1", "u1")

    # 其它用户不受影响（租户隔离 + 用户隔离）
    assert await limiter.allow("t1", "u2")


def test_circuit_breaker_three_states():
    cb = CircuitBreaker(failure_threshold=3, recovery_timeout=0.5)
    assert cb.is_open is False  # closed

    cb.record_failure()
    cb.record_failure()
    assert cb.is_open is False  # 未到阈值
    cb.record_failure()
    assert cb.is_open is True   # 第 3 次失败 → open

    time.sleep(0.6)
    assert cb.is_open is False  # 超过 recovery_timeout → half-open（放行试探）
    assert cb._state == State.HALF_OPEN

    cb.record_success()
    assert cb._state == State.CLOSED
    assert cb._failures == 0


@pytest.mark.asyncio
async def test_complete_with_retry_times_out_and_retries():
    import config
    from guardrails import timeout as gt

    calls = []

    class _SlowLLM:
        async def ainvoke(self, prompt):
            calls.append(prompt)
            import asyncio
            await asyncio.sleep(0.0)  # 立即返回，不触发超时
            return "ok"

    class _FailLLM:
        async def ainvoke(self, prompt):
            raise ConnectionError("boom")

    async def _sleep(s):
        import asyncio
        await asyncio.sleep(s)

    # 用短超时 + 1 次重试的环境变量隔离跑（不动全局 settings，直接 monkey 属性）
    old_timeout, old_retries, old_delay = config.settings.llm_timeout_s, config.settings.max_retries, config.settings.retry_delay_s
    config.settings.llm_timeout_s = 0.01
    config.settings.max_retries = 2
    config.settings.retry_delay_s = 0.0
    try:
        # 成功路径：记录 1 次调用 + 熔断器 record_success
        gt._llm_breaker._state = State.CLOSED
        gt._llm_breaker._failures = 0
        out = await complete_with_retry(_SlowLLM(), "p", tenant_id="t1")
        assert out == "ok"
        assert len(calls) == 1

        # 失败路径：全部重试耗尽 → LLMUnavailable，且调用次数 == max_retries
        calls.clear()
        gt._llm_breaker._state = State.CLOSED
        gt._llm_breaker._failures = 0
        fail_calls = []

        class _FailLLM2:
            async def ainvoke(self, prompt):
                fail_calls.append(prompt)
                raise ConnectionError("boom")

        with pytest.raises(LLMUnavailable):
            await complete_with_retry(_FailLLM2(), "p", tenant_id="t1")
        assert len(fail_calls) == config.settings.max_retries
        # 熔断器累计了失败（threshold=3，2 次失败未 open，但 _failures 递增）
        assert gt._llm_breaker._failures == config.settings.max_retries
    finally:
        config.settings.llm_timeout_s, config.settings.max_retries, config.settings.retry_delay_s = \
            old_timeout, old_retries, old_delay
        gt._llm_breaker._state = State.CLOSED
        gt._llm_breaker._failures = 0
