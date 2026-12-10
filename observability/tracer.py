"""全链路 Trace：Langfuse 上报。

Langfuse 4.x 用的是 OpenTelemetry 观测模型：创建 trace 不再有 ``langfuse.trace()``，
而是用 ``start_observation(..., trace_context={"trace_id": ...})`` 创建 span，
同一 trace_id 下的 span 自动归入同一条 trace（详见 4.x SDK client.py）。
"""
from uuid import uuid4
import time


def _trace_context(trace_id: str) -> dict:
    """Langfuse 4.x 要求 trace_id 是 32 位小写十六进制；本项目 trace_id 是 uuid4。"""
    return {"trace_id": trace_id.replace("-", "").lower()}


class Trace:
    """单个请求的 trace 容器。"""
    def __init__(self, user_id: str, tenant_id: str):
        self.trace_id = str(uuid4())
        self.user_id = user_id
        self.tenant_id = tenant_id
        self.nodes: list[dict] = []
        self._t0 = time.monotonic()

    def record(self, node_name: str, tier: str, input_: dict, output: dict,
               status: str = "success"):
        self.nodes.append({
            "trace_id": self.trace_id, "node": node_name, "tier": tier,
            "input": input_, "output": output, "status": status,
            "latency_ms": int((time.monotonic() - self._t0) * 1000),
        })

    def report(self, langfuse=None):
        """把每个节点作为一条 span 上报到 Langfuse 4.x 客户端。

        langfuse 为 None 时不做任何事（与旧行为一致：未配置可观测性不影响主链路）。
        """
        if langfuse is None:
            return self

        trace_context = _trace_context(self.trace_id)
        for node in self.nodes:
            span = langfuse.start_observation(
                trace_context=trace_context,
                name=node["node"],
                as_type="span",
                input=node.get("input"),
                output=node.get("output"),
                metadata={
                    "tenant_id": self.tenant_id,
                    "user_id": self.user_id,
                    "tier": node.get("tier"),
                    "status": node.get("status"),
                    "latency_ms": node.get("latency_ms"),
                },
            )
            span.end()
        return self
