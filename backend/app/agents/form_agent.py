from __future__ import annotations

from typing import Any

from app.core.forms import draft_form
from app.core.models import ServiceRecord


class FormAgent:
    def draft(self, service: ServiceRecord, profile: dict[str, Any]) -> dict[str, Any]:
        return draft_form(service, profile)
