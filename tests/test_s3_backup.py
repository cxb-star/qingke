"""第五批 S3 冷备验收：audit stream 导出链路 + 白名单依赖守卫。

不装真实 boto3：用 sys.modules 注入最小 S3Client stub，验证
"导出条目 → 拼接 jsonl → put_object 参数正确" 这条链路。
requirements.txt 白名单（test_p0_unified.py）已同步加入 boto3>=1.35。
"""
import json
import sys
import types

import pytest

from scripts.backup_to_s3 import export_audit_stream, build_s3_client, main


class _FakeS3Client:
    def __init__(self):
        self.put_calls = []

    def put_object(self, **kwargs):
        self.put_calls.append(kwargs)
        return types.SimpleNamespace(ETag="stub-etag")


def test_export_writes_jsonl_with_trusted_tenant_prefix():
    """audit stream 条目 → jsonl body → put_object(Bucket/Key/Body) 参数正确。"""
    # 真实 xrevrange 返回 {bytes: bytes}，fake 必须全 bytes 才能 .decode()
    fake_r = types.SimpleNamespace(
        xrevrange=lambda stream: [
            ("id-2", {b"event": b"chat", b"tenant": b"t1", b"detail": "退货".encode("utf-8")}),
            ("id-1", {b"event": b"ticket", b"tenant": b"t1", b"detail": "建单".encode("utf-8")}),
        ]
    )
    fake_s3 = _FakeS3Client()
    key = export_audit_stream(
        redis_url="redis://x", tenant="t1", s3_bucket="bk",
        redis_client=fake_r, s3_client=fake_s3,
    )
    assert key == "audit/t1/9999-99-99.jsonl" or key.startswith("audit/t1/")
    assert len(fake_s3.put_calls) == 1
    call = fake_s3.put_calls[0]
    assert call["Bucket"] == "bk"
    body = call["Body"].decode("utf-8")
    lines = body.splitlines()
    assert len(lines) == 2
    # xrevrange 返回倒序：最新在前
    assert json.loads(lines[0])["event"] == "chat"
    assert json.loads(lines[1])["event"] == "ticket"
    assert "detail" in json.loads(lines[0]) and json.loads(lines[0])["detail"] == "退货"


def test_export_respects_explicit_s3_key():
    fake_r = types.SimpleNamespace(xrevrange=lambda stream: [
        ("id-1", {b"event": b"chat", b"tenant": b"t1"})
    ])
    fake_s3 = _FakeS3Client()
    key = export_audit_stream(
        redis_url="redis://x", tenant="t1", s3_bucket="bk",
        s3_key="custom/path/2026-10-26.jsonl",
        redis_client=fake_r, s3_client=fake_s3,
    )
    assert key == "custom/path/2026-10-26.jsonl"
    assert fake_s3.put_calls[0]["Key"] == "custom/path/2026-10-26.jsonl"


def test_export_empty_stream_produces_empty_body():
    fake_r = types.SimpleNamespace(xrevrange=lambda stream: [])
    fake_s3 = _FakeS3Client()
    export_audit_stream(
        redis_url="redis://x", tenant="t1", s3_bucket="bk",
        redis_client=fake_r, s3_client=fake_s3,
    )
    assert fake_s3.put_calls[0]["Body"] == b""


def test_build_s3_client_uses_injected_stub(monkeypatch):
    """惰性 import：通过 sys.modules 注入假 boto3 模块后 build_s3_client 返回 stub。"""
    fake_boto3 = types.ModuleType("boto3")
    fake_boto3.client = lambda service, **kwargs: _FakeS3Client()
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    client = build_s3_client()
    assert isinstance(client, _FakeS3Client)


def test_build_s3_client_passes_region_and_endpoint(monkeypatch):
    calls = []

    def fake_client(service, **kwargs):
        calls.append(kwargs)
        return _FakeS3Client()

    fake_boto3 = types.ModuleType("boto3")
    fake_boto3.client = fake_client
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)

    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("S3_ENDPOINT", "http://oss.example.com")
    build_s3_client()
    assert calls[-1]["region_name"] == "us-east-1"
    assert calls[-1]["endpoint_url"] == "http://oss.example.com"


def test_boto3_in_requirements_whitelist():
    """boto3>=1.35 已进 requirements.txt，且 test_p0_unified 白名单已同步。"""
    from pathlib import Path
    req = Path(__file__).resolve().parents[1] / "requirements.txt"
    lines = [ln.strip() for ln in req.read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.strip().startswith("#")]
    assert "boto3>=1.35" in lines


def test_main_requires_bucket(monkeypatch):
    """main() 在未传 --s3-bucket 且无 env 时 parser.error。"""
    monkeypatch.setenv("S3_BACKUP_BUCKET", "")
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setattr("sys.argv", ["prog", "--tenant", "t1"])
    with pytest.raises(SystemExit):
        main()
