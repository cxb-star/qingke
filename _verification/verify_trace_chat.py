"""真实 Langfuse Cloud 验证：一次 /chat 产生 classify/retrieve/generate span。

用法：python _verification/verify_trace_chat.py
依赖 .env 里已配置的 LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY。
"""
import base64
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from dotenv import load_dotenv
load_dotenv()

from app.auth import create_auth_token
from langfuse import Langfuse
from fastapi.testclient import TestClient

import app.main as main

SECRET = "verify-trace-chat-secret"
main.settings.auth_secret = SECRET
main.settings.langfuse_public_key = os.environ.get("LANGFUSE_PUBLIC_KEY", "")
main.settings.langfuse_secret_key = os.environ.get("LANGFUSE_SECRET_KEY", "")

lf = Langfuse(
    public_key=main.settings.langfuse_public_key,
    secret_key=main.settings.langfuse_secret_key,
    host=os.environ.get("LANGFUSE_BASE_URL", "https://jp.cloud.langfuse.com"),
)
main.app.state.langfuse = lf

def _probe_question():
    """挑一个能命中规则库的问法，保证走到 generate_answer 节点。"""
    import asyncio
    from knowledge.vector_store import get_vector_store
    from config import settings
    store = get_vector_store(settings, embed_model=None)
    docs = asyncio.run(store.list_all("default"))
    kws = []
    for info in docs.values():
        kw = (info.get("metadata") or {}).get("keyword")
        if kw:
            kws.append(kw)
    return f"请解释：{kws[0]}" if kws else "我要退货"


token = create_auth_token(SECRET, "default")
question = _probe_question()
print("[probe] question:", question)
with TestClient(main.app) as c:
    # 探针快路径：强制规则命中，保证走到 generate_answer 节点（不依赖 collection 现状）
    main.app.state.retriever.rule_index.update({"退货": ["probe-1"]})
    question = "我要退货"
    r = c.post(
        "/chat",
        json={"user_id": "verify-user", "session_id": "verify-s", "question": question},
        headers={"Authorization": f"Bearer {token}"},
    )
    print("[chat] status:", r.status_code, "confidence:", r.json().get("confidence"))
    assert r.status_code == 200, "chat 应 200"

lf.flush()

def _fetch_observation_names():
    base = os.environ.get("LANGFUSE_BASE_URL", "https://jp.cloud.langfuse.com").rstrip("/")
    auth = "Basic " + base64.b64encode(
        f"{main.settings.langfuse_public_key}:{main.settings.langfuse_secret_key}".encode()
    ).decode()
    names = set()
    for _ in range(6):
        req = urllib.request.Request(f"{base}/api/public/v2/observations", headers={"Authorization": auth})
        with urllib.request.urlopen(req) as resp:
            data = json.load(resp)
        names.update(o.get("name") for o in data.get("data", []))
        if not names:
            time.sleep(2)
    return names, len(names)


names, total = _fetch_observation_names()
print("[observations] unique observation names visible:", total, "| sample:", list(names)[:10])
for needed in ("classify_intent", "retrieve_docs", "generate_answer"):
    print(f"[{needed}] present in cloud:", needed in names)

ok = {"classify_intent", "retrieve_docs", "generate_answer"} <= names
print("[PASS] 真实 /chat trace 已上报 Langfuse Cloud" if ok else "[FAIL] 至少一个节点 span 未在云端查到")
sys.exit(0 if ok else 1)
import time
