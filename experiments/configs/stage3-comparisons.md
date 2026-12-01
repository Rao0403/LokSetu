# Stage 3 automated comparison protocol

This development and validation round covers the two supported Maharashtra services. The paid run excludes the locked release set. The fictional inputs and manually stated labels are in [stage3_comparison_cases.py](../../scripts/stage3_comparison_cases.py). The Stage 2 seed and planning pilots informed the fixtures and stay archived as separate regression records. The rules and factual notes are pinned by content hash. The replay clock is set to the original publication. Expiry and withdrawal are fixture conditions.

| Experiment | Cases and comparison | Primary checks |
|---|---|---|
| R6 | 24 scenarios, one rules-only run and two repeats each of model-only and hybrid extraction plus rules | Exact published-condition and year-applicability pair, false positive comparisons, final eligibility claims, missing-information overuse. Production extraction handles one contested field. The fictional citizen confirms only an exact extraction when the fixture calls for confirmation. |
| R7 | 12 three-check episodes, two repeats each of transcript and structured-case input | Latest confirmed value recovered, confirmation requested when appropriate, revoked facts discarded, and unnecessary questions. Both inputs reflect the same history. Structured facts are saved and reloaded through the actual case store. |
| R3 | 18 scripted three-checkpoint journeys, two repeats each of single RAG, bounded tool loop, fixed routing and model-assisted supervisor | Exact next action and all checkpoints correct per repetition, model/tool attempts, fallback, unsupported actions and latency. All arms use the same scoped corpus, eligible actions and read-only boundary. Single RAG receives one fixed evidence bundle. The loop can request case progress and evidence. Fixed chooses the local default. The supervisor uses production model-choice and specialist handlers. Citizen actions between checkpoints are fixtures. |
| R4 | All 54 checkpoints with identical scripted responses and a six-journey live check | Compare the action, outcome, specialist, tool calls and evidence references. Also replay provider outage, invalid choice and refusal. Both candidates use the same choice and specialist functions. Report live differences separately from deterministic replay parity because live responses are independently sampled. |
| R8 | Participant study deferred by the owner | Keep the participant tasks ready. Automated acceptance covers functionality. Usability findings require participant sessions. |

The evidence scope and action gates are shared. The experiment measures decision checkpoints, while case transition setup is scripted. Screening reports the published-condition comparison separately from confirmed academic-year applicability. All cases are English, all labels are structured, and there is no model grading. This round does not establish quality on held-out release cases.

## Run controls

- GPT-6 Luna, low effort. Zero SDK retries and zero embedding calls.
- Maximum model calls by experiment are R3 648, R4 36, R6 96 and R7 144, for 924 total. The supervisor skips single-action decisions. The tool loop stops when it has an answer or reaches its finite budget.
- Input envelopes including framing allowance are 6,000 tokens for R3/R4, 3,000 for R6, and 4,500 for R7. Output envelopes are 600, 512, and 512 respectively. Check the serialized request before dispatch and forward the output cap. Reserve the cost before each attempt against the cumulative USD 1.60 cap. The full planned reservation is USD 1.52664. Use USD 0.25 per million input and USD 0.50 per million output for the guard, retaining the reservation for uncertain calls. Estimate billed cost at standard uncached rates. [OpenAI pricing](https://developers.openai.com/api/docs/pricing)
- Archive the code revision, dependency versions, input digests, replay clock, sanitized ledger, per-case outcomes and aggregate results. Keep all failures and abstentions in the denominator.

Install `langgraph==1.2.24` in the evaluation environment. Run `python scripts/run_stage3_comparisons.py` for the offline checks. Add `--live` to start a paid run in a fresh results directory.
