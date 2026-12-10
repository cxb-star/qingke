"""审计日志：Redis List audit:stream（兼容 Redis 3.x，无 Stream 命令）。
duck typing：支持 redis.asyncio 和 redis 同步客户端。"""
import redis.asyncio as aioredis
import json


class AuditLog:
    STREAM = "audit:stream"

    def __init__(self, r):
        self.r = r

    def _key(self, tenant_id: str) -> str:
        return f"tenant:{tenant_id}:{self.STREAM}"

    async def record(self, tenant_id: str, user_id: str, session_id: str,
                     question: str, intent: str, confidence: float,
                     created_ticket: bool, trace: list, usage: dict | None = None):
        entry = {
            "user_id": user_id, "session_id": session_id, "question": question,
            "intent": intent, "confidence": str(confidence),
            "created_ticket": "1" if created_ticket else "0",
            "trace": json.dumps(trace, ensure_ascii=False),
            "usage": json.dumps(usage, ensure_ascii=False) if usage else "",
        }
        res = self.r.rpush(self._key(tenant_id), json.dumps(entry, ensure_ascii=False))
        if hasattr(res, "__await__"):
            await res

    async def record_review(self, tenant_id: str, doc_path: str, doc_type: str,
                            decision: str, chunks: int | None = None,
                            reason: str = "") -> None:
        """运营文档审核留痕（approve/reject）：写入同一 audit stream，S3 冷备可导出。"""
        entry = {
            "event": "review",
            "doc_path": doc_path,
            "doc_type": doc_type,
            "decision": decision,
            "chunks": str(chunks) if chunks is not None else "",
            "reason": reason,
            "ts": __import__("time").time(),
        }
        res = self.r.rpush(self._key(tenant_id), json.dumps(entry, ensure_ascii=False))
        if hasattr(res, "__await__"):
            await res

    async def recent(self, tenant_id: str, count: int = 50) -> list[dict]:
        res = self.r.lrange(self._key(tenant_id), -count, -1)
        if hasattr(res, "__await__"):
            res = await res
        out = []
        for item in res:
            s = item.decode() if isinstance(item, bytes) else item
            out.append(json.loads(s))
        return list(reversed(out))
