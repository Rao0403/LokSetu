# Stage 3 live planning check

On 1 December 2026 (IST), GPT-6 Luna at low reasoning effort matched **8 of 10** expected next steps. The current local planner matched **6 of 10** when scored against the same selected-focus labels. The assisted path missed the frozen promotion threshold of at least 9 of 10 and at least one success in each service/focus combination. Keep automatic use pending a successful recheck.

The [frozen protocol](../../configs/stage3-planning-check.md) compared GET and POST on the actual case-plan router using the same fictional state for each pair. The local route always used its configured default. The assisted route received the selected focus and two allowed action labels. Each paid call used the production timeout and output limit. All ten live responses produced an allowed action and reached a specialist with the expected case revision.

| Service | Focus | Expected step | Local | Assisted |
|---|---|---|---:|---:|
| Scholarship | Documents | Verify the requirements for the academic year | 0/2 | 0/2 |
| Scholarship | Preparation | Fill in the preparation sheet | 2/2 | 2/2 |
| Scholarship | General | Fill in the preparation sheet | 1/1 | 1/1 |
| Satara income certificate | Documents | Review the district checklist | 2/2 | 2/2 |
| Satara income certificate | Preparation | Fill in the preparation sheet | 0/2 | 2/2 |
| Satara income certificate | General | Review the district checklist | 1/1 | 1/1 |

Both scholarship Documents runs selected the preparation sheet. The allowed alternative was labeled “Verify the requirements for your academic year.” That title does not mention documents or checklists. One hypothesis is that the model could not reliably connect that label to the selected focus. A follow-up should test a clearer label or a short task description against the same cases before considering default activation.

All six offline controls passed. Pending confirmation, a reported correction, conflicting status observations, an unverified Pune checklist and a changed evidence notice took their local paths without initializing the model. A simulated provider outage returned the local recommendation. The application revision remained unchanged on all scored and control runs.

Median request latency was **6.73 ms** for the local route and **2.16 s** for the assisted route. Assisted requests ranged from **1.34 s to 7.56 s**. Ten attempts reported 1,509 input and 219 output tokens. Estimated list-price cost was **USD 0.0002604** at the standard input and output rates. The guarded total was **USD 0.00048675**, against the USD 0.25 cap. Cost is calculated from API usage. [OpenAI pricing](https://developers.openai.com/api/docs/pricing)

This check used two case states with repeats and a local planner that was unaware of the focus selection. The difference measures focus matching on these fixtures. It does not establish a general AI planning advantage or compare AI against a focus-aware deterministic policy.

Artifacts record the [run configuration](run.json), [paired turns](turns.json), [offline controls](controls.json), and [paid ledger](paid-ledger.json).
