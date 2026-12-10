"""第四批 · 多级兜底验收：低置信度路径实际调用 MultiLevelFallback。

验收点（对应任务单）：
  * 低置信度路径实际调用 MultiLevelFallback（graph 级：clarify_loop 节点经 fallback）；
  * webhook 收到恰好 1 次请求；
  * badcase 文件恰好追加 1 行；
  * 强信号"转人工"也统一走 fallback 的 handle_user_request_human（方案 B）。

不可变项（本文件交叉锁定）：
  * MultiLevelFallback.handle_low_confidence / handle_user_request_human 的
    签名与返回结构 {action, ticket_no, message}（含 clarify 时的 clarify_round）；
  * 未注入 fallback 时 graph 行为回退到旧的内置 clarify（2 轮后 need_human），
    test_routing / test_nodes 的既有断言全部保持原样。
"""
import json
import pathlib

import pytest
from fastapi.testclient import TestClient

import app.main as main
from agent.graph import build_graph
from agent.nodes import clarify_loop, ticket_if_needed
from app.auth import create_auth_token
from fallback.multi import MultiLevelFallback
from knowledge.vector_store import FakeVectorStore

SECRET = "fallback-test-secret"


# ── 测试桩 ─────────────────────────────────────────────────────

class _StubLLM:
    async def ainvoke(self, prompt: str) -> str:
        # 意图分类返回"我很确定是退货"（高意图置信度），但知识库为空 →
        # 检索 0 命中 → 融合 confidence=0.0 → 低置信度路径 → fallback
        if "intent" in prompt.lower():
            return '{"intent": "return", "confidence": 0.95}'
        return "（空库，无法生成）"

    async def aclose(self):
        return None


class _RecordingTicketStore:
    """工单记录桩：与 TicketStore.create 同签名，记录调用。"""

    def __init__(self):
        self.created = []

    async def create(self, tenant_id, user_id, question, team="", priority="", context=None):
        no = f"TK-{len(self.created) + 1:04d}"
        self.created.append({
            "tenant_id": tenant_id, "user_id": user_id, "question": question,
            "ticket_no": no, "team": team, "priority": priority, "context": context,
        })
        return no


# ── 1. 低置信度路径实际调用 MultiLevelFallback（graph 级）──────────────

def test_low_confidence_path_invokes_fallback(tmp_path):
    store = _RecordingTicketStore()
    badcase = tmp_path / "badcase.jsonl"
    fb = MultiLevelFallback(store, webhook_url="", badcase_path=str(badcase))

    vs = FakeVectorStore()
    from knowledge.retriever import Retriever
    retriever = Retriever(vector_store=vs, embedding_model=None, rule_index={})

    result = _run({
        "question": "什么货？", "tenant_id": "t-fb", "user_id": "u-fb",
        "llm": _StubLLM(), "retriever": retriever,
        "ticket_store": store, "fallback": fb,
    })

    # 空库 + 高意图置信度 → 检索 0 命中 → 低置信度 → clarify 两轮后转人工建单
    assert result.get("need_human") is True
    assert result.get("created_ticket") is True
    assert result.get("ticket_no")
    # 工单真的经 fallback._create_ticket 落到了 ticket store
    assert len(store.created) == 1
    assert store.created[0]["tenant_id"] == "t-fb"
    # badcase 恰好 1 行
    lines = badcase.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["question"] == "什么货？"
    assert entry["ticket_no"] == result["ticket_no"]


# ── 2. webhook 恰好收到 1 次请求（真实本地 HTTP 服务对拍）──────────

def test_webhook_receives_exactly_one_request(tmp_path):
    import threading
    import http.server

    received = []

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            received.append(json.loads(body))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        store = _RecordingTicketStore()
        fb = MultiLevelFallback(
            store,
            webhook_url=f"http://127.0.0.1:{server.server_address[1]}/hook",
            badcase_path=str(tmp_path / "b.jsonl"),
        )
        import asyncio
        loop = asyncio.new_event_loop()
        try:
            result = loop.run_until_complete(fb.handle_low_confidence(
                tenant_id="t-w", user_id="u-w", question="q", history=[],
                confidence=0.1, clarify_round=2,  # 已追问 2 轮 → 转人工
            ))
        finally:
            loop.close()

        assert result["action"] == "ticket"
        assert len(store.created) == 1
        # 验收：webhook 恰好收到 1 次，且带 ticket_no
        assert len(received) == 1, f"webhook 应恰好收到 1 次请求，实际 {len(received)}"
        assert received[0]["ticket_no"] == result["ticket_no"]
    finally:
        server.shutdown()


# ── 3. 强信号"转人工"统一走 fallback（方案 B）────────────────────────

def test_strong_signal_route_goes_through_fallback(tmp_path):
    store = _RecordingTicketStore()
    fb = MultiLevelFallback(store, webhook_url="", badcase_path=str(tmp_path / "b2.jsonl"))
    vs = FakeVectorStore()
    from knowledge.retriever import Retriever
    retriever = Retriever(vector_store=vs, embedding_model=None, rule_index={})

    result = _run({
        "question": "我要投诉，转人工！", "tenant_id": "t-strong", "user_id": "u-strong",
        "llm": _StubLLM(), "retriever": retriever,
        "ticket_store": store, "fallback": fb,
    })

    assert result.get("need_human") is True
    assert result.get("created_ticket") is True
    # 工单经 fallback 建出（context 里带 fallback 独有的字段）
    assert len(store.created) == 1
    assert "collected_info" in store.created[0]["context"]
    # badcase 沉淀了 1 行
    assert (tmp_path / "b2.jsonl").read_text(encoding="utf-8").count("\n") == 1


# ── 4. 未注入 fallback：graph 回退到旧行为（不可变项锁定）──────────────────

def test_graph_without_fallback_falls_back_to_legacy_clarify():
    store = _RecordingTicketStore()
    vs = FakeVectorStore()
    from knowledge.retriever import Retriever
    retriever = Retriever(vector_store=vs, embedding_model=None, rule_index={})

    # fallback 为 None：clarify 走内置 2 轮逻辑；建单走 ticket_if_needed 的直连 store 分支
    result = _run({
        "question": "什么货？", "tenant_id": "t-legacy", "user_id": "u-legacy",
        "llm": _StubLLM(), "retriever": retriever, "ticket_store": store,
    })
    assert result.get("need_human") is True
    # 直接节点级验证：clarify_loop 在 fallback=None 时保持旧契约
    import asyncio
    loop = asyncio.new_event_loop()
    try:
        out = loop.run_until_complete(clarify_loop({"clarify_round": 2, "question": "q"}))
        assert out == {"clarify_round": 3, "need_human": True}
        out2 = loop.run_until_complete(clarify_loop({"clarify_round": 0, "question": "q"}))
        assert out2 == {"clarify_round": 1}
    finally:
        loop.close()


def _run(state: dict):
    import asyncio
    graph = build_graph().compile()
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(graph.ainvoke(state))
    finally:
        loop.close()
