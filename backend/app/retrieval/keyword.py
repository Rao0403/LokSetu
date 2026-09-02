from __future__ import annotations

from app.core.catalog import Catalog
from app.core.models import ServiceRecord


class KeywordRetriever:
    def __init__(self, catalog: Catalog):
        self.catalog = catalog

    def search(self, query: str, *, limit: int = 5) -> list[tuple[ServiceRecord, float]]:
        return self.catalog.search(query, limit=limit)
