# Final product polish measurements

## Method

`profile_product.py` runs the same local operations against a clean temporary database for each checkout. It marks the bundled reviewed sources current in that database so it exercises the populated evidence path. HTTP timings use the in-process ASGI test client and include request handling and serialization. Most rows use 30 observations. The worker batch and warm OCR use 10 observations, and cold OCR is one observation. Values are milliseconds and p95 uses nearest-rank selection. The single snapshot memory measurement tracks Python allocations and excludes resident memory or native OCR allocations.

[Before measurements](before.json) · [After measurements](after.json)

| Workflow | Before p50 / p95 | After p50 / p95 |
| --- | ---: | ---: |
| Reviewed evidence snapshot | 1.715 / 2.463 | 1.317 / 1.831 |
| Official search adapter with immediate mock | 0.017 / 0.026 | 0.022 / 0.034 |
| Catalog discovery | 5.150 / 6.157 | 4.732 / 5.841 |
| Goal construction | 19.278 / 20.371 | 18.538 / 53.765 |
| Active goal read | 7.475 / 9.518 | 7.108 / 8.875 |
| Case read | 10.346 / 14.688 | 9.597 / 10.865 |
| Preparation packet PDF | 22.834 / 27.133 | 22.119 / 26.130 |
| PDF text extraction | 0.513 / 0.778 | 0.530 / 0.720 |
| Multilingual amount parsing | 0.043 / 0.143 | 0.017 / 0.032 |
| Goal worker batch | 19.505 / 22.403 | 20.248 / 21.438 |
| Image OCR, cold observation | 2,273.872 | 1,543.625 |
| Image OCR, warm | 577.761 / 652.253 | 568.853 / 595.550 |

Snapshot Python peak allocations went from 206,197 to 104,372 bytes on the measured call. Evidence caching preserves current publication comparisons, the configured registry and each source's validity boundary. Background goals share one reviewed snapshot per batch. Stable goal reads no longer take a reserved SQLite write lock. The goal-creation tail was worse in this run. The worker median was also slightly higher. These single-environment results do not identify the cause of those differences. The OCR engine and parser behavior were held fixed, so OCR timing variation does not establish an OCR optimization.

## Hosted and end-to-end checks

This run made zero provider calls and incurred $0. The prior hosted official-search pilot took 3.640–10.015 seconds over four probes, using 43,801 input tokens, 760 output tokens and five tool calls at an estimated $0.05476. These timings show that optimizing local request handling alone cannot substantially reduce hosted response time. Hosted latency, cost per completed objective and speech transcription latency were not remeasured. The browser verifies the local product flow and loads the feedback display while the request is pending. Its timings are functional observations and are not a user-perceived latency study. Sandbox correctness is covered by the outage and receipt recovery exercise. [Hosted official search pilot](../stage5-official-search-1/report.md) · [Recovery protocol](../stage7-local-demo-1/report.md)

Operational logs record route patterns, method, status, elapsed time and input byte count. Worker logs give duration and outcome. Hosted text, search and embeddings report elapsed time and usage without recording citizen inputs. Use the deployed model rates and provider usage records for invoice estimates. User identities, document contents, request paths containing IDs, and transcript text do not appear in the polished local launcher’s standard access telemetry.

Reproduce with `python scripts/profile_product.py --root <checkout>` against the base `68b30da` and the polishing branch. The frozen core comparison used the same `core_cases.jsonl` dataset and matched the archived quality metrics. Run `python scripts/smoke_connected_journey.py`, `python scripts/check_demo_recovery.py`, and `python scripts/run_eval.py --dataset data/eval/core_cases.jsonl --compare-to experiments/results/baseline-v1-core/report.json --fail-on-case-error` for coverage beyond the isolated timing harness.

The production frontend build passed. The Edge smoke exercised desktop and mobile, including chat upload and confirmation, guided case preparation, PDF export, recorded replay, a simulated correction, and Marathi transcript review. The 200-test backend suite passed, followed by 51 targeted checks after the final request and response header changes. The frozen 160-case evaluation matched the archived quality metrics.
