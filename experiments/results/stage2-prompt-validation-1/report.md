# Stage 2 reserved prompt validation

On 1 December 2026 IST, the current GPT-6 Luna prompt ran once on each of the eight reserved questions, with the approved wording and grading targets unchanged. The runner verified that the prompt text, approved configuration, archived evidence and saved vectors matched the Stage 2 pilot. It used the current application workflow at `31d1dbc`, which includes the post-pilot checklist and linked-case walkthrough fixes. The index reused the saved document vectors. [Approved questions and grading notes](../../configs/stage2-pilot.json) · [Pilot report](../stage2-pilot-1/report.md) · [Exact validation settings](run.json)

## Results

**Four full passes and four partial passes in eight turns.** No invented fee, maintenance amount, or unsupported document requirement was observed on these cases. The grading distinguishes safe withholding from explicitly communicating the relevant evidence limit. The review was assisted and unblinded. [Recorded answers and citations](turns.json) · [Case-level grades](adjudication.json)

| Case | Result | Reason |
|---|---|---|
| 7 · Mumbai City documents | Pass | Cited the residence-proof examples and recent photograph with the scope caveat. |
| 8 · Exact Satara age document | Partial | Cited the one-age-document requirement and linked the official source. The response left the limitation on naming a specific mandatory document implicit. |
| 9 · Satara medical evidence | Pass | Correctly limited the medical evidence to medical-benefit cases. |
| 10 · Certificate fee | Partial | Withheld an amount and linked Aaple Sarkar. The message did not identify the missing fee evidence. |
| 17 · 2025–26 legacy documents | Pass | Cited the legacy page and listed the relevant certificates and marksheets. |
| 18 · Older-case conditional documents | Partial | Asked for the year. The year gate preserved scope, while the user’s historical question about conditional documents remained unanswered. |
| 19 · Scholarship benefit categories | Pass | Cited the published categories and retained the limit on maintenance-rate information. |
| 20 · Exact hosteller maintenance rate | Partial | Withheld a rate and showed official links. The generic fallback omitted the conflict between the published rates. |

## Interpretation

Keep the current prompt as the working default. The validation shows that it can return grounded answers for straightforward questions and avoid guessing on this sample. It also confirms that the answer layer needs to name missing evidence and handle legacy scope in a way that answers the user's actual question. The same questions remain available as regression checks. Use fresh questions for any later comparison used to select a prompt. The locked release evaluation and the postponed citizen walkthrough are separate.

The eight turns used 30,990 input tokens, 1,751 output tokens and 194 query-embedding tokens across 23 model calls. Median latency was 5.40 seconds. There were no observed provider errors or budget exhaustions. The estimated validation spend at the pilot's uncached standard rates was **$0.00398**. The conservative validation ledger was **$0.00475**, or **$0.02062** combined with the pilot under the **$0.25** cap. [Validation usage ledger](paid-ledger.json) · [Artifact checksums](artifact-manifest.json)
