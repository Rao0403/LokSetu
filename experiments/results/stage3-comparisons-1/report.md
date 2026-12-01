# Stage 3 comparison results

Run on 1 December 2026 (IST) against two Maharashtra services using fictional fixtures, the reviewed publication at a pinned replay clock and GPT-6 Luna at low reasoning effort. The [protocol](../../configs/stage3-comparisons.md) and case labels were frozen at `a88ec90`. There was no model grading, embedding call, government provider call or release-set exposure. The paid ledger reconciles **524 model calls**, estimated **USD 0.0227378**, and a **USD 0.0439835** guarded total against the **USD 1.60** approved cap. All 524 calls reported usage. Reservations protect against unknown usage. The estimate uses standard uncached rates. [OpenAI pricing](https://developers.openai.com/api/docs/pricing)

| Experiment | Paid calls | Estimated USD |
|---|---:|---:|
| R6 screening | 96 | 0.0049089 |
| R7 persistence | 144 | 0.0051183 |
| R3 orchestration, including label diagnostic | 276 | 0.0124785 |
| R4 framework parity | 8 | 0.0002321 |
| R8 participant study | 0 | 0 |
| **Total** | **524** | **0.0227378** |

## R6 screening

| Variant | Exact outcomes | Incorrect “published conditions met” | Final eligibility claims |
|---|---:|---:|---:|
| Rules over confirmed facts | 24/24 | 0 | 0 |
| Model extraction plus confirmation and rules | 48/48 | 0 | 0 |
| Model-only comparison | 45/48 | 3 | 0 |

The model-only arm marked the published conditions as met on one repeat with missing income and both repeats with unconfirmed residence. In each it still marked the academic year as requiring official verification. The hybrid arm permitted a fictional confirmation only when the contested field matched exactly. This supports keeping the existing deterministic screening and confirmation gate on these cases. The result does not evaluate how reliably real citizens detect an incorrect extraction.

The first run’s byte-based size guard stopped 42 model-only rows before API dispatch. The original rows are preserved. The [completion record](r6-completion/run.json) raised the R6 input reservation from 3,000 to 4,000 while keeping the payloads and the cumulative cap. Only the undelivered requests were sent. Scores use the completed results. No originally metered row was repeated. The completion procedure was frozen at `8eb1e19`.

## R7 case persistence

| Variant | Correct checks | Complete three-check episodes | Used an unconfirmed value |
|---|---:|---:|---:|
| Conversation history | 68/72 | 20/24 | 3 |
| Structured case facts | 72/72 | 24/24 | 0 |

Transcript-only misses appeared after an unconfirmed income correction (twice), an unconfirmed academic-year change, and an income statement offered without confirmation. In the last case it asked again where it should have asked for confirmation. The structured arm used actual case-store writes and reloads. Both representations reflected the same fictional fact history. This is evidence for preserving confirmation state in the case record. Privacy, memory under long conversations, and user effort were outside this comparison.

## R3 orchestration

| Variant | Correct checkpoints | All three checkpoints correct | Correct when multiple actions applied | Model calls |
|---|---:|---:|---:|---:|
| Fixed local default | 102/108 | 30/36 | 14/20 | 0 |
| Single RAG evaluation arm | 102/108 | 30/36 | 14/20 | 108 |
| Bounded tool-loop evaluation arm | 102/108 | 30/36 | 14/20 | 108 |
| Supervisor with specialists | 108/108 | 36/36 | 20/20 | 20 |

The supervisor resolved 88 single-action checkpoints locally. The tool loop went straight to a decision on every scored checkpoint. Its optional evidence and progress reads were verified offline. The shared action gate constrained all arms. These are scripted decision checkpoints, so three correct checks do not establish autonomous completion of a live journey.

An action-title diagnostic frozen at `fb946ac` used the supervisor’s clearer checklist label in both baseline model prompts and reran only the multiple-action checkpoints. Single RAG and the tool loop each improved to **16/20**. A simple local rule that chooses the available specialist matching the selected focus scored **54/54** (including **10/10** multiple-action checkpoints) in one deterministic pass. It used zero model calls. The protocol’s fixed default ignores focus, so beating it does not show that AI adds value over a focus-aware rule. Keep the current product default until a decision is made on this finding. A later comparison should include cases where focus and case evidence interact and both actions retain meaningful tradeoffs.

## R4 framework parity

Custom and LangGraph matched on **216/216** scripted replay pairs. That includes ten checkpoints per injected fault that actually invoked a planner, for provider unavailability, invalid choice and refusal. The remaining fault fixtures exercised the local skip. Both matched **18/18** checkpoints in the separately sampled live smoke check. Four pairs admitted a model call on each side. The median offline decision and dispatch time was **0.024 ms** for the custom code and **0.896 ms** for LangGraph in this small local evaluation. Shared state, policies and specialists account for the observed behavior. Durability, deployment and recovery after process restart were outside the wrapper comparison. The evidence favors keeping the custom runtime for this scope.

## R8 preparation

The owner deferred the participant study. The [task sheet](../../configs/stage3-r8-participant-tasks.md) is ready for later sessions. The existing desktop and mobile smoke test passed, including the linked case, draft review, resumption, correction and handoff. All 128 backend tests passed. These functional checks provide no participant observations.

## Reproducibility

- [Run settings and input hashes](run.json), [reconciled analysis](analysis.json), and [artifact checksums](artifact-manifest.json)
- [Primary ledger](paid-ledger.jsonl), [screening completion ledger](r6-completion/paid-ledger.jsonl), and [matched-label diagnostic ledger](r3-label-check/paid-ledger.jsonl)
- [Screening initial rows](r6-results.json), [completed screening rows](r6-completion/r6-results.json), [case persistence rows](r7-results.json), [orchestration rows](r3-results.json), and [framework parity replay](r4-offline-parity.json)

Run `python scripts/summarize_stage3_comparisons.py experiments/results/stage3-comparisons-1` to reconstruct the aggregate results and check counted usage.
