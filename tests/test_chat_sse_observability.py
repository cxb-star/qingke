import json

from fastapi.testclient import TestClient

import app.main as main
from app.auth import create_auth_token


def _parse_sse(text):
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def _sse_setup(monkeypatch, answer="退货政策 [来源1]"):
    class StubLLM:
        async def ainvoke(self, prompt):
            return answer

        async def aclose(self):
            return None

    class StubStore:
        async def get_text(self, tenant_id, doc_ids):
            return {"d1": "退货政策"}

    class StubRetriever:
        vector_store = StubStore()
        rule_index = {"tenant-a:退货": ["d1"]}
        embed = None
        top_k = 4

        async def _recall_rule(self, question, tenant_id=None):
            return [{"doc_id": "d1", "score": 1.0, "via": "rule"}]

    class StubCache:
        async def get(self, *args):
            return None

        async def set(self, *args):
            return None

    monkeypatch.setattr(main, "get_vector_store", lambda settings, embed_model=None: StubStore())
    monkeypatch.setattr(main, "build_embedding", lambda: None)
    monkeypatch.setattr(main, "Langfuse", lambda **kwargs: None)
    main.settings.langfuse_public_key = ""
    main.settings.langfuse_secret_key = ""
    main.settings.auth_secret = "test-secret"

    return StubLLM(), StubRetriever(), StubCache()


def test_sse_trace_and_output_guard_share_contract(monkeypatch):
    class StubLLM:
        async def ainvoke(self, prompt):
            return "绝对没问题 [来源1]"

        async def aclose(self):
            return None

    class StubStore:
        async def get_text(self, tenant_id, doc_ids):
            return {"d1": "退货政策"}

    class StubRetriever:
        vector_store = StubStore()
        rule_index = {"default:退货": ["d1"]}
        embed = None
        top_k = 4
        async def _recall_rule(self, question, tenant_id=None):
            return [{"doc_id": "d1", "score": 1.0, "via": "rule"}]

    class StubCache:
        async def get(self, *args):
            return None

        async def set(self, *args):
            return None

    monkeypatch.setattr(main, "get_vector_store", lambda settings, embed_model=None: StubStore())
    monkeypatch.setattr(main, "build_embedding", lambda: None)
    monkeypatch.setattr(main, "Langfuse", lambda **kwargs: None)
    main.settings.langfuse_public_key = ""
    main.settings.langfuse_secret_key = ""
    main.settings.auth_secret = "test-secret"

    with TestClient(main.app) as client:
        main.app.state.llm = StubLLM()
        main.app.state.retriever = StubRetriever()
        main.app.state.answer_cache = StubCache()
        token = create_auth_token("test-secret", "tenant-a")
        response = client.post(
            "/chat/sse",
            headers={"Authorization": f"Bearer {token}"},
            json={"user_id": "u1", "session_id": "s1", "question": "退货"},
        )
        frames = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]

    assert response.status_code == 200
    assert frames[-1]["done"] is True
    assert "绝对没问题" not in "".join(frame.get("chunk", "") for frame in frames)


# ── 3.2 SSE 边界帧测试 ────────────────────────────────────────


def test_sse_frame_format_data_prefix_and_double_newline(monkeypatch):
    """Every SSE frame must start with 'data: ' and end with '\\n\\n'."""
    stub_llm, stub_retriever, stub_cache = _sse_setup(monkeypatch)

    with TestClient(main.app) as client:
        main.app.state.llm = stub_llm
        main.app.state.retriever = stub_retriever
        main.app.state.answer_cache = stub_cache
        token = create_auth_token("test-secret", "tenant-a")
        response = client.post(
            "/chat/sse",
            headers={"Authorization": f"Bearer {token}"},
            json={"user_id": "u1", "session_id": "s1", "question": "退货"},
        )

    assert response.status_code == 200
    # Frames separated by \n\n, each starts with "data: "
    raw_frames = [f for f in response.text.split("\n\n") if f]
    assert len(raw_frames) >= 2  # at least one chunk + done
    for frame in raw_frames:
        assert frame.startswith("data: ")


def test_sse_short_answer_single_chunk_plus_done(monkeypatch):
    """Answer < 20 chars → 1 chunk frame + 1 done frame."""
    stub_llm, stub_retriever, stub_cache = _sse_setup(monkeypatch, answer="你好 [来源1]")

    with TestClient(main.app) as client:
        main.app.state.llm = stub_llm
        main.app.state.retriever = stub_retriever
        main.app.state.answer_cache = stub_cache
        token = create_auth_token("test-secret", "tenant-a")
        response = client.post(
            "/chat/sse",
            headers={"Authorization": f"Bearer {token}"},
            json={"user_id": "u1", "session_id": "s1", "question": "退货"},
        )
        frames = _parse_sse(response.text)

    assert len(frames) == 2  # 1 chunk + 1 done
    assert frames[0]["done"] is False
    assert frames[0]["chunk"] == "你好 [来源1]"
    assert frames[1]["done"] is True
    assert frames[1]["chunk"] == ""


