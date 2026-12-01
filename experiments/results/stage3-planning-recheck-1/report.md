# Stage 3 scholarship checklist label recheck

The revised label passed **10 of 10** live planning scenarios on 1 December 2026 (IST), up from **8 of 10** in the [first run](../stage3-planning-check-1/report.md). Scholarship Documents went from **0 of 2** to **2 of 2**. All six controls passed again. The recheck met the frozen gate for using AI automatically when multiple applicable next steps exist.

The [recheck protocol](../../configs/stage3-planning-recheck.md) used the original matrix, order, action IDs, scoring, GPT-6 Luna settings and evidence publication. The only change to the model input was the scholarship action title. It now reads “Check the official scholarship document checklist and requirements for the academic year.” In both Documents repeats, the model chose that action and the documents specialist handled it. The other eight assisted choices matched the original results. The local planner matched 6 of 10 in each run when scored against the selected-focus labels.

Each live response chose an allowed action and finished on the expected case revision. The six controls covered pending confirmation, correction, conflicting status observations, an unverified Pune checklist, a changed notice and simulated provider failure. All control decisions stayed local.

Median recheck latency was **1.14 s** assisted and **6.80 ms** local. Assisted latency ranged from **0.74 s to 2.17 s**. The ten requests reported **1,534 input and 268 output tokens**. The estimated list-price cost was **USD 0.0002874** for the recheck and **USD 0.0005478** across both runs. The cumulative guarded total was **USD 0.00100425** against the **USD 0.25** cap. [OpenAI pricing](https://developers.openai.com/api/docs/pricing)

The improvement is consistent with the wording hypothesis on two repeated case states. Generalization to unseen cases and comparison with a deterministic policy that also uses the selected focus remain separate research questions. The next product change is the single **Get next step** entry point.

See the [run configuration](run.json), [paired turns](turns.json), [offline controls](controls.json), and [paid ledger](paid-ledger.json).
