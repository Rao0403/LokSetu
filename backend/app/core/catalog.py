from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.models import ServiceRecord
from app.core.text import expanded_terms, normalize_text, tokenize


DEFAULT_CATALOG_PATH = Path(__file__).resolve().parents[3] / "data" / "curated" / "services.json"


class Catalog:
    def __init__(self, path: str | Path | None = None):
        configured_path = path or os.getenv("LOKSETU_CATALOG_PATH")
        self.path = Path(configured_path) if configured_path else DEFAULT_CATALOG_PATH
        self.records = self._load_records()
        self.by_id = {record.id: record for record in self.records}

    def _load_records(self) -> list[ServiceRecord]:
        with self.path.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
        records = [ServiceRecord.from_dict(item) for item in raw["services"]]
        records.sort(key=lambda record: (record.jurisdiction, record.kind, record.title))
        return records

    def list_services(
        self,
        *,
        jurisdiction: str | None = None,
        kind: str | None = None,
        state: str | None = None,
    ) -> list[ServiceRecord]:
        records = self.records
        if jurisdiction:
            records = [item for item in records if item.jurisdiction == jurisdiction]
        if kind:
            records = [item for item in records if item.kind == kind]
        if state:
            normalized = normalize_text(state)
            records = [item for item in records if normalize_text(item.state) == normalized]
        return records

    def get(self, service_id: str) -> ServiceRecord | None:
        return self.by_id.get(service_id)

    def search(
        self,
        query: str,
        *,
        limit: int = 5,
        jurisdiction: str | None = None,
        kind: str | None = None,
        state: str | None = None,
    ) -> list[tuple[ServiceRecord, float]]:
        candidates = self.list_services(jurisdiction=jurisdiction, kind=kind, state=state)
        terms = expanded_terms(query)
        if not terms:
            return [(record, 0.0) for record in candidates[:limit]]

        scored: list[tuple[ServiceRecord, float]] = []
        normalized_query = normalize_text(query)
        for record in candidates:
            score = self._score(record, terms, normalized_query)
            if score > 0:
                scored.append((record, score))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:limit]

    def _score(self, record: ServiceRecord, terms: list[str], normalized_query: str) -> float:
        title = normalize_text(record.title)
        tags = set(tokenize(" ".join(record.tags)))
        department = normalize_text(record.department)
        body = normalize_text(record.search_text)

        score = 0.0
        if normalized_query and normalized_query in title:
            score += 8.0
        if normalized_query and normalized_query in body:
            score += 2.0

        for term in terms:
            if term in title:
                score += 4.0
            if term in tags:
                score += 3.0
            if term in department:
                score += 1.5
            if term in body:
                score += 1.0

        if record.kind == "service" and {"certificate", "status", "application"} & set(terms):
            score += 1.5
        if record.kind == "scheme" and {"scheme", "benefit", "scholarship", "pension"} & set(terms):
            score += 1.5
        return score


@lru_cache(maxsize=2)
def get_catalog(path: str | None = None) -> Catalog:
    return Catalog(path)


def service_payloads(results: list[tuple[ServiceRecord, float]]) -> list[dict[str, Any]]:
    return [record.to_dict(score=score) for record, score in results]
