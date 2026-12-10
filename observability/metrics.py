"""Prometheus 指标：QPS / 错误率 / 延迟P99 / 缓存命中率 / 转人工率。"""
from prometheus_client import Counter, Histogram, Gauge, start_http_server

# 核心指标
REQUEST_COUNT = Counter("qingke_requests_total", "Total requests", ["tenant", "tier"])
ERROR_COUNT = Counter("qingke_errors_total", "Total errors", ["tenant", "node"])
LATENCY = Histogram("qingke_node_latency_ms", "Node latency (ms)", ["tenant", "node"],
                     buckets=[1, 10, 50, 100, 500, 1000, 3000])
HUMAN_HANDOFF = Counter("qingke_human_handoff_total", "转人工次数", ["tenant"])
CACHE_HITS = Counter("qingke_cache_hits_total", "热点缓存命中", ["tenant"])
CACHE_MISSES = Counter("qingke_cache_misses_total", "热点缓存未命中", ["tenant"])
ACTIVE_SESSIONS = Gauge("qingke_active_sessions", "活跃会话数", ["tenant"])

LLM_CALLS = Counter("qingke_llm_calls_total", "LLM 调用次数", ["tenant"])
LLM_TOKENS = Counter("qingke_llm_tokens_total", "LLM token 用量", ["tenant", "type"])


def start_metrics(port: int = 9090):
    """在独立线程启动 Prometheus HTTP 采集端点。"""
    return start_http_server(port)


