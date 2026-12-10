"""Stable content versions for cache invalidation."""

import hashlib


def content_version(content: str) -> int:
    return int(hashlib.sha256(content.encode("utf-8")).hexdigest()[:8], 16) + 1
