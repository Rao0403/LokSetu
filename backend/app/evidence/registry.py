from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable, TypeVar

from app.evidence.models import SourceRegistry


DEFAULT_REGISTRY = Path(__file__).resolve().parents[3] / "data" / "sources" / "evidence_registry.json"


def load_registry(path: Path | None = None) -> SourceRegistry:
    target = path or configured_registry_path()
    return SourceRegistry.model_validate_json(target.read_text(encoding="utf-8"))


def configured_registry_path() -> Path:
    return Path(os.getenv("LOKSETU_EVIDENCE_REGISTRY", str(DEFAULT_REGISTRY)))


T = TypeVar("T")


def cached_file_loader(load: Callable[[Path], T], path: Callable[[], Path]) -> Callable[[], T]:
    """Return a loader that re-parses the file only when its modification time or size changes."""
    lock = threading.Lock()
    state: dict = {}

    def cached() -> T:
        target = path()
        stat = target.stat()
        key = (str(target), stat.st_mtime_ns, stat.st_size)
        with lock:
            if state.get("key") != key:
                state["value"], state["key"] = load(target), key
            return state["value"]

    return cached


def cached_registry_loader() -> Callable[[], SourceRegistry]:
    return cached_file_loader(load_registry, configured_registry_path)
