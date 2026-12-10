"""每日导出审计日志至 S3/OSS（唯一冷备）。

用法：python -m scripts.backup_to_s3 --tenant tenant_001
"""
import argparse
import json
import os
from datetime import datetime, timezone

import redis


def build_s3_client(region_name: str | None = None):
    """惰性 import boto3：requirements.txt 已声明，本地测试可用 sys.modules 注入 stub。"""
    import boto3

    kwargs = {}
    if region_name or os.getenv("AWS_REGION"):
        kwargs["region_name"] = region_name or os.getenv("AWS_REGION")
    if os.getenv("AWS_ENDPOINT_URL") or os.getenv("S3_ENDPOINT"):
        kwargs["endpoint_url"] = os.getenv("AWS_ENDPOINT_URL") or os.getenv("S3_ENDPOINT")
    return boto3.client("s3", **kwargs)


def export_audit_stream(redis_url: str, tenant: str, s3_bucket: str,
                       s3_key: str = "", redis_client=None, s3_client=None) -> str:
    """从 Redis audit stream 导出 jsonl 到 S3，返回上传后的 s3 key。"""
    r = redis_client or redis.Redis.from_url(redis_url)
    stream = f"tenant:{tenant}:audit:stream"
    entries = r.xrevrange(stream)  # 全部导出，生产环境按时间范围分批

    s3_key = s3_key or f"audit/{tenant}/{datetime.now(timezone.utc):%Y-%m-%d}.jsonl"
    body = "\n".join(json.dumps({k.decode(): v.decode() for k, v in e[1].items()},
                                ensure_ascii=False) for e in entries)

    s3 = s3_client or build_s3_client()
    s3.put_object(Bucket=s3_bucket, Key=s3_key, Body=body.encode("utf-8"))
    print(f"exported {len(entries)} entries → s3://{s3_bucket}/{s3_key}")
    return s3_key


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--redis-url", default=os.getenv("REDIS_URL", "redis://localhost:6379"))
    parser.add_argument("--s3-bucket", default=os.getenv("S3_BACKUP_BUCKET", ""))
    parser.add_argument("--s3-key", default="")
    args = parser.parse_args()

    if not os.getenv("ALLOW_LOCAL_ADMIN_OPS", "").lower() in ("1", "true", "yes"):
        parser.error("拒绝执行：未启用本地管理员模式或未提供有效服务凭证")
    if not args.s3_bucket:
        parser.error("缺少目标 bucket：请传 --s3-bucket 或设置 S3_BACKUP_BUCKET")
    export_audit_stream(args.redis_url, args.tenant, args.s3_bucket, args.s3_key)


if __name__ == "__main__":
    main()
