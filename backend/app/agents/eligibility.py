from __future__ import annotations

from typing import Any

from app.core.models import ServiceRecord
from app.rules.engine import EligibilityResult, evaluate_eligibility


class EligibilityAgent:
    def evaluate(self, service: ServiceRecord, profile: dict[str, Any]) -> EligibilityResult:
        return evaluate_eligibility(service.eligibility_rules, profile)
