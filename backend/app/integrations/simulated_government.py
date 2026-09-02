from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from app.core.forms import validate_form
from app.core.models import ServiceRecord
from app.db.sqlite import LokSetuStore, utc_now


class SimulatedGovernmentAdapter:
    """Credential-free transactional adapter used by v1 demos and tests."""

    def __init__(self, store: LokSetuStore | None = None):
        self.store = store or LokSetuStore()

    def submit_application(
        self,
        service: ServiceRecord,
        *,
        profile: dict[str, Any],
        form: dict[str, Any],
    ) -> dict[str, Any]:
        validation = validate_form(service, {**profile, **form})
        if not validation["valid"]:
            return {
                "accepted": False,
                "status": "needs_more_info",
                "validation": validation,
                "message": "Required fields are missing, so the simulated application was not submitted.",
            }

        application_id = f"LS-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"
        timeline = self._initial_timeline(service)
        record = {
            "application_id": application_id,
            "service_id": service.id,
            "service_title": service.title,
            "status": "submitted",
            "applicant_name": profile.get("full_name") or profile.get("name"),
            "profile": profile,
            "form": form,
            "timeline": timeline,
            "created_at": utc_now(),
        }
        self.store.save_application(record)
        return {
            "accepted": True,
            "application_id": application_id,
            "status": "submitted",
            "service_id": service.id,
            "service_title": service.title,
            "timeline": timeline,
            "validation": validation,
            "message": "Application submitted to the v1 simulated government adapter.",
        }

    def track_application(self, application_id: str) -> dict[str, Any] | None:
        record = self.store.get_application(application_id)
        if record is None:
            return None

        timeline = self._advance_timeline(record["timeline"], record["created_at"])
        completed = [item for item in timeline if item["status"] == "completed"]
        status = completed[-1]["key"] if completed else "submitted"
        self.store.update_application_status(application_id, status, timeline)
        record["timeline"] = timeline
        record["status"] = status
        return record

    def _initial_timeline(self, service: ServiceRecord) -> list[dict[str, Any]]:
        flow = service.simulated_status_flow or [
            "submitted",
            "department_review",
            "field_verification",
            "approved",
            "delivered",
        ]
        return [
            {
                "key": step,
                "label": step.replace("_", " ").title(),
                "status": "completed" if index == 0 else "pending",
            }
            for index, step in enumerate(flow)
        ]

    def _advance_timeline(self, timeline: list[dict[str, Any]], created_at: str) -> list[dict[str, Any]]:
        try:
            created = datetime.fromisoformat(created_at)
            elapsed = (datetime.now(timezone.utc) - created).total_seconds()
        except ValueError:
            elapsed = 0

        completed_count = max(1, min(len(timeline), int(elapsed // 45) + 1))
        updated = []
        for index, item in enumerate(timeline):
            status = "completed" if index < completed_count else "pending"
            updated.append({**item, "status": status})
        return updated
