from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RuleCheck:
    field: str
    status: str
    message: str
    expected: Any
    actual: Any

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "status": self.status,
            "message": self.message,
            "expected": self.expected,
            "actual": self.actual,
        }


@dataclass(frozen=True)
class EligibilityResult:
    status: str
    summary: str
    checks: list[RuleCheck]
    missing_fields: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "summary": self.summary,
            "checks": [check.to_dict() for check in self.checks],
            "missing_fields": self.missing_fields,
        }


def evaluate_eligibility(rules: list[dict[str, Any]], profile: dict[str, Any]) -> EligibilityResult:
    checks: list[RuleCheck] = []
    missing_fields: list[str] = []

    for rule in rules:
        field = str(rule.get("field", ""))
        actual = profile.get(field)
        message = str(rule.get("message", f"{field} must satisfy the requirement."))
        if actual is None or actual == "":
            missing_fields.append(field)
            checks.append(RuleCheck(field, "missing", message, _expected(rule), actual))
            continue

        passed = _evaluate_rule(rule, actual)
        checks.append(
            RuleCheck(
                field=field,
                status="pass" if passed else "fail",
                message=message,
                expected=_expected(rule),
                actual=actual,
            )
        )

    if any(check.status == "fail" for check in checks):
        return EligibilityResult(
            status="not_eligible",
            summary="The provided profile does not satisfy every deterministic eligibility rule.",
            checks=checks,
            missing_fields=missing_fields,
        )
    if missing_fields:
        return EligibilityResult(
            status="needs_more_info",
            summary="More profile details are needed before eligibility can be determined.",
            checks=checks,
            missing_fields=sorted(set(missing_fields)),
        )
    return EligibilityResult(
        status="eligible",
        summary="The provided profile satisfies the deterministic eligibility rules in the curated record.",
        checks=checks,
        missing_fields=[],
    )


def _evaluate_rule(rule: dict[str, Any], actual: Any) -> bool:
    operator = str(rule.get("operator", "equals"))
    expected = rule.get("value")
    if operator == "equals":
        return _normalize(actual) == _normalize(expected)
    if operator == "in":
        return _normalize(actual) in {_normalize(item) for item in rule.get("values", [])}
    if operator == "not_in":
        return _normalize(actual) not in {_normalize(item) for item in rule.get("values", [])}
    if operator == "lte":
        return _number(actual) <= _number(expected)
    if operator == "gte":
        return _number(actual) >= _number(expected)
    if operator == "between":
        return _number(rule.get("min")) <= _number(actual) <= _number(rule.get("max"))
    if operator == "truthy":
        return bool(actual)
    if operator == "falsy":
        return not bool(actual)
    return False


def _expected(rule: dict[str, Any]) -> Any:
    if "values" in rule:
        return rule["values"]
    if "min" in rule or "max" in rule:
        return {"min": rule.get("min"), "max": rule.get("max")}
    return rule.get("value")


def _normalize(value: Any) -> str:
    return "" if value is None else str(value).casefold().strip()


def _number(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    return float(value)
