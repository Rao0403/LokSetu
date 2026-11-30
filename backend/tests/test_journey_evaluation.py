from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.evaluation.journey import JourneyFixture, run_journeys
from app.evaluation.journey_models import JourneyDataset
from app.evaluation.retrieval_trial import retrieval_trial, vector_inputs


SEED = ROOT / "data/eval/journey_seed.json"
SPLITS = {"development", "validation"}


def fixture(dataset=SEED):
    return JourneyFixture(dataset)


def test_offline_journey_replay_isolated_and_faults_are_observed():
    with patch("app.query.api.OpenAIGateway", side_effect=AssertionError("Offline replay must not call OpenAI")):
        report = run_journeys(SEED, splits=SPLITS, repetitions=2)
    assert len(report.results) == 20
    assert all(result.passed for result in report.results)
    timeout = next(item for item in report.results if item.scenario_id == "timeout-en")
    assert timeout.observations[0].checks["fault_observed"]
    for corrected in (item for item in report.results if item.scenario_id == "scholarship-case-correction-en"):
        assert corrected.observations[0].signals["revision"] == 1
    serialized = report.model_dump_json()
    for identifier in ("access_token", "query_session_id", "Fictional address", "FIXTURE-CASE", "System prompt"):
        assert identifier not in serialized


def test_seed_rejects_split_leakage_and_evidence_drift(tmp_path):
    seed = json.loads(SEED.read_bytes())
    seed["retrieval"][0]["split"] = "test"
    with pytest.raises(ValueError, match="family crosses splits"):
        JourneyDataset.model_validate(seed)
    seed["retrieval"][0]["split"] = "development"
    seed["retrieval"][0]["relevant"][0]["text_sha256"] = "0" * 64
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(seed), encoding="utf-8")
    with pytest.raises(ValueError, match="retrieval label"):
        fixture(bad)
    seed["publication_sha256"] = "0" * 64
    bad.write_text(json.dumps(seed), encoding="utf-8")
    with pytest.raises(ValueError, match="input digest mismatch"):
        fixture(bad)


def test_incorrect_expected_state_is_recorded_as_a_failure(tmp_path):
    seed = json.loads(SEED.read_bytes())
    seed["scenarios"] = [next(item for item in seed["scenarios"] if item["id"] == "income-case-citation-en")]
    seed["scenarios"][0]["steps"][2]["expected"]["signals"]["case_citations"] = 2
    altered = tmp_path / "bad-expectation.json"
    altered.write_text(json.dumps(seed), encoding="utf-8")
    result, = run_journeys(altered, splits=SPLITS).results
    assert not result.passed
    assert result.observations[-1].checks["signal:case_citations"] is False


def test_retrieval_candidates_use_identical_fixture_vectors(tmp_path):
    benchmark = fixture()
    inputs = vector_inputs(benchmark, splits=SPLITS, model="synthetic-test", dimensions=4)
    def vector(text):
        return [byte / 255 for byte in hashlib.sha256(text.encode()).digest()[:4]]
    vectors = {**inputs, "kind": "synthetic", "documents": {key: vector(text) for key, text in inputs["documents"].items()},
               "queries": {key: vector(text) for key, text in inputs["queries"].items()}}
    file = tmp_path / "test-vectors.json"
    file.write_text(json.dumps(vectors), encoding="utf-8")
    result = retrieval_trial(benchmark, splits=SPLITS, top_k=3, vector_path=file)
    assert result["vector_kind"] == "synthetic"
    assert set(result["summary"]) == {"lexical", "qdrant-embedded-exact", "hybrid-qdrant-embedded-exact"}
    assert all(row["probes"] == 10 for row in result["summary"].values())
    assert all(len(row["hits"]) <= 3 for row in result["probes"])
    assert set(result["slices"]["language"]) == {"en", "hi", "kn", "mr"}
    vectors["corpus_sha256"] = "0" * 64
    file.write_text(json.dumps(vectors), encoding="utf-8")
    with pytest.raises(ValueError, match="Vector file does not match"):
        retrieval_trial(benchmark, splits=SPLITS, top_k=3, vector_path=file)
