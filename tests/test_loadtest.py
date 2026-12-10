"""第七批压测逻辑验收：分位数计算 / SSE done 帧解析 / 驱动逻辑（无需真实服务）。"""
import json
import types

from loadtest.runner import RunStats, percentile, build_report
import loadtest.drive as drive


def test_percentile_linear_interp():
    vals = [10.0, 20.0, 30.0, 40.0]
    assert percentile(vals, 50) == 25.0
    assert percentile(vals, 0) == 10.0
    assert percentile(vals, 100) == 40.0


def test_percentile_single_and_empty():
    assert percentile([5.0], 99) == 5.0
    assert percentile([], 50) is None


def test_run_stats_record_success_and_failure():
    s = RunStats(endpoint="/chat")
    s.record(True, 100.0)
    s.record(True, 200.0)
    s.record(False, 0.0, error="HTTP 429")
    assert s.total == 3 and s.ok == 2 and s.failed == 1
    assert s.errors == {"HTTP 429": 1}
    assert s.latencies_ms == [100.0, 200.0]  # 失败不计入延迟


def test_qps_uses_duration_window():
    s = RunStats(endpoint="/chat")
    s.start_ts = 0.0
    s.end_ts = 10.0
    s.record(True, 100.0)
    s.record(True, 100.0)
    assert s.qps == 0.2


def test_sse_done_frame_parsed(monkeypatch):
    """_do_request 对 /chat/sse 校验最后一帧 done=true。"""
    def fake_req(url, **kwargs):
        class _Resp:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def read(self):
                frames = [
                    "data: " + json.dumps({"chunk": "a"}),
                    "data: " + json.dumps({"done": True}),
                ]
                return ("\n".join(frames)).encode()
        return _Resp()

    monkeypatch.setattr(drive, "urllib", types.SimpleNamespace(request=types.SimpleNamespace(Request=lambda *a, **k: None, urlopen=fake_req), error=types.SimpleNamespace))
    ok, dt, err = drive._do_request("/chat/sse", {}, "http://x", None, 5.0)
    assert ok and err is None


def test_sse_missing_done_frame_fails(monkeypatch):
    def fake_req(url, **kwargs):
        class _Resp:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def read(self):
                return ("data: " + json.dumps({"chunk": "a"})).encode()
        return _Resp()

    import urllib.error
    monkeypatch.setattr(drive, "urllib", types.SimpleNamespace(
        request=types.SimpleNamespace(Request=lambda *a, **k: None, urlopen=fake_req),
        error=urllib.error,
    ))
    ok, _, err = drive._do_request("/chat/sse", {}, "http://x", None, 5.0)
    assert not ok
    assert "done" in err


def test_http_error_recorded(monkeypatch):
    import urllib.error

    def fake_req(url, **kwargs):
        raise urllib.error.HTTPError(url, 429, "rate limited", None, None)
        return None

    monkeypatch.setattr(drive, "urllib", types.SimpleNamespace(
        request=types.SimpleNamespace(Request=lambda *a, **k: None, urlopen=fake_req),
        error=urllib.error,
    ))
    ok, _, err = drive._do_request("/chat", {}, "http://x", None, 5.0)
    assert not ok and "HTTP 429" in err


def test_build_report_contains_all_metrics():
    s = RunStats(endpoint="/chat")
    s.start_ts, s.end_ts = 0.0, 10.0
    for i in range(100):
        s.record(True, 10.0 + i * 0.01)
    report = build_report([s], concurrency=10, duration_target_s=10.0)
    for token in ("QPS", "P50", "P95", "P99", "错误率", "并发数"):
        assert token in report, token
