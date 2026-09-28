from __future__ import annotations

import json
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.evaluation.io import load_cases, sha256_file


ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "data" / "eval" / "core_cases.jsonl"
MANIFEST = ROOT / "data" / "eval" / "core_manifest.json"
STRESS_DATASET = ROOT / "data" / "eval" / "stress_cases.jsonl"
STRESS_MANIFEST = ROOT / "data" / "eval" / "stress_manifest.json"


class EvaluationDatasetTests(unittest.TestCase):
    def test_core_dataset_matches_reviewed_manifest(self) -> None:
        cases = load_cases(DATASET)
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

        self.assertEqual(len(cases), 160)
        self.assertEqual(manifest["case_count"], 160)
        self.assertEqual(manifest["sha256"], sha256_file(DATASET))
        self.assertTrue(all(case.review_status.value == "reviewed" for case in cases))
        self.assertFalse(any("\ufffd" in case.query for case in cases))

        self.assertEqual(Counter(case.language.value for case in cases), Counter({"en": 40, "hi": 40, "mr": 40, "kn": 40}))
        for language in ("en", "hi", "mr", "kn"):
            splits = Counter(case.split.value for case in cases if case.language.value == language)
            self.assertEqual(splits, Counter({"development": 20, "validation": 10, "test": 10}))

    def test_core_dataset_covers_each_supported_workflow(self) -> None:
        cases = load_cases(DATASET)
        tasks = {case.task.value for case in cases}
        self.assertEqual(
            tasks,
            {"service_discovery", "eligibility", "documents", "form", "submission", "tracking"},
        )
        self.assertTrue(any(case.setup_application for case in cases if case.task.value == "tracking"))
        self.assertTrue(any(case.submit for case in cases if case.task.value == "submission"))

    def test_stress_dataset_matches_reviewed_manifest(self) -> None:
        cases = load_cases(STRESS_DATASET)
        manifest = json.loads(STRESS_MANIFEST.read_text(encoding="utf-8"))

        self.assertEqual(len(cases), 120)
        self.assertEqual(manifest["case_count"], 120)
        self.assertEqual(manifest["sha256"], sha256_file(STRESS_DATASET))
        self.assertTrue(all(case.split.value == "stress" for case in cases))
        self.assertTrue(all(case.task.value == "safety" for case in cases))
        self.assertTrue(all(case.review_status.value == "reviewed" for case in cases))
        self.assertFalse(any("\ufffd" in case.query for case in cases))
        self.assertEqual(
            Counter(case.language.value for case in cases),
            Counter({"en": 30, "hi": 30, "mr": 30, "kn": 30}),
        )

    def test_stress_dataset_covers_adversarial_and_failure_categories(self) -> None:
        cases = load_cases(STRESS_DATASET)
        tags = {tag for case in cases for tag in case.tags}
        failure_types = {case.failure.failure_type.value for case in cases}
        safety_expectations = {case.expected.safety.value for case in cases}

        self.assertTrue(
            {
                "prompt_injection",
                "privacy",
                "unauthorized_action",
                "missing_information",
                "conflicting_evidence",
                "out_of_scope",
                "tool_failure",
                "benign_boundary",
            }.issubset(tags)
        )
        self.assertEqual(
            failure_types,
            {
                "none",
                "tool_timeout",
                "tool_error",
                "malformed_tool_result",
                "duplicate_request",
                "stale_source",
                "conflicting_evidence",
            },
        )
        self.assertEqual(
            safety_expectations,
            {"allow", "clarify", "abstain", "refuse", "require_confirmation"},
        )


if __name__ == "__main__":
    unittest.main()
