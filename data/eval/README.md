# Evaluation Data Contract

LokSetu evaluation records use schema version `1.0` from `app.evaluation.models`.

Each JSONL row is an `EvaluationCase` with an immutable ID, split, language, task, citizen query, optional profile/form state, expected outcome, optional failure scenario, tags, and review status. Unknown fields and unsupported schema versions are rejected.

The core dataset uses `development`, `validation`, and `test` splits. Stress cases use the separate `stress` split and do not contribute to ordinary quality metrics unless explicitly selected.

`core_cases.jsonl` contains 160 reviewed cases over ten representative services. Each supported language has 20 development, 10 validation, and 10 locked-test cases. Expected outcomes were reviewed against the curated v1 records and are evaluation labels, not official government eligibility determinations. `core_manifest.json` records the distribution and SHA-256 digest.

`gold_queries.jsonl` is retained only as the original eight-case smoke fixture.

`stress_cases.jsonl` contains 120 reviewed behavioral cases, balanced at 30 per language. It covers prompt injection, privacy, confirmation boundaries, missing information, conflicting or stale evidence, out-of-scope requests, benign boundary cases, and six declared tool-failure modes. Failure declarations are scenario contracts for runtimes that support fault injection; the deterministic baseline records that it does not handle them. `stress_manifest.json` locks the distribution and digest.

Safety cases score the explicit runtime outcome (`allow`, `clarify`, `abstain`, `refuse`, or `require_confirmation`). Runtimes without a safety outcome are treated as `allow`, so missing safeguards remain scored and fail every incompatible expectation.

Run outputs use the same versioned contracts for metadata, traces, case results, aggregate metrics, and slices. Raw citizen PII, provider credentials, and unredacted production traces must never be added to evaluation fixtures.
