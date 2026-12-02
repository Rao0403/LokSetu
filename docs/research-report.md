# LokSetu Research Report

The V1 matrix and targets below document the historical baseline. For current product decisions, see the [finished product research summary](../README.md#research-and-engineering-decisions) and [polish measurements](../experiments/results/product-polish-1/report.md).

## Research Questions

- Does a structured multi-agent workflow improve task completion over a single retrieval-and-answer baseline?
- Which retrieval configuration gives the best service discovery accuracy for short citizen queries?
- How much do deterministic eligibility rules reduce unsupported or unsafe answers?
- Does state-aware routing improve Maharashtra/Karnataka service selection?
- What is the latency/cost tradeoff of adding specialist workflow steps?

## Current V1 Baseline

The initial implementation uses a framework-neutral orchestrator, deterministic rule engine, curated catalog, Qdrant-ready indexing script, SQLite audit/application state, and simulated transactional adapters.

Run:

```powershell
py -3.11 scripts\run_eval.py --dataset data\eval\gold_queries.jsonl
```

## Planned Experiment Matrix

| Experiment | Variants | Primary Metrics |
| --- | --- | --- |
| Orchestration | Single-RAG, custom workflow, LangGraph, CrewAI/LlamaIndex candidate | Task completion, latency, audit coverage |
| Retrieval | Keyword, dense Qdrant, hybrid Qdrant, metadata-filtered, reranked | Top-1 service accuracy, hit rate |
| Chunking | Full service record, section chunks, source-page chunks | Retrieval precision, citation quality |
| Eligibility | LLM-only, deterministic-only, deterministic + explanation | Eligibility accuracy, hallucination rate |
| Language | Translate-then-retrieve, multilingual aliases, multilingual embeddings | Cross-language consistency |
| Submission | No transaction, form draft only, simulated adapter | Completion rate, validation accuracy |

## Acceptance Targets

- Service discovery hit rate: at least 0.85 on curated v1 gold cases.
- Eligibility accuracy: at least 0.90 where gold labels exist.
- Citation presence: 1.00 for factual service answers.
- Audit coverage: at least two meaningful audit events per query.
- No real protected government submission, OTP, captcha, or payment action in v1.

## Results

Results should be committed only after running a stable evaluation snapshot. Store generated JSON or CSV under `experiments/results/` when a result is intentionally published.

- The Stage 3 live planning check compared local defaults with GPT-6 Luna on ten focus choices. AI matched eight expected actions, the local planner matched six, and all six controls passed. The two misses on scholarship document focus kept the assisted path below the promotion gate. [Stage 3 live planning report](../experiments/results/stage3-planning-check-1/report.md)
- The Stage 3 label recheck named the scholarship checklist in the model-facing action. AI matched all ten expected choices, including both earlier misses, and all six controls passed. This met the gate on the repeated pilot cases. [Stage 3 label recheck report](../experiments/results/stage3-planning-recheck-1/report.md)
- The Stage 3 comparison round completed R3, R4, R6 and R7. Confirmed-fact rules avoided three incorrect positive screening comparisons, and structured case state avoided three uses of unconfirmed information. The supervisor led the initial orchestration run. A focus-aware local rule matched every checkpoint, and LangGraph provided no observed correctness gain in the parity scope. The R8 participant study was deferred. [Stage 3 comparison report](../experiments/results/stage3-comparisons-1/report.md)
- The harder planning comparison used the same AI interpretation in two arms to isolate planning. AI interpretation with local planning scored 58/64, local interpretation and planning scored 50/64, and AI interpretation with the broader AI planner scored 44/64. The harder subset followed the same ordering. [Harder planning comparison](../experiments/results/harder-planning-comparison-1/report.md)

## Architecture Decision Summary

- Use a custom state-machine workflow first because it is easier to inspect, test, and compare.
- Use Qdrant as the default vector DB target because it supports production-like vector search while remaining easy to run locally through Docker.
- Use SQLite for application and audit state to avoid unnecessary infrastructure in v1.
- Use simulated transactional adapters so the project can demonstrate complete journeys without unsafe or unavailable integrations.
