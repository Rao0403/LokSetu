from __future__ import annotations

import hashlib
import json
import re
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


class AssessmentScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    jurisdiction: str = Field(min_length=1)
    academic_year_bases: dict[str, str]
    scheme_period_basis: str | None = None
    scheme_period: str | None = None


class JourneyPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal["1.0", "1.1"]
    version: str
    review_scope: str
    bases: dict[str, Basis]
    eligibility: dict[str, list[PolicyRule]]
    assessment_scopes: dict[str, AssessmentScope] = Field(default_factory=dict)

    @model_validator(mode="after")
    def valid_references(self):
        for rules in self.eligibility.values():
            if len({rule.id for rule in rules}) != len(rules) or any(rule.basis not in self.bases for rule in rules):
                raise ValueError("Duplicate rules or unknown evidence basis")
        if self.schema_version == "1.1" and set(self.assessment_scopes) != {key for key, rules in self.eligibility.items() if rules}:
            raise ValueError("Each service with encoded conditions needs an assessment scope")
        for scope in self.assessment_scopes.values():
            if bool(scope.scheme_period_basis) != bool(scope.scheme_period) or (
                scope.scheme_period_basis and (scope.scheme_period_basis not in self.bases or scope.academic_year_bases)
            ):
                raise ValueError("A scheme period needs a reviewed evidence basis and a separate assessment scope")
            for year, basis in scope.academic_year_bases.items():
                match = re.fullmatch(r"(20[0-9]{2})-([0-9]{2})", year)
                if not match or (int(match[1]) + 1) % 100 != int(match[2]) or basis not in self.bases:
                    raise ValueError("An academic year needs a valid year range and a reviewed evidence basis")
        return self

    @property
    def fingerprint(self):
        payload = self.model_dump()
        for scope in payload["assessment_scopes"].values():
            for key in ("scheme_period", "scheme_period_basis"):
                if scope[key] is None:
                    scope.pop(key)
        if self.schema_version == "1.0" and not self.assessment_scopes:
            payload.pop("assessment_scopes")
        return digest(payload)

    def resolve(self, key: str, current: dict, service_id: str):
        basis = self.bases.get(key)
        if basis is None:
            return None
        return next((hit for hit in current.values() if hit.source_id == basis.source_id and hit.section == basis.section
                     and hit.text_sha256 == basis.text_sha256 and service_id in hit.service_ids), None)


def load_policy(path: Path = POLICY_PATH) -> JourneyPolicy:
    return JourneyPolicy.model_validate_json(path.read_text(encoding="utf-8"))


def confirmed(case: dict, field: str):
    fact = case["facts"].get(field)
    return fact["value"] if fact and fact["confirmed"] else None


def assessment_applicability(case: dict, policy: JourneyPolicy, current: dict) -> dict | None:
    service_id = case["service_id"]
    scope = policy.assessment_scopes.get(service_id)
    if scope is None:
        return None
    if scope.scheme_period_basis:
        evidence = policy.resolve(scope.scheme_period_basis, current, service_id)
        if evidence and scope.scheme_period not in evidence.text:
            evidence = None
        return {"status": "verified_period" if evidence else "official_verification_required",
                "jurisdiction": scope.jurisdiction, "academic_year": None, "scheme_period": scope.scheme_period if evidence else None,
                "explanation": "The reviewed publication confirms the scheme period. Verify individual eligibility and registration with the department."
                if evidence else "LokSetu needs current evidence for the scheme period. Use the official portal to check.",
                "evidence": evidence.model_dump() if evidence else None}
    year = confirmed(case, "academic_year")
    basis = scope.academic_year_bases.get(year) if isinstance(year, str) else None
    evidence = policy.resolve(basis, current, service_id) if basis else None
    if year is None:
        status, explanation = "needs_information", "Confirm the academic year to identify the application period."
    elif evidence is None:
        status, explanation = "official_verification_required", f"The reviewed department summary does not establish that these conditions cover {year}. Confirm the rules for that year with the official portal or your institution."
    else:
        status, explanation = "verified_period", f"The reviewed evidence covers {year}. The department decides individual eligibility."
    return {"status": status, "jurisdiction": scope.jurisdiction, "academic_year": year, "explanation": explanation,
            "evidence": evidence.model_dump() if evidence else None}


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
    comparison = status
    applicability = assessment_applicability(case, policy, current)
    if applicability and status not in {"official_verification_required", "needs_information"} and applicability["status"] != "verified_period":
        status = applicability["status"]
    return {"status": status, "comparison_status": comparison, "applicability": applicability,
            "checks": checks, "policy_version": policy.version, "policy_sha256": policy.fingerprint,
            "facts_sha256": digest(case["facts"]), "missing_fields": [item["field"] for item in checks if item["actual"] is None],
            "scope": "Partial published-condition assessment only. This is not an eligibility, admission or approval decision. Additional conditions and official verification may apply.",
            "review_scope": policy.review_scope}
