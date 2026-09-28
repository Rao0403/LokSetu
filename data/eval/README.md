# Evaluation Data Contract

LokSetu evaluation records use schema version `1.0` from `app.evaluation.models`.

Each JSONL row is an `EvaluationCase` with an immutable ID, split, language, task, citizen query, optional profile/form state, expected outcome, optional failure scenario, tags, and review status. Unknown fields and unsupported schema versions are rejected.

The core dataset uses `development`, `validation`, and `test` splits. Stress cases use the separate `stress` split and do not contribute to ordinary quality metrics unless explicitly selected.

Run outputs use the same versioned contracts for metadata, traces, case results, aggregate metrics, and slices. Raw citizen PII, provider credentials, and unredacted production traces must never be added to evaluation fixtures.
