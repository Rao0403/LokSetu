from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.evaluation.models import (
    CaseEvaluationResult,
    CaseMetrics,
    EvalLanguage,
    EvalSplit,
    EvalTask,
    EvaluationCase,
    ExperimentRunMetadata,
    ExpectedOutcome,
    TraceEvent,
)


class EvaluationModelTests(unittest.TestCase):
    def test_case_accepts_reviewed_versioned_contract(self) -> None:
        case = EvaluationCase.model_validate(
            {
                "schema_version": "1.0",
                "id": "en.discovery.001",
                "split": "development",
                "language": "en",
                "task": "service_discovery",
                "query": "I need an income certificate in Maharashtra",
                "profile": {"state": "Maharashtra"},
                "expected": {"service_ids": ["mh-income-certificate"]},
                "tags": ["certificate", "certificate"],
                "review_status": "reviewed",
            }
        )
        self.assertEqual(case.language, EvalLanguage.ENGLISH)
        self.assertEqual(case.tags, ["certificate"])
        self.assertEqual(case.expected.service_ids, ["mh-income-certificate"])

    def test_case_rejects_unknown_fields_and_versions(self) -> None:
        payload = {
            "schema_version": "2.0",
            "id": "bad.case",
            "split": "development",
            "language": "en",
            "task": "service_discovery",
            "query": "query",
            "expected": {},
            "unexpected": True,
        }
        with self.assertRaises(ValidationError):
            EvaluationCase.model_validate(payload)

    def test_trace_and_result_are_serializable(self) -> None:
        expected = ExpectedOutcome(service_ids=["central-pm-kisan"])
        trace = TraceEvent(
            sequence=1,
            case_id="en.discovery.002",
            event_type="intent_routed",
            actor="deterministic_workflow",
        )
        result = CaseEvaluationResult(
            case_id="en.discovery.002",
            runtime_mode="deterministic",
            split=EvalSplit.DEVELOPMENT,
            language=EvalLanguage.ENGLISH,
            task=EvalTask.DISCOVERY,
            expected=expected,
            metrics=CaseMetrics(discovery_hit=True),
            traces=[trace],
            latency_ms=1.2,
        )
        payload = result.model_dump(mode="json")
        self.assertEqual(payload["traces"][0]["sequence"], 1)
        self.assertTrue(payload["metrics"]["discovery_hit"])

    def test_run_metadata_captures_reproducibility_fields(self) -> None:
        metadata = ExperimentRunMetadata(
            run_id="baseline-v1-smoke",
            created_at=datetime.now(timezone.utc),
            git_commit="abc123",
            runtime_mode="deterministic",
            dataset_path="data/eval/cases.jsonl",
            dataset_version="1.0",
            dataset_sha256="a" * 64,
            catalog_version="0.1.0",
            catalog_sha256="b" * 64,
            python_version="3.11",
            platform="test",
            repetitions=1,
            selected_splits=[EvalSplit.DEVELOPMENT],
        )
        self.assertEqual(metadata.selected_splits, [EvalSplit.DEVELOPMENT])


if __name__ == "__main__":
    unittest.main()
