"""性能/并发压测（第七批）。

打 /chat 与 /chat/sse 两个端点，输出 QPS / P50 / P95 / P99 / 错误率 基线。
零新增第三方依赖：用标准库 threading + urllib，打真实 uvicorn 进程。
"""
