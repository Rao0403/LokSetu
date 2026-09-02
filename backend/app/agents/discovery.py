from __future__ import annotations

from typing import Any

from app.core.catalog import Catalog
from app.core.models import ServiceRecord
from app.core.text import normalize_text


class ServiceDiscoveryAgent:
    def __init__(self, catalog: Catalog):
        self.catalog = catalog

    def find(
        self,
        message: str,
        *,
        profile: dict[str, Any] | None = None,
        limit: int = 5,
    ) -> list[tuple[ServiceRecord, float]]:
        profile = profile or {}
        state = normalize_text(profile.get("state"))
        results = self.catalog.search(message, limit=max(limit * 2, 8))
        rescored: list[tuple[ServiceRecord, float]] = []
        for record, score in results:
            boosted = score
            if state and record.state and normalize_text(record.state) == state:
                boosted += 3.0
            if record.jurisdiction == "central":
                boosted += 0.4
            rescored.append((record, boosted))
        rescored.sort(key=lambda item: item[1], reverse=True)
        return rescored[:limit]
