from __future__ import annotations

import os
from pathlib import Path

from app.evidence.models import SourceRegistry


DEFAULT_REGISTRY = Path(__file__).resolve().parents[3] / "data" / "sources" / "evidence_registry.json"


def load_registry(path: Path | None = None) -> SourceRegistry:
    target = path or Path(os.getenv("LOKSETU_EVIDENCE_REGISTRY", str(DEFAULT_REGISTRY)))
    return SourceRegistry.model_validate_json(target.read_text(encoding="utf-8"))
