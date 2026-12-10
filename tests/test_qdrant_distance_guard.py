"""第六批 Qdrant 距离语义收口验收：startup 只允许 cosine。

score 契约写死为余弦相似度。配 dot / euclid / 任意非 cosine 值 →
startup 直接 RuntimeError，不留归一化口子。
"""
import pytest
from fastapi.testclient import TestClient

import app.main as main
from knowledge.vector_store import FakeVectorStore


def _make_client(monkeypatch, distance):
    vs = FakeVectorStore()
    monkeypatch.setattr(main, "get_vector_store", lambda s, embed_model=None: vs)

    class _StubEmbed:
        async def embed(self, text):
            return None
        async def aclose(self):
            return None

    monkeypatch.setattr(main, "build_embedding", lambda: _StubEmbed())
    monkeypatch.setattr(main, "Langfuse", lambda **kw: None)
    monkeypatch.setattr(main.settings, "langfuse_public_key", "")
    monkeypatch.setattr(main.settings, "langfuse_secret_key", "")
    monkeypatch.setattr(main.settings, "auth_secret", "")
    monkeypatch.setattr(main.settings, "qdrant_distance", distance)


def test_startup_rejects_dot(monkeypatch):
    _make_client(monkeypatch, "dot")
    with pytest.raises(RuntimeError, match="cosine"):
        with TestClient(main.app):
            pass


def test_startup_rejects_euclid(monkeypatch):
    _make_client(monkeypatch, "euclid")
    with pytest.raises(RuntimeError, match="cosine"):
        with TestClient(main.app):
            pass


def test_startup_rejects_empty_distance(monkeypatch):
    _make_client(monkeypatch, "")
    with pytest.raises(RuntimeError, match="cosine"):
        with TestClient(main.app):
            pass


def test_startup_accepts_cosine(monkeypatch):
    _make_client(monkeypatch, "cosine")
    with TestClient(main.app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
