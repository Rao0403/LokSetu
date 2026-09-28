from __future__ import annotations

import uuid
from typing import Any

from app.agents.application import ApplicationAgent
from app.agents.composer import AnswerComposer
from app.agents.discovery import ServiceDiscoveryAgent
from app.agents.eligibility import EligibilityAgent
from app.agents.form_agent import FormAgent
from app.agents.router import IntentRouter
from app.core.catalog import Catalog, get_catalog, service_payloads
from app.core.models import ServiceRecord
from app.db.sqlite import LokSetuStore
from app.integrations.simulated_government import SimulatedGovernmentAdapter
from app.orchestrator.runtime import get_runtime_mode


class LokSetuWorkflow:
    def __init__(
        self,
        *,
        catalog: Catalog | None = None,
        store: LokSetuStore | None = None,
        application_adapter: SimulatedGovernmentAdapter | None = None,
        runtime_mode: str | None = None,
    ):
        self.runtime_mode = get_runtime_mode(runtime_mode)
        self.catalog = catalog or get_catalog()
        self.store = store or LokSetuStore()
        self.router = IntentRouter()
        self.discovery = ServiceDiscoveryAgent(self.catalog)
        self.eligibility_agent = EligibilityAgent()
        self.form_agent = FormAgent()
        self.application_agent = ApplicationAgent(application_adapter or SimulatedGovernmentAdapter(self.store))
        self.composer = AnswerComposer()

    def run(
        self,
        *,
        message: str,
        profile: dict[str, Any] | None = None,
        session_id: str | None = None,
        selected_service_id: str | None = None,
        application_id: str | None = None,
        form: dict[str, Any] | None = None,
        submit: bool = False,
    ) -> dict[str, Any]:
        profile = profile or {}
        form = form or {}
        session_id = session_id or f"session-{uuid.uuid4().hex[:10]}"
        audit_events: list[dict[str, Any]] = []

        def audit(event_type: str, payload: dict[str, Any]) -> None:
            event = {"event_type": event_type, "payload": payload}
            audit_events.append(event)
            self.store.log_audit(session_id, event_type, payload)

        route = self.router.route(message)
        intent = route.intent
        resolved_application_id = application_id or route.application_id
        audit("intent_routed", route.to_dict())

        if intent == "track_application" and resolved_application_id:
            tracking = self.application_agent.track(resolved_application_id)
            audit("application_tracked", {"application_id": resolved_application_id, "found": tracking is not None})
            answer = self.composer.compose(
                intent=intent,
                services=[],
                selected_service=None,
                eligibility=None,
                form=None,
                application=None,
                tracking=tracking,
            )
            return self._response(
                session_id=session_id,
                language=route.language,
                intent=intent,
                answer=answer,
                audit_events=audit_events,
                tracking=tracking,
            )

        selected_service = self.catalog.get(selected_service_id) if selected_service_id else None
        services: list[tuple[ServiceRecord, float]]
        if selected_service:
            services = [(selected_service, 100.0)]
            audit("service_selected", {"service_id": selected_service.id})
        else:
            services = self.discovery.find(message, profile=profile)
            audit("services_retrieved", {"count": len(services), "service_ids": [record.id for record, _ in services]})

        selected_service = selected_service or (services[0][0] if services else None)
        eligibility = None
        form_draft = None
        application = None

        if selected_service:
            eligibility = self.eligibility_agent.evaluate(selected_service, profile).to_dict()
            audit("eligibility_evaluated", {"service_id": selected_service.id, "status": eligibility["status"]})

            if intent in {"prepare_or_submit_application", "document_guidance", "check_eligibility"}:
                form_draft = self.form_agent.draft(selected_service, profile)
                audit(
                    "form_drafted",
                    {
                        "service_id": selected_service.id,
                        "ready": form_draft["ready"],
                        "missing_required": form_draft["missing_required"],
                    },
                )

            if submit or "submit" in message.casefold():
                application = self.application_agent.submit(selected_service, profile=profile, form=form or profile)
                audit(
                    "application_submitted",
                    {
                        "service_id": selected_service.id,
                        "accepted": application.get("accepted", False),
                        "application_id": application.get("application_id"),
                    },
                )

        answer = self.composer.compose(
            intent=intent,
            services=services,
            selected_service=selected_service,
            eligibility=eligibility,
            form=form_draft,
            application=application,
            tracking=None,
        )

        return self._response(
            session_id=session_id,
            language=route.language,
            intent=intent,
            answer=answer,
            services=service_payloads(services),
            selected_service=selected_service.to_dict() if selected_service else None,
            eligibility=eligibility,
            documents=selected_service.required_documents if selected_service else [],
            form=form_draft,
            application=application,
            citations=self._citations(selected_service),
            audit_events=audit_events,
        )

    def _response(self, **kwargs: Any) -> dict[str, Any]:
        defaults = {
            "runtime_mode": self.runtime_mode,
            "services": [],
            "selected_service": None,
            "eligibility": None,
            "documents": [],
            "form": None,
            "application": None,
            "tracking": None,
            "citations": [],
        }
        defaults.update(kwargs)
        return defaults

    def _citations(self, service: ServiceRecord | None) -> list[dict[str, str]]:
        if service is None:
            return []
        return [source.to_dict() for source in service.source_urls[:3]]
