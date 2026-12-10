"""熔断器：LLM / Retriever 下游故障时自动断，防雪崩。"""
import time, enum


class State(enum.Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """
    参数：
      failure_threshold  连续失败 N 次后打开
      recovery_timeout   打开后等 M 秒再试
    """
    def __init__(self, failure_threshold: int = 3, recovery_timeout: float = 30.0):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self._state = State.CLOSED
        self._failures = 0
        self._last_open = 0.0

    @property
    def is_open(self) -> bool:
        if self._state == State.CLOSED:
            return False
        if time.time() - self._last_open > self.recovery_timeout:
            self._state = State.HALF_OPEN
            return False
        return True

    def record_success(self):
        self._state = State.CLOSED
        self._failures = 0

    def record_failure(self):
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._state = State.OPEN
            self._last_open = time.time()
