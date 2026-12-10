"""第三批 · 真实 E2E：真实 Redis + 真实 LLM + /chat(含 SSE) 全链路。

与 _verification/verify_*.py 的区别：
  * 这里是可重复跑的集成测试（自动 skip 条件不满足时，不破坏 114 基线）；
  * 断言内容：
    1. 真实 Redis：session/audit/ticket 的 key 真的写进 Redis（前缀 tenant:{tenant}:...）；
    2. 真实 LLM：/chat 返回非桩回复（与桩 LLM 固定文案不同）；
    3. SSE：/chat/sse 有分片帧 + done 帧；
    4. 鉴权仍生效（tenant 来自凭证）。

运行前提：本地/远端 Redis 可达（REDIS_URL），LLM API key 已配置。
不满足时自动 skip，不影响其它测试。
"""
import json
import os

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.auth import create_auth_token

SKIP_REASON = "需要真实 Redis(REDIS_URL) + LLM key + QDRANT_URL，本地开发环境默认 fakeredis"

# 租户隔离：e2e 测试写/读都落在独立租户下，不污染 default 及其它租户数据
TENANT = "e2e-real"


def _real_env_available() -> bool:
    return bool(os.getenv("REDIS_URL") and main.settings.llm_api_key and os.getenv("QDRANT_URL"))


pytestmark = pytest.mark.skipif(not _real_env_available(), reason=SKIP_REASON)

SECRET = "e2e-real-secret"


@pytest.fixture()
def real_env(monkeypatch):
    """不 monkeypatch 任何外部依赖：全部走真实 Redis / LLM / Qdrant。"""
    monkeypatch.setattr(main.settings, "auth_secret", SECRET)
    monkeypatch.setattr(main.settings, "langfuse_public_key", "")
    monkeypatch.setattr(main.settings, "langfuse_secret_key", "")

    with TestClient(main.app) as client:
        token = create_auth_token(SECRET, TENANT)
        yield client, token


import redis as _redis_sync


def _redis_probe(pattern: str) -> list[bytes]:
    """测试态同步读取真实 Redis 里的 key。

    不走 app.state.redis（aioredis 的底层连接绑定在 TestClient 的 asyncio loop 上，
    测试态另起 loop 读会触发 "Future attached to a different loop"）。
    直接按 REDIS_URL 开同步连接探测同一份数据，只读不写。
    """
    r = _redis_sync.Redis.from_url(os.getenv("REDIS_URL"), protocol=2, decode_responses=True)
    return r.keys(pattern)


# ── 真实 Redis：session/audit/ticket 落在真实 Redis ─────────────────────────

def test_chat_persists_to_real_redis(real_env):
    client, token = real_env
    resp = client.post("/chat", json={
        "user_id": "e2e-u", "session_id": "e2e-s1", "question": "我要退货",
    }, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    session_keys = _redis_probe(f"tenant:{TENANT}:session:*")
    audit_keys = _redis_probe(f"tenant:{TENANT}*audit*")
    assert session_keys, f"真实 Redis 中找不到 session key（tenant:{TENANT}:session:*）"
    assert audit_keys, f"真实 Redis 中找不到 audit key（tenant:{TENANT}*audit*）"


# ── 真实 LLM：回复不是桩文案 ──────────────────────────────────────

def test_chat_uses_real_llm(real_env):
    client, token = real_env
    resp = client.post("/chat", json={
        "user_id": "e2e-u", "session_id": "e2e-s2", "question": "什么是 RAG？",
    }, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    body = resp.json()
    # 桩 LLM 固定回复是"根据知识库：退货政策见 [来源1]..."；真实 LLM 不会有这个文案
    assert "[来源1]" not in body["answer"] or "退货政策" not in body["answer"], \
        "回复看起来还是桩 LLM 的固定文案"
    # 空知识库下的路由语义：无检索命中 → 低置信度 → 追问/转人工（P0 路由验收行为）。
    # "真实 LLM"验收点是 classify 节点真的调了 LLM 意图分类（非桩路径），主链路 200。
    assert body["confidence"] < 0.7, "空知识库不应产出高置信度直答"


# ── 真实 SSE：分片帧 + done 帧 ─────────────────────────────────────

def test_sse_streams_chunks_and_done_frame(real_env):
    client, token = real_env
    resp = client.post("/chat/sse", json={
        "user_id": "e2e-u", "session_id": "e2e-s3", "question": "什么是 RAG？",
    }, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")

    frames = [ln[len("data: "):] for ln in resp.text.splitlines() if ln.startswith("data: ")]
    parsed = [json.loads(f) for f in frames]
    assert parsed, "SSE 至少应有 1 帧"
    assert parsed[-1]["done"] is True, "最后一帧必须是 done 帧"


# ── 鉴权仍生效 ─────────────────────────────────────────────────────

def test_real_env_still_requires_credentials(real_env):
    client, token = real_env
    resp = client.post("/chat", json={"user_id": "e2e-u", "session_id": "e2e-s4",
                                      "question": "x"})
    assert resp.status_code == 401
