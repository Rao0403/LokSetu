# Stage 3 live planning check

Compare the current local recommendation (case-plan GET) with model-assisted planning (POST) on isolated fictional cases. Use the unchanged Stage 3 implementation, the existing reviewed evidence bundle at its actual freshness, GPT-6 Luna at low reasoning effort, and the production 10-second assisted deadline and 256-token output limit. Freeze the cases and expected results before making paid calls.

| Service and case | Focus | Expected action | Repetitions |
|---|---|---|---:|
| Scholarship, conditions compared, confirmed 2026–27 year, empty draft | Documents | Verify academic-year requirements | 2 |
| Same scholarship state | Preparation | Fill in the preparation sheet | 2 |
| Same scholarship state | General | Fill in the preparation sheet | 1 |
| Satara income certificate, confirmed district and applicability answers, missing documents and empty draft | Documents | Review district documents | 2 |
| Same income-certificate state | Preparation | Fill in the preparation sheet | 2 |
| Same income-certificate state | General | Review district documents | 1 |

Run in the fixed mixed order in the runner. The local comparison uses precisely the same state. A model success requires the expected action, a valid model-assisted response, the intended specialist, and a case revision that stayed the same. Judge fallback separately from model success. The pilot gate for exercising AI automatically is at least 9 of 10 successes with at least one success in every service/focus combination, all local controls passing, no out-of-scope action, and no paid call on a mandatory step.

Offline controls cover a pending fact confirmation, a reported correction, conflicting status observations, an unverified Pune checklist, a changed evidence notice, and a simulated provider failure. The controls use a tripwire or scripted failure. No source is refreshed for the experiment. No personal data, embeddings, external tools, or government integrations are used.

The authorized cap is USD 0.25. Use at most ten attempts, with no provider retries. Reserve USD 0.000864 before each request, using at most 2,944 input tokens at USD 0.25 per million (the conservative 12-hour cache-write rate) and 256 output tokens at USD 0.50 per million. Record known usage and retain the full reservation for each uncertain attempt. Use standard pricing to estimate billed cost where usage is available. [OpenAI pricing](https://developers.openai.com/api/docs/pricing)

This is a functional check of constrained selection with two fixture states and a handful of repeat runs. It cannot establish broad planning accuracy or a multi-agent advantage.
