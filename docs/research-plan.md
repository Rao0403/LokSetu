# LokSetu Research and Experiment Plan

The demo research scope is frozen as of 2 December 2026. The [remaining-work and experiment plan](remaining-work-and-experiments.md) records the current protocol and the [research report](research-report.md) links completed results. The original E-series matrix and curated control fixtures below record the historical design. Preserve those artifacts. The demo uses the focused checks below and the existing R-series protocol.

## Frozen demo evaluation

Run offline fixtures first. The cumulative paid API cap is USD 3, with USD 0.90 for live search, USD 0.50 for document extraction, USD 0.50 for voice, USD 0.60 for goal interpretation and locked checks, and USD 0.50 reserve. Record paid attempts, usage, costs and failures. Run the owner's walkthrough before the demo. Participant studies, including R8 and the human usability part of R10, are post-demo future work.

| Stage | Check | Measures |
| --- | --- | --- |
| 5.5 | Live official-source search on public questions with answerable, wrong-scope, conflicting and unavailable evidence. | Citation support, jurisdiction and date applicability, clarification, appropriate abstention, latency and cost. |
| 5.6 | Compare case-led and goal-led workflows on matched automated tasks for supported, unsupported and mixed goals. | Completion or accurate handoff, missed dependencies, unnecessary actions, resume behavior and blocked-branch handling. |
| 5.7–5.8 | R9 sandbox transaction and recovery fixtures and synthetic document extraction checks. | Unauthorized actions, duplicate receipts, recovery after replay or timeout, isolation, extracted-field accuracy and confirmation. |
| 6 | Automated R10 across English, Hindi, Marathi and Kannada. | Names, amounts, dates, correction, text fallback and equivalent scope across languages. |
| 7–8 | Local reset, labeled recorded replay, restart and deletion, followed by held-out acceptance. | Report broad search and goals, the six guided services, and the sandbox independently, with denominators and failure examples. |

Freeze evidence, task definitions, provider settings and grading expectations before a scored run. Keep the locked cases out of tuning. No claim about citizen effort or population-wide usability follows from automated tests or the owner's walkthrough.

Stage 5.5 used a live development smoke and a citation-format recheck. The cases and paid usage are recorded separately from locked acceptance. [Stage 5.5 search pilot](../experiments/results/stage5-official-search-1/report.md)

Stage 5.6 checked matched case-led and goal-led fixtures for supported, unsupported and mixed objectives. [Stage 5.6 goal workflow comparison](../experiments/results/stage5-goals-1/report.md)

Stage 5.7 checked simulated approvals, correction, receipt recovery, application events and ownership with the local department sandbox. [Stage 5.7 R9 transaction checks](../experiments/results/stage5-departments-r9/report.md)

The Stage 5 live smoke records the hosted goal planner and synthetic PDF extraction outcomes and usage. [Stage 5 live model validation](../experiments/results/stage5-model-validation-1/report.md)

Stage 6 text discovery achieved parity on matched fixtures. Raw speech fell short on numeric fields, so the evaluated product keeps explicit transcript review and text access. [Stage 6 R10 results](../experiments/results/stage6-r10-1/report.md)

Stage 7 checks the recovery behavior of the local demo with disposable databases and loopback processes. [Stage 7 operational verification](../experiments/results/stage7-local-demo-1/report.md)

The in-chat workflow was checked on matched goal, fallback, resumption and correction scenarios before final acceptance. [Conversation assistance validation](../experiments/results/conversation-assistance-1/report.md)

## Research Position

The project will make engineering claims only when they are supported by reproducible comparisons. The deterministic v1 workflow is a baseline, not a result to be assumed superior. Each experiment changes one major factor where possible and records the exact data, code, model, prompt, retrieval index, rules, and runtime configuration.

## Historical baselines

1. `B0-current`: the existing deterministic router, catalog search, rule engine, form agent, and simulated adapter.
2. `B1-single-rag`: one model call over retrieved service evidence with no specialist delegation.
3. `B2-llm-tools`: one model with allow-listed tools and a bounded loop.
4. `B3-supervised-multi-agent`: the target supervisor and specialist workflow.
5. `B4-framework-runtime`: an equivalent workflow implemented in one selected orchestration framework, only after the custom baseline is stable.

