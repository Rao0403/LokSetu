# LokSetu Research and Experiment Plan

This document records the earlier research design. See the consolidated [remaining-work and experiment plan](remaining-work-and-experiments.md) for the current dataset status, new-runtime evaluator preparation and experiment protocol. In particular, the eight-case smoke set mentioned below has since been supplemented by 160 core and 120 stress cases; their curated-control labels still need separate evidence-based review for the new journey. No planned comparison below should be read as a completed result.

## Research Position

The project will make engineering claims only when they are supported by reproducible comparisons. The deterministic v1 workflow is a baseline, not a result to be assumed superior. Each experiment changes one major factor where possible and records the exact data, code, model, prompt, retrieval index, rules, and runtime configuration.

## Baselines

1. `B0-current`: the existing deterministic router, catalog search, rule engine, form agent, and simulated adapter.
2. `B1-single-rag`: one model call over retrieved service evidence with no specialist delegation.
3. `B2-llm-tools`: one model with allow-listed tools and a bounded loop.
4. `B3-supervised-multi-agent`: the target supervisor and specialist workflow.
5. `B4-framework-runtime`: an equivalent workflow implemented in one selected orchestration framework, only after the custom baseline is stable.

Every baseline must expose the same external contract and return the same trace and evaluation fields.

## Experiment Matrix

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

The current eight cases are smoke tests. The research dataset should grow into a stratified set covering:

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

