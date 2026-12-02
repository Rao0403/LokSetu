from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from app.evidence.models import SourceRegistry


DEFAULT_REGISTRY = Path(__file__).resolve().parents[3] / "data" / "sources" / "evidence_registry.json"


def load_registry(path: Path | None = None) -> SourceRegistry:
    target = path or configured_registry_path()
    return _parse_registry(target.read_bytes()).model_copy(deep=True)


@lru_cache(maxsize=4)
def _parse_registry(payload: bytes) -> SourceRegistry:
    return SourceRegistry.model_validate_json(payload)


def configured_registry_path() -> Path:
    return Path(os.getenv("LOKSETU_EVIDENCE_REGISTRY", str(DEFAULT_REGISTRY)))
