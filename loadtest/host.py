"""临时压测宿主（第七批）：fake 向量 + 桩 LLM + HMAC 鉴权，全内存，跑完即弃。

用法（在 qingke/ 目录下）：
    python -m loadtest.host          # 起 127.0.0.1:8765 的 uvicorn
    python -m loadtest.drive ...     # 另一终端打流量

真实 LLM 慢且烧钱；限流 / 检索 / 图编排的延迟形态与真实一致，
基线数字用于建立相对量级，非生产 SLA。
"""
import sys

sys.path.insert(0, ".")
import app.main as main
from knowledge.vector_store import FakeVectorStore

SECRET = "loadtest-secret"
PORT = 8765

vs = FakeVectorStore()
vs.add_docs("default", {
    "d1": {"text": "退货政策：7 天无理由", "metadata": {"keyword": "退货"}, "embedding": [0.1] * 1024},
})


class _StubLLM:
    async def ainvoke(self, prompt: str) -> str:
        if "intent" in prompt.lower():
            return '{"intent": "return", "confidence": 0.9}'
        return "根据知识库：退货政策见 [来源1]，7 天无理由。"

    async def aclose(self):
        return None


class _StubEmbed:
    async def embed(self, text: str):
        return [0.1] * 1024

    async def aclose(self):
        return None


def _patch():
    main.build_embedding = lambda: _StubEmbed()
    main.get_vector_store = lambda s, embed_model=None: vs
    main.Langfuse = lambda **kw: None
    main.settings.langfuse_public_key = ""
    main.settings.langfuse_secret_key = ""
    main.settings.auth_secret = SECRET


if __name__ == "__main__":
    _patch()
    import uvicorn
    from app.auth import create_auth_token
    token = create_auth_token(SECRET, "default")
    print(f"[host] AUTH_SECRET={SECRET}")
    print(f"[host] PORT={PORT}")
    print(f"[host] token={token}")
    uvicorn.run(main.app, host="127.0.0.1", port=PORT, log_level="warning")