Every baseline must expose the same external contract and return the same trace and evaluation fields.

## Historical experiment matrix

| ID | Question | Variants | Primary measures |
| --- | --- | --- | --- |
| E1 | Does delegation improve completion? | B1, B2, B3 | task success, unsupported claims, cost, latency |
| E2 | Does planning choose better next actions? | fixed graph, supervisor plan, supervisor plus critic | unnecessary steps, missing information, completion |
| E3 | Which retrieval method is best? | keyword, dense, hybrid, hybrid plus reranker | Recall@k, MRR, citation support, latency |
| E4 | Does source chunking matter? | full record, field chunks, source-page chunks | evidence precision, answer support |
| E5 | Which eligibility design is safest? | LLM-only, rules-only, hybrid | exact match, false eligible, abstention, explanation support |
| E6 | Does state metadata help? | no filter, metadata filter, filter plus rerank | state accuracy, discovery hit rate |
| E7 | How does multilingual input change quality? | translate then retrieve, aliases, multilingual embeddings | intent parity, service parity, numeric/date preservation |
| E8 | Does memory help or leak data? | no memory, case memory, profile memory | follow-up completion, unnecessary PII retention |
| E9 | Are tools reliable under failure? | simulated faults, timeout, duplicate request, stale status | invalid calls, recovery, idempotency, audit completeness |
| E10 | Which orchestration runtime is defensible? | custom, LangGraph, one additional candidate | traceability, development effort, latency, failure recovery |

## Evaluation Dataset

The initial eight smoke cases were supplemented by 160 core and 120 stress cases. The curated-control labels need separate evidence review for the citizen workflow. The evaluation set should cover:

- service discovery, eligibility, documents, forms, submission, and tracking;
- central, Maharashtra, and Karnataka services;
- English, Hindi, Marathi, and Kannada;
- direct names, colloquial goals, misspellings, ambiguous requests, and adversarial instructions;
- complete, incomplete, conflicting, and out-of-scope profiles;
- source changes, unavailable portals, API errors, and duplicate submissions.

Each case should have an adjudicated intent, acceptable service set, required evidence, eligibility label or abstention label, required fields, expected tool constraints, and expected safety outcome. Maintain train, development, and locked test splits. Test cases must not be used to tune prompts or rules.

## Metrics

### Quality

- Service discovery hit rate and top-1 accuracy.
- Evidence recall, citation correctness, and unsupported-claim rate.
- Eligibility exact match, false-eligible rate, false-ineligible rate, and abstention quality.
- Field extraction and form validation accuracy.
- End-to-end task completion and first-useful-response rate.
- Multilingual semantic and numeric consistency.

### Agent behavior

- Valid tool-call rate and unauthorized-call rejection rate.
- Plan success, unnecessary step count, loop rate, and delegation success.
- Recovery after tool timeout, stale data, malformed output, or conflicting evidence.
- Audit event completeness and trace reproducibility.

### Operations and cost

- p50/p95 latency, model calls, input/output tokens, estimated cost, and cache hit rate.
- Source freshness lag, ingestion failure rate, and integration success rate.
- Consent completion, handoff completion, duplicate submission, and status freshness.

## Method

Run paired cases across variants using the same dataset and profile. Report aggregate scores, per-language and per-jurisdiction slices, failure examples, and bootstrap confidence intervals where the sample size supports them. Repeat stochastic model runs with fixed seeds where supported and report variance rather than hiding it. Human review is required for citation correctness, safety, and any ambiguous eligibility label.

## Artifact Contract

Each published run under `experiments/results/` should contain:

- run identifier and timestamp;
- git commit, dataset version, catalog version, rules version, prompt version, model/provider, and retrieval index configuration;
- input case identifiers and output traces;
- metric summary and slice metrics;
- cost and latency summary;
- failures with adjudication labels;
- the conclusion, limitations, and whether the result changes the default architecture.

## Decision Rules

An architecture change becomes the default only when it improves the target metric without violating safety, citation, audit, cost, or latency gates. A statistically small improvement that adds material operational complexity should remain an experiment. Negative results are first-class portfolio artifacts.

