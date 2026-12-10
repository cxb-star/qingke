"""Qdrant 异步客户端的测试替身：只记录调用、返回预设结果，不联网。"""


class StubPoint:
    def __init__(self, pid, score=None, payload=None):
        self.id = pid
        self.score = score
        self.payload = payload


class StubResponse:
    def __init__(self, points):
        self.points = points


class StubQdrantClient:
    def __init__(self, points=None, exists=False, pages=None):
        self.calls = []
        self._points = list(points or [])
        self._exists = exists
        self._pages = list(pages or [])

    def _record(self, name, **kwargs):
        self.calls.append((name, kwargs))

    def names(self):
        return [name for name, _ in self.calls]

    def kwargs_of(self, name):
        for call_name, kwargs in self.calls:
            if call_name == name:
                return kwargs
        raise AssertionError(f"未调用 {name}，实际调用：{self.names()}")

    def count(self, name):
        return self.names().count(name)

    async def collection_exists(self, collection_name):
        self._record("collection_exists", collection_name=collection_name)
        return self._exists

    async def create_collection(self, **kwargs):
        self._record("create_collection", **kwargs)

    async def create_payload_index(self, collection_name, field_name=None, field_schema=None):
        self._record("create_payload_index", collection_name=collection_name,
                     field_name=field_name, field_schema=field_schema)

    async def query_points(self, **kwargs):
        self._record("query_points", **kwargs)
        return StubResponse(self._points)

    async def upsert(self, **kwargs):
        self._record("upsert", **kwargs)

    async def set_payload(self, **kwargs):
        self._record("set_payload", **kwargs)

    async def scroll(self, **kwargs):
        self._record("scroll", **kwargs)
        if self._pages:
            return self._pages.pop(0)
        return [], None

    async def delete(self, **kwargs):
        self._record("delete", **kwargs)

    async def close(self):
        self._record("close")
