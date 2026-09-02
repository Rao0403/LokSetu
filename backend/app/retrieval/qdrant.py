from __future__ import annotations

import os
from typing import Any


class QdrantRetriever:
    """Thin optional adapter; v1 can run without qdrant-client installed."""

    def __init__(self, collection_name: str = "loksetu_services", url: str | None = None):
        self.collection_name = collection_name
        self.url = url or os.getenv("LOKSETU_QDRANT_URL", "http://localhost:6333")
        try:
            from qdrant_client import QdrantClient
        except ImportError as exc:
            raise RuntimeError("qdrant-client is not installed") from exc
        self.client = QdrantClient(url=self.url)

    def health(self) -> dict[str, Any]:
        collections = self.client.get_collections()
        return {
            "url": self.url,
            "collection_name": self.collection_name,
            "collections": [collection.name for collection in collections.collections],
        }
