"""LLM 客户端：OpenAI 兼容接口（DeepSeek / 通义 / 任意兼容端点）。"""
import httpx
from config import settings


class LLMClient:
    def __init__(self):
        self._client = httpx.AsyncClient(
            base_url=settings.llm_base_url,
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            timeout=None,  # 超时由 complete_with_retry 控制
        )

    async def ainvoke(self, prompt: str) -> str:
        resp = await self._client.post(
            "/chat/completions",
            json={"model": settings.llm_model, "messages": [{"role": "user", "content": prompt}]},
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    async def aclose(self):
        await self._client.aclose()


class EmbeddingClient:
    """OpenAI 兼容 Embedding 客户端（硅基流动 / 任意兼容端点）。
    embed(text) -> list[float]，调用失败时返回 None。
    """
    def __init__(self, base_url: str, api_key: str, model: str):
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=None,
        )
        self.model = model

    async def embed(self, text: str) -> list[float] | None:
        try:
            resp = await self._client.post(
                "/embeddings",
                json={"model": self.model, "input": text, "encoding_format": "float"},
            )
            resp.raise_for_status()
            return resp.json()["data"][0]["embedding"]
        except Exception as e:
            print(f"[EmbeddingClient] error: {e}")
            return None

    async def aclose(self):
        await self._client.aclose()


def build_embedding():
    """工厂函数：有 API_KEY + BASE_URL 返回 EmbeddingClient，否则返回 None。"""
    if not settings.embed_api_key or not settings.embed_base_url:
        return None
    return EmbeddingClient(
        base_url=settings.embed_base_url,
        api_key=settings.embed_api_key,
        model=settings.embed_model,
    )
