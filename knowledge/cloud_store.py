"""存储目标抽象：本地目录 / 云端 S3 双目标。

控制面文件存储（上传原文的落地位置），与向量库（knowledge/vector_store.py）解耦：
  * local : 写到 KNOWLEDGE_LOCAL_DIR（默认 knowledge/store_targets/local）
  * s3    : 写到 S3_BUCKET（可配 S3_ENDPOINT，OSS 兼容）；boto3 未装或凭据缺失时
            降级为本地目录并标记 degraded，主链路不崩（与项目"降级优于崩溃"一致）

key 规则：{prefix}{tenant_id}/{doc_id}，doc_id 带内容指纹（ingestion 生成），重放幂等。
"""
from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass


@dataclass
class PutResult:
    target: str          # "local" | "s3" | "local_degraded"
    key: str
    size: int


class KnowledgeFileStore:
    def __init__(self, target: str = "local", local_dir: str = "", s3_bucket: str = ""):
        self.target = (target or "local").lower()
        self.local_dir = pathlib.Path(local_dir or os.getenv("KNOWLEDGE_LOCAL_DIR")
                                     or pathlib.Path(os.path.dirname(__file__)).parent / "knowledge" / "store_targets" / "local")
        self.s3_bucket = s3_bucket or os.getenv("S3_KNOWLEDGE_BUCKET", "")
        self._s3 = None
        if self.target == "s3":
            if self._init_s3():
                pass
            else:
                # 云端不可用（boto3 未装 / 无凭据 / 无 bucket）→ 本地兜底，调用方可从 target 字段感知
                self.target = "local_degraded"

    def _init_s3(self) -> bool:
        if not self.s3_bucket:
            return False
        try:
            import boto3
            kwargs = {}
            if os.getenv("AWS_REGION"):
                kwargs["region_name"] = os.getenv("AWS_REGION")
            if os.getenv("AWS_ENDPOINT_URL") or os.getenv("S3_ENDPOINT"):
                kwargs["endpoint_url"] = os.getenv("AWS_ENDPOINT_URL") or os.getenv("S3_ENDPOINT")
            self._s3 = boto3.client("s3", **kwargs)
            return True
        except Exception:
            return False

    def put(self, tenant_id: str, doc_id: str, data: bytes) -> PutResult:
        key = f"{tenant_id}/{doc_id}"
        if self.target in ("s3",):
            self._s3.put_object(Bucket=self.s3_bucket, Key=key, Body=data)
            return PutResult(target=self.target, key=key, size=len(data))
        path = self.local_dir / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return PutResult(target=self.target, key=key, size=len(data))

    def list_files(self, tenant_id: str) -> list[dict]:
        """列出该租户下的原文文件（local 扫目录；s3 走 ListObjectsV2 分页）。"""
        if self.target == "s3":
            out, token = [], None
            while True:
                args = {"Bucket": self.s3_bucket, "Prefix": f"{tenant_id}/"}
                if token:
                    args["ContinuationToken"] = token
                res = self._s3.list_objects_v2(**args)
                for obj in res.get("Contents", []):
                    out.append({"key": obj["Key"], "size": obj.get("Size", 0)})
                token = res.get("NextContinuationToken")
                if not token:
                    break
            return out
        base = self.local_dir / tenant_id
        if not base.is_dir():
            return []
        return [{"key": str(p.relative_to(self.local_dir)), "size": p.stat().st_size}
                for p in base.rglob("*") if p.is_file()]

    def delete(self, tenant_id: str, doc_ids: list[str]) -> int:
        if self.target == "s3":
            self._s3.delete_objects(
                Bucket=self.s3_bucket,
                Delete={"Objects": [{"Key": f"{tenant_id}/{d}"} for d in doc_ids]},
            )
            return len(doc_ids)
        removed = 0
        for d in doc_ids:
            p = self.local_dir / tenant_id / d
            if p.is_file():
                p.unlink()
                removed += 1
        return removed
