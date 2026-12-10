"""压测驱动器 + CLI 入口：起真实 uvicorn → 并发打 /chat /chat/sse → 输出基线。

零第三方依赖（仅标准库）。两种运行模式：
  * 打本地 uvicorn（真实 LLM/Qdrant）：设好 .env，先 uvicorn app.main:app & 再起本脚本；
  * 单测模式：tests 用 monkeypatch 把 _post 替换成桩，只校验驱动逻辑（见 test_loadtest.py）。
"""
import argparse
import json
import threading
import time
import urllib.request
import urllib.error

from loadtest.runner import RunStats, build_report


def _do_request(endpoint: str, payload: dict, base_url: str, token: str | None,
                timeout_s: float) -> tuple[bool, float, str | None]:
    """发一个 POST，返回 (是否成功, 耗时ms, 错误原因)。"""
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{base_url}{endpoint}", data=data, headers=headers, method="POST")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = resp.read()
            dt_ms = (time.perf_counter() - t0) * 1000.0
            if endpoint == "/chat/sse":
                # SSE：最后一帧必须 done=true
                frames = [ln[len("data: "):] for ln in body.decode("utf-8").splitlines()
                          if ln.startswith("data: ")]
                if not frames:
                    return False, dt_ms, "sse: no data frames"
                last = json.loads(frames[-1])
                if not last.get("done"):
                    return False, dt_ms, "sse: missing done frame"
            return True, dt_ms, None
    except urllib.error.HTTPError as e:
        return False, (time.perf_counter() - t0) * 1000.0, f"HTTP {e.code}"
    except Exception as e:
        return False, (time.perf_counter() - t0) * 1000.0, f"{type(e).__name__}: {e}"


def run_loadtest(base_url: str, concurrency: int, duration_s: float,
                 endpoint: str, payload: dict, token: str | None,
                 timeout_s: float = 30.0) -> RunStats:
    """固定并发打指定端点，持续 duration_s，返回 RunStats。"""
    stats = RunStats(endpoint=endpoint)
    stats.start_ts = time.perf_counter()
    stop_at = stats.start_ts + duration_s

    def _worker():
        while time.perf_counter() < stop_at:
            ok, dt, err = _do_request(endpoint, payload, base_url, token, timeout_s)
            stats.record(ok, dt, err)

    threads = [threading.Thread(target=_worker) for _ in range(concurrency)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    stats.end_ts = time.perf_counter()
    return stats


def default_payload() -> dict:
    return {"user_id": "loadtest-u1", "session_id": "loadtest-s1", "question": "我要退货"}


def main():
    parser = argparse.ArgumentParser(description="倾客性能/并发压测")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--duration", type=float, default=30.0, help="单端点持续秒数")
    parser.add_argument("--token", default="", help="HMAC 凭证；留空则不带 Authorization")
    parser.add_argument("--endpoints", default="chat", help="chat,chat/sse 逗号分隔")
    parser.add_argument("--out", default="", help="可选：把报告写到该路径")
    args = parser.parse_args()

    endpoints = [e.strip() for e in args.endpoints.split(",") if e.strip()]
    token = args.token or None
    all_stats = []
    for ep in endpoints:
        path = ep if ep.startswith("/") else f"/{ep}"
        print(f"[loadtest] 打 {path} concurrency={args.concurrency} duration={args.duration}s ...")
        s = run_loadtest(args.base_url, args.concurrency, args.duration,
                         path, default_payload(), token)
        all_stats.append(s)

    report = build_report(all_stats, args.concurrency, args.duration)
    print(report)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(report + "\n")
        print(f"[loadtest] 报告已写入 {args.out}")


if __name__ == "__main__":
    main()
