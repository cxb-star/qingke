=== 倾客 · 性能/并发压测基线（第七批）===
并发数: 10   目标时长: 12.0s

-- /chat --
  请求数: 2046   成功: 2046   失败: 0   错误率: 0.00%
  QPS: 73.3
  延迟 ms: mean=130.5 P50=1.7 P95=14.6 P99=662.3

-- /chat/sse --
  请求数: 9655   成功: 9655   失败: 0   错误率: 0.00%
  QPS: 804.2
  延迟 ms: mean=12.4 P50=10.6 P95=22.3 P99=48.0

（错误率 > 0 需结合限流配置解读：Redis 令牌桶 capacity=10/refill=2s）
## 如何复现（第七批压测基线）

```bash
# 终端 1：起本地压测宿主（fake 向量 + 桩 LLM + HMAC 鉴权，全内存，跑完即弃）
python -m loadtest.host

# 终端 2：用 host 打印的 token 打 10 并发 / 12s
python -m loadtest.drive --base-url http://127.0.0.1:8765 \
    --concurrency 10 --duration 12 \
    --token <host 打印的 token> \
    --endpoints chat,chat/sse --out docs/loadtest_baseline.md
```

## 数字解读

* **`/chat` QPS≈73、P99≈660ms**：吞吐被 Redis 令牌桶卡住 —— 单 user 容量 `capacity=10 / refill=2/s`，
  持续 10 并发会打满桶，超出部分被限流（这是既有行为，不是回归）。
* **`/chat/sse` QPS≈804、P99≈48ms**：SSE 走 streaming 帧，单请求开销小，吞吐高。
* **0 错误率**：修复限流桶并发竞态（`KeyError: last_refill` → 500）后，基线干净。

> 本基线为「相对量级」参考（fake LLM/向量）。生产 SLA 需把 host 换成真实
> LLM + Qdrant + Redis 重打，`/chat` 的 QPS/P99 会被真实 LLM 延迟主导。
