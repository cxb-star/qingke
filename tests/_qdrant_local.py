"""真实 Qdrant 本地引擎的异步适配器（本地模式没有 AsyncQdrantClient）。

只在测试里使用：跑的是 qdrant-client 自带的真实引擎，不经过网络，
因此可以作为「同类实现」与 QdrantVectorStore 做行为对拍。
"""
import asyncio

from qdrant_client import QdrantClient


class AsyncLocalQdrant:
    def __init__(self):
        self._client = QdrantClient(location=":memory:")

    async def _call(self, name, *args, **kwargs):
        return await asyncio.to_thread(getattr(self._client, name), *args, **kwargs)

    async def collection_exists(self, name):
        return await self._call("collection_exists", name)

    async def create_collection(self, **kwargs):
        return await self._call("create_collection", **kwargs)

    async def create_payload_index(self, *args, **kwargs):
        # 本地模式不需要 payload 索引也能正确过滤，跳过以免依赖实现差异
        return None

    async def upsert(self, **kwargs):
        return await self._call("upsert", **kwargs)

    async def query_points(self, **kwargs):
        return await self._call("query_points", **kwargs)

    async def scroll(self, **kwargs):
        return await self._call("scroll", **kwargs)

    async def set_payload(self, **kwargs):
        return await self._call("set_payload", **kwargs)

    async def delete(self, **kwargs):
        return await self._call("delete", **kwargs)

    async def close(self):
        return await self._call("close")
