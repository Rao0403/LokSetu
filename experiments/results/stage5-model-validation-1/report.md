# Stage 5 live model validation

This development smoke used GPT-6 Luna on three fixed public goal descriptions and three one-page synthetic PDFs. There were zero retries, web tool calls, or citizen records. The goal paths used fixed capability cards with reviewed, handoff-only and unknown branches. Discovery and live search were outside this run.

| Check | Result | Estimated standard-rate USD |
| --- | --- | --- |
| 5.6 hosted task graph | **3/3** model outputs passed the product graph validator. The supported graph retained case-before-review edges. The unsupported graph kept a verification task. The mixed graph kept the handoff-only branch independent. | 0.00027350 |
| 5.7 department execution | Deterministic approvals, idempotency, receipts and recovery were covered by the existing local R9 checks. | 0 |
| 5.8 hosted synthetic PDF extraction | **0/6** exact fields across three PDFs. Responses reported fields unavailable. The same local PDF templates yielded **6/6** exact fields through the product extraction path. | 0.00010710 |
| Total | Six requests, 1,101 input tokens and 541 output tokens. | **0.00038060** |

The goal sample tests that the hosted model can return a usable plan within constrained inputs. It does not measure model advantage or real-user task success. The PDF result measures this upload path and provider response. It does not isolate the failure to model behavior or establish general OCR performance. Local template extraction stays the default.

The estimate applies the published standard rates. Actual billing can vary with provider-side billing adjustments. [GPT-6 Luna pricing](https://developers.openai.com/api/docs/models/gpt-6-luna)

The sanitized ledger is in [paid-ledger.jsonl](paid-ledger.jsonl). Reproduce the local document cases with `python -m pytest -q backend/tests/test_document_vault.py`. A fresh paid rerun requires `python scripts/validate_stage5_models.py --output <new-path>` and an available evaluation budget.
