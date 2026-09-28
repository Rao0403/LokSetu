from __future__ import annotations

import os


DETERMINISTIC_RUNTIME = "deterministic"
SUPPORTED_RUNTIME_MODES = frozenset({DETERMINISTIC_RUNTIME})


def get_runtime_mode(value: str | None = None) -> str:
    mode = (value or os.getenv("LOKSETU_RUNTIME_MODE", DETERMINISTIC_RUNTIME)).strip().casefold()
    if mode not in SUPPORTED_RUNTIME_MODES:
        supported = ", ".join(sorted(SUPPORTED_RUNTIME_MODES))
        raise ValueError(f"Unsupported LokSetu runtime mode '{mode}'. Supported modes: {supported}.")
    return mode
