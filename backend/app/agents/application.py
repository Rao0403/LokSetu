from __future__ import annotations

from typing import Any

from app.core.models import ServiceRecord
from app.integrations.simulated_government import SimulatedGovernmentAdapter


class ApplicationAgent:
    def __init__(self, adapter: SimulatedGovernmentAdapter):
        self.adapter = adapter

    def submit(
        self,
        service: ServiceRecord,
        *,
        profile: dict[str, Any],
        form: dict[str, Any],
    ) -> dict[str, Any]:
        return self.adapter.submit_application(service, profile=profile, form=form)

    def track(self, application_id: str) -> dict[str, Any] | None:
        return self.adapter.track_application(application_id)
