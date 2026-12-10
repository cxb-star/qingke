"""压测核心：计时采集 + 分位数计算 + 报告构建（纯逻辑，可单测，无需起服务）。"""
import statistics
import time
from dataclasses import dataclass, field


@dataclass
class RunStats:
    """单次压测运行（一个端点）的统计结果。"""
    endpoint: str
    total: int = 0
    ok: int = 0
    failed: int = 0
    errors: dict = field(default_factory=dict)   # {reason: count}
    latencies_ms: list = field(default_factory=list)  # 每个成功请求的耗时
    start_ts: float = 0.0
    end_ts: float = 0.0

    def record(self, ok: bool, latency_ms: float, error: str | None = None):
        if ok:
            self.ok += 1
            self.latencies_ms.append(latency_ms)
        else:
            self.failed += 1
            self.errors[error or "unknown"] = self.errors.get(error or "unknown", 0) + 1
        self.total += 1

    @property
    def duration_s(self) -> float:
        return max(self.end_ts - self.start_ts, 1e-9)

    @property
    def qps(self) -> float:
        return self.total / self.duration_s


def percentile(sorted_vals: list, p: float) -> float | None:
    """线性插值分位数（p in [0,100]）。sorted_vals 必须是升序。"""
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    rank = (p / 100.0) * (len(sorted_vals) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = rank - lo
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


def build_report(stats_list: list[RunStats], concurrency: int, duration_target_s: float) -> str:
    """把多个端点的 RunStats 渲染成人类可读基线报告文本。"""
    lines = []
    lines.append("=== 倾客 · 性能/并发压测基线（第七批）===")
    lines.append(f"并发数: {concurrency}   目标时长: {duration_target_s}s")
    lines.append("")
    for s in stats_list:
        lat = sorted(s.latencies_ms)
        p50 = percentile(lat, 50)
        p95 = percentile(lat, 95)
        p99 = percentile(lat, 99)
        mean = statistics.fmean(s.latencies_ms) if s.latencies_ms else 0.0
        err_rate = (s.failed / s.total * 100.0) if s.total else 0.0
        lines.append(f"-- {s.endpoint} --")
        lines.append(f"  请求数: {s.total}   成功: {s.ok}   失败: {s.failed}   错误率: {err_rate:.2f}%")
        lines.append(f"  QPS: {s.qps:.1f}")
        lines.append(f"  延迟 ms: mean={mean:.1f} P50={p50:.1f} P95={p95:.1f} P99={p99:.1f}")
        if s.errors:
            lines.append(f"  错误分布: {s.errors}")
        lines.append("")
    lines.append("（错误率 > 0 需结合限流配置解读：Redis 令牌桶 capacity=10/refill=2s）")
    return "\n".join(lines)
