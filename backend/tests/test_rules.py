from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.rules.engine import evaluate_eligibility


class EligibilityRuleTests(unittest.TestCase):
    def test_eligibility_passes_when_rules_match(self) -> None:
        result = evaluate_eligibility(
            [
                {"field": "age", "operator": "between", "min": 18, "max": 70},
                {"field": "has_bank_account", "operator": "equals", "value": True},
            ],
            {"age": 42, "has_bank_account": True},
        )
        self.assertEqual(result.status, "eligible")

    def test_eligibility_reports_failures(self) -> None:
        result = evaluate_eligibility(
            [{"field": "annual_income", "operator": "lte", "value": 120000}],
            {"annual_income": 450000},
        )
        self.assertEqual(result.status, "not_eligible")
        self.assertEqual(result.checks[0].status, "fail")

    def test_eligibility_reports_missing_fields(self) -> None:
        result = evaluate_eligibility(
            [{"field": "category", "operator": "in", "values": ["SC", "ST", "OBC"]}],
            {},
        )
        self.assertEqual(result.status, "needs_more_info")
        self.assertEqual(result.missing_fields, ["category"])


if __name__ == "__main__":
    unittest.main()
