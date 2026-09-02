from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.text import detect_language, expanded_terms, normalize_text


APPLICATION_ID_PATTERN = re.compile(r"\bLS-\d{8}-[A-Z0-9]{8}\b", re.IGNORECASE)


@dataclass(frozen=True)
class RouteDecision:
    intent: str
    language: str
    application_id: str | None = None
    confidence: float = 0.7

    def to_dict(self) -> dict[str, object]:
        return {
            "intent": self.intent,
            "language": self.language,
            "application_id": self.application_id,
            "confidence": self.confidence,
        }


class IntentRouter:
    def route(self, message: str) -> RouteDecision:
        language = detect_language(message)
        normalized = normalize_text(message)
        terms = set(expanded_terms(message))
        app_id_match = APPLICATION_ID_PATTERN.search(message)
        application_id = app_id_match.group(0).upper() if app_id_match else None

        if application_id or {"track", "status"} & terms or "application status" in normalized:
            return RouteDecision("track_application", language, application_id, 0.9)
        if {"submit", "apply", "application"} & terms or "apply for" in normalized:
            return RouteDecision("prepare_or_submit_application", language, application_id, 0.82)
        if {"eligible", "eligibility", "qualify"} & terms or "can i get" in normalized:
            return RouteDecision("check_eligibility", language, None, 0.82)
        if {"document", "documents", "paper", "proof"} & terms:
            return RouteDecision("document_guidance", language, None, 0.78)
        return RouteDecision("service_discovery", language, None, 0.72)
