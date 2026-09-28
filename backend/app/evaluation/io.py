from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from app.core.text import detect_language
from app.evaluation.models import EvaluationCase


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_cases(path: Path) -> list[EvaluationCase]:
    cases: list[EvaluationCase] = []
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
                case = EvaluationCase.model_validate(_upgrade_legacy_case(raw))
            except Exception as exc:
                raise ValueError(f"Invalid evaluation case at {path}:{line_number}: {exc}") from exc
            if case.id in seen_ids:
                raise ValueError(f"Duplicate evaluation case id '{case.id}' at {path}:{line_number}")
            seen_ids.add(case.id)
            cases.append(case)
    if not cases:
        raise ValueError(f"Evaluation dataset is empty: {path}")
    return cases


def _upgrade_legacy_case(raw: dict[str, Any]) -> dict[str, Any]:
    if "schema_version" in raw:
        return raw
    query = str(raw.get("query", ""))
    return {
        "schema_version": "1.0",
        "id": str(raw["id"]),
        "split": "development",
        "language": detect_language(query),
        "task": "eligibility" if raw.get("expected_eligibility") else "service_discovery",
        "query": query,
        "profile": raw.get("profile", {}),
        "expected": {
            "service_ids": raw.get("expected_service_ids", []),
            "eligibility": raw.get("expected_eligibility"),
            "citation_required": bool(raw.get("expected_service_ids")),
            "minimum_audit_events": 2,
        },
        "tags": ["legacy-smoke"],
        "review_status": "draft",
    }
