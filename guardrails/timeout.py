"""超时控制 + 重试 + 熔断：LLM 3s，5次固定间隔5秒。"""
import asyncio
import httpx
from guardrails.circuit_breaker import CircuitBreaker
from observability.metrics import LLM_CALLS, LLM_TOKENS, ERROR_COUNT
from config import settings


class LLMUnavailable(Exception):
    pass


# 全局熔断器（单例，整个进程共享）
_llm_breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=30.0)


async def complete_with_retry(llm, prompt: str, tenant_id: str = "default") -> str:
    """
    熔断器打开时直接抛 LLMUnavailable，不等待。
    成功 → record_success，失败 → record_failure。
    注意：LLM_CALLS 只有 tenant 标签；错误计数用 ERROR_COUNT(tenant, node)。
    """
    if _llm_breaker.is_open:
        raise LLMUnavailable("circuit breaker open")

    for attempt in range(settings.max_retries):
        try:
            LLM_CALLS.labels(tenant=tenant_id).inc()
            result = await asyncio.wait_for(
                llm.ainvoke(prompt),
                timeout=settings.llm_timeout_s,
            )
            _llm_breaker.record_success()
            return result
        except (asyncio.TimeoutError, ConnectionError, httpx.HTTPError) as e:
            ERROR_COUNT.labels(tenant=tenant_id, node="llm").inc()
            _llm_breaker.record_failure()
            if attempt == settings.max_retries - 1:
                raise LLMUnavailable(f"all {settings.max_retries} retries failed: {e}")
            await asyncio.sleep(settings.retry_delay_s)
