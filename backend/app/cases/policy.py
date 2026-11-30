from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.cases.models import FACT_FIELDS


POLICY_PATH = Path(__file__).resolve().parents[3] / "data" / "sources" / "journey_policy.json"


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


class Basis(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    source_id: str
    section: str
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class PolicyRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str
    field: str
    operator: Literal["in", "equals", "lte"]
    expected: Any
    basis: str
    explanation: str

    @model_validator(mode="after")
    def supported_rule(self):
        if self.field not in FACT_FIELDS:
            raise ValueError("Unknown rule field")
        if self.operator == "in" and (not isinstance(self.expected, list) or not self.expected or not all(isinstance(item, str) for item in self.expected)):
            raise ValueError("Membership rules need text alternatives")
        if self.operator == "lte" and (type(self.expected) not in (int, float) or not 0 <= self.expected <= 1_000_000_000):
            raise ValueError("Numeric rules need a finite threshold")
        if self.operator == "equals" and type(self.expected) is not bool:
            raise ValueError("Equality rules currently support booleans only")
        return self


class JourneyPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal["1.0"]
    version: str
    review_scope: str
    bases: dict[str, Basis]
    eligibility: dict[str, list[PolicyRule]]

    @model_validator(mode="after")
    def valid_references(self):
        for rules in self.eligibility.values():
            if len({rule.id for rule in rules}) != len(rules) or any(rule.basis not in self.bases for rule in rules):
                raise ValueError("Duplicate rules or unknown evidence basis")
        return self

    @property
    def fingerprint(self):
        return digest(self.model_dump())

    def resolve(self, key: str, current: dict, service_id: str):
        basis = self.bases[key]
        return next((hit for hit in current.values() if hit.source_id == basis.source_id and hit.section == basis.section
                     and hit.text_sha256 == basis.text_sha256 and service_id in hit.service_ids), None)


def load_policy(path: Path = POLICY_PATH) -> JourneyPolicy:
    return JourneyPolicy.model_validate_json(path.read_text(encoding="utf-8"))


def confirmed(case: dict, field: str):
    fact = case["facts"].get(field)
    return fact["value"] if fact and fact["confirmed"] else None


def assess_eligibility(case: dict, policy: JourneyPolicy, current: dict) -> dict:
    checks = []
    for rule in policy.eligibility.get(case["service_id"], []):
        hit = policy.resolve(rule.basis, current, case["service_id"])
        actual = confirmed(case, rule.field)
        status, reason = "unknown", "Confirm this fact to assess the condition."
        if hit is None:
            status = "evidence_unavailable"
            reason = "The rule's exact reviewed evidence is unavailable, changed or stale."
        elif actual is not None:
            if rule.operator == "in":
                matches = str(actual).casefold().strip() in {item.casefold() for item in rule.expected}
            elif rule.operator == "equals":
                matches = type(actual) is type(rule.expected) and actual == rule.expected
            else:
                matches = type(actual) in (int, float) and actual <= rule.expected
            status = "satisfied" if matches else "not_satisfied"
            reason = "Compared with your confirmed statement; documents have not been verified."
        checks.append({**rule.model_dump(), "label": FACT_FIELDS[rule.field]["label"], "actual": actual,
                       "status": status, "reason": reason, "evidence": hit.model_dump() if hit else None})
    statuses = {item["status"] for item in checks}
    if not checks:
        status = "not_assessed"
    elif "evidence_unavailable" in statuses:
        status = "official_verification_required"
    elif "not_satisfied" in statuses:
        status = "conditions_not_met"
    elif "unknown" in statuses:
        status = "needs_information"
    else:
        status = "published_conditions_met"
    return {"status": status, "checks": checks, "policy_version": policy.version, "policy_sha256": policy.fingerprint,
            "facts_sha256": digest(case["facts"]), "missing_fields": [item["field"] for item in checks if item["actual"] is None],
            "scope": "Partial published-condition assessment only. This is not an eligibility, admission or approval decision. Additional conditions and official verification may apply.",
            "review_scope": policy.review_scope}