def test_sse_long_answer_streams_multiple_chunks(monkeypatch):
    """Answer > one chunk → multiple chunk frames whose concatenation equals the answer.

    （原实现固定 20 字符二切；现在按句读/24 字切片，帧数不固定，
      但契约一致：所有 done=False 帧的 chunk 拼接必须无损还原答案。）
    """
    answer = "您好，退款需要 7 天内申请，并且商品需保持完好。请问您的订单号是多少？ [来源1]"
    stub_llm, stub_retriever, stub_cache = _sse_setup(monkeypatch, answer=answer)

    with TestClient(main.app) as client:
        main.app.state.llm = stub_llm
        main.app.state.retriever = stub_retriever
        main.app.state.answer_cache = stub_cache
        token = create_auth_token("test-secret", "tenant-a")
        response = client.post(
            "/chat/sse",
            headers={"Authorization": f"Bearer {token}"},
            json={"user_id": "u1", "session_id": "s1", "question": "退货"},
        )
        frames = _parse_sse(response.text)

    chunk_frames = [f for f in frames if f.get("done") is False]
    assert len(chunk_frames) >= 2  # 长答案确实被切成多帧流式输出
    assert "".join(f["chunk"] for f in chunk_frames) == answer  # 无损重组
    assert frames[-1]["done"] is True
    assert frames[-1]["chunk"] == ""


def test_sse_done_frame_has_complete_fields(monkeypatch):
    """Done frame must carry confidence, need_human, sources, ticket_no."""
    stub_llm, stub_retriever, stub_cache = _sse_setup(monkeypatch)

    with TestClient(main.app) as client:
        main.app.state.llm = stub_llm
        main.app.state.retriever = stub_retriever
        main.app.state.answer_cache = stub_cache
        token = create_auth_token("test-secret", "tenant-a")
        response = client.post(
            "/chat/sse",
            headers={"Authorization": f"Bearer {token}"},
            json={"user_id": "u1", "session_id": "s1", "question": "退货"},
        )
        frames = _parse_sse(response.text)

    done = frames[-1]
    assert done["done"] is True
    assert "confidence" in done
    assert "need_human" in done
    assert "sources" in done
    assert "ticket_no" in done


def test_sse_error_frame_rate_limited(monkeypatch):
    """Rate limited → error frame with error='rate_limited', done=True, no extra fields."""
    stub_llm, stub_retriever, stub_cache = _sse_setup(monkeypatch)

    class _AlwaysDenyLimiter:
        async def allow(self, tenant, user):
            return False

    with TestClient(main.app) as client:
        main.app.state.llm = stub_llm
        main.app.state.retriever = stub_retriever
        main.app.state.answer_cache = stub_cache
        main.app.state.rate_limiter = _AlwaysDenyLimiter()
        token = create_auth_token("test-secret", "tenant-a")
        response = client.post(
            "/chat/sse",
            headers={"Authorization": f"Bearer {token}"},
            json={"user_id": "u1", "session_id": "s1", "question": "退货"},
        )
        frames = _parse_sse(response.text)

    assert len(frames) == 1
    assert frames[0]["error"] == "rate_limited"
    assert frames[0]["done"] is True
    # Error frame must NOT have chunk/confidence/sources/ticket_no
    assert "chunk" not in frames[0]
    assert "confidence" not in frames[0]
    assert "sources" not in frames[0]


def test_sse_error_frame_input_rejected(monkeypatch):
    """Input rejected → error frame with error='input_rejected', done=True."""
    stub_llm, stub_retriever, stub_cache = _sse_setup(monkeypatch)

    with TestClient(main.app) as client:
        main.app.state.llm = stub_llm
        main.app.state.retriever = stub_retriever
        main.app.state.answer_cache = stub_cache
        token = create_auth_token("test-secret", "tenant-a")
        # Question exceeds 2000-char limit → input guard rejects
        response = client.post(
            "/chat/sse",
            headers={"Authorization": f"Bearer {token}"},
            json={"user_id": "u1", "session_id": "s1", "question": "x" * 3000},
        )
        frames = _parse_sse(response.text)

    assert len(frames) == 1
    assert frames[0]["error"] == "input_rejected"
    assert frames[0]["done"] is True
