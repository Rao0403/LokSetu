from __future__ import annotations

from typing import Any

from app.core.models import ServiceRecord


class AnswerComposer:
    def compose(
        self,
        *,
        intent: str,
        services: list[tuple[ServiceRecord, float]],
        selected_service: ServiceRecord | None,
        eligibility: dict[str, Any] | None,
        form: dict[str, Any] | None,
        application: dict[str, Any] | None,
        tracking: dict[str, Any] | None,
    ) -> str:
        if tracking:
            return (
                f"Application {tracking['application_id']} for {tracking['service_title']} "
                f"is currently at: {tracking['status'].replace('_', ' ').title()}."
            )

        if application:
            if application.get("accepted"):
                return (
                    f"I submitted the simulated application for {application['service_title']}. "
                    f"Tracking ID: {application['application_id']}."
                )
            missing = ", ".join(application.get("validation", {}).get("missing_required", []))
            return f"I could not submit yet because required fields are missing: {missing}."

        if not services:
            return "I could not identify a matching service or scheme from the curated v1 catalog. Try adding your state, certificate/scheme name, or benefit goal."

        if selected_service is None:
            selected_service = services[0][0]

        if intent == "document_guidance":
            docs = ", ".join(selected_service.required_documents[:6])
            return f"For {selected_service.title}, keep these documents ready: {docs}."

        if intent == "check_eligibility" and eligibility:
            status = eligibility["status"].replace("_", " ")
            missing = eligibility.get("missing_fields") or []
            if missing:
                return (
                    f"For {selected_service.title}, eligibility needs more information: "
                    f"{', '.join(missing)}."
                )
            return f"For {selected_service.title}, the deterministic eligibility check says: {status}."

        if intent == "prepare_or_submit_application" and form:
            if form["ready"]:
                return f"I prepared a reviewable application draft for {selected_service.title}. You can submit it through the simulated adapter."
            return (
                f"I prepared the application draft for {selected_service.title}, but it still needs: "
                f"{', '.join(form['missing_required'])}."
            )

        top = ", ".join(record.title for record, _score in services[:3])
        return f"I found these relevant services or schemes: {top}. Select one to check eligibility, documents, or prepare an application."
