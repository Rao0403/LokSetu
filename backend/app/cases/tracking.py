from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator


ApplicationStatus = Literal["submitted", "under_review", "correction_required", "approved", "rejected", "delivered", "unknown"]


def validate_observed_at(value: str) -> str:
    timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    if timestamp.tzinfo is None or timestamp > now + timedelta(minutes=5):
        raise ValueError("Use an observation time with a timezone that is not in the future")
    return timestamp.astimezone(timezone.utc).isoformat(timespec="seconds")


class ProviderStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ApplicationStatus
    observed_at: str
    note: str = Field(default="", max_length=600)

    _time = field_validator("observed_at")(validate_observed_at)


class TrackingUnavailable(Exception):
    pass


class GovernmentTrackingAdapter(Protocol):
    """Implement only for a provider-approved, authenticated read-only integration."""
    available: bool
    provider_id: str
    provider_name: str

    def track(self, *, service_id: str, reference: str, timeout: float) -> ProviderStatus: ...


class UnavailableGovernmentTracking:
    available = False
    provider_id = "unavailable"
    provider_name = "No approved government integration configured"

    def track(self, **kwargs):
        raise TrackingUnavailable(self.provider_name)


class SimulatedCaseTracking:
    """An explicitly advanced demo scenario. No government network calls or writes."""
    provider_name = "LokSetu local tracking simulation"
    steps = ("submitted", "under_review", "correction_required", "under_review", "approved", "delivered")

    def track(self, observation_number: int) -> ProviderStatus:
        return ProviderStatus(status=self.steps[min(observation_number, len(self.steps) - 1)],
            observed_at=datetime.now(timezone.utc).isoformat(),
            note="Simulated scenario step. This is not a government submission or decision.")


def tracking_view(case, approved: GovernmentTrackingAdapter):
    lanes = {}
    for origin in ("user_reported", "simulated", "approved_api"):
        observations = [item for item in case["tracking"] if item["origin"] == origin]
        # Equal timestamps retain insertion order, important for manually advanced simulation steps.
        latest = max(enumerate(observations), key=lambda pair: (pair[1]["observed_at"], pair[0]))[1] if observations else None
        lanes[origin] = {"latest": latest, "observations": observations}
    return {"lanes": lanes, "approved_api_available": approved.available, "provider": approved.provider_name,
            "scope": "User reports, local simulation and approved API observations are separate. No status observation automatically verifies a document or determines scheme eligibility."}


def status_actions(case):
    actions = []
    for origin in ("user_reported", "approved_api"):
        records = [item for item in case["tracking"] if item["origin"] == origin]
        if not records:
            continue
        latest = max(enumerate(records), key=lambda pair: (pair[1]["observed_at"], pair[0]))[1]
        prefix = "According to your reported status" if origin == "user_reported" else "According to the provider observation"
        if latest["status"] == "correction_required":
            actions.append(prefix + ": read the official correction notice, update the affected preparation fields, then review and correct the application on the official portal.")
        elif latest["status"] == "rejected":
            actions.append(prefix + ": review the official reasons and contact the department about available correction or review routes; no appeal deadline is established here.")
        elif latest["status"] in ("submitted", "under_review"):
            actions.append(prefix + ": retain the receipt and check the official portal for requests or updates.")
    return actions


def append_observation(case, observation):
    records = case["tracking"] + [observation]
    # Keep each provenance lane independently, so reports cannot erase simulation/API history.
    retained = {item["id"] for origin in ("user_reported", "simulated", "approved_api")
                for item in [entry for entry in records if entry["origin"] == origin][-40:]}
    case["tracking"] = [item for item in records if item["id"] in retained]
