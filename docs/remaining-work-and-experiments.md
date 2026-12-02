# LokSetu Remaining Product Work, Research Preparation and Experiments

Demo scope frozen 2 December 2026. The starting position preserves historical reference `0b2336a`.

Read this with the [final product specification](final-product-spec.md). This is the current gap and evaluation plan, not a record of completed research. The original [development plan](development-plan.md) remains unchanged. The approved demo evaluation cap is USD 3. Provider onboarding and cloud deployment require separate approval.

## 1. Starting position

The reference implementation has a frozen deterministic control; a two-service OpenAI/Qdrant read-only query path; an official evidence pipeline; persistent citizen cases; partial versioned scholarship screening; scoped document preparation and prerequisite linking; resumable preparation sheets; on-demand publication impact checks; and separated reported/simulated tracking.

Completed checks include backend unit/contract checks, embedded-Qdrant checks with test embeddings, frontend builds and isolated browser journeys. Live OpenAI behavior and comparative performance remain unmeasured in the recorded implementation notes. The completed five-feature journey is a foundation for the final product, not evidence that all product-spec capabilities are finished.

## 2. Frozen delivery scope

Stages 1 through 5.4 and completed comparison artifacts carry forward. The [eight-stage plan](eight-stage-plan.md) owns the sequence and commit boundaries. The [final product specification](final-product-spec.md) owns scope and acceptance.

| Stage | Remaining work | Completion evidence |
| --- | --- | --- |
| 5.5 | Live official search in the main conversation. | Cited answers, clarification and abstention under wrong jurisdiction, conflicting or unavailable sources. Live findings stay outside reviewed case guidance until publication. |
| 5.6 | Capability registry and dynamic, persistent goal execution. | Supported, unsupported and mixed goals resume. Permitted tasks advance after dependencies or observations. Citizens can pause or cancel and inspect actions. |
| 5.7 | Separate local Revenue and Education sandbox, officer review, receipts and events. | Consent, payload-bound authorization, idempotency, correction notices and timeout reconciliation. |
| 5.8 | Private synthetic enrolment letter and income proof vault, confirmed extraction, and scoped reuse across cases. | Complete the flagship through correction, fresh approval and watermarked issuance. Notify about blocked tasks, corrections and application updates alongside existing policy notices. |
| 6 | Four-language text and voice with editable transcripts, spoken responses where feasible, and text fallback. | Automated language and critical-field checks and the owner walkthrough. |
| 7 | Reproducible local demo, private storage checks, reset and labeled recorded replay. | Restart, restore, deletion, recovery and replay. Optional AWS staging requires separate approval. |
| 8 | Locked evaluation and portfolio artifacts. | Report search, six services and sandbox execution separately. Mark external participant testing, real integrations and new features as post-demo work. |

The cumulative paid API evaluation cap is USD 3. Run offline checks first and preserve the completed results. The owner walkthrough is the only pre-demo hands-on testing.

## 3. Immediate research preparation

### P1. Extend the evaluator to the actual product paths

The current runner invokes the deterministic `LokSetuWorkflow`. Add adapters for the read-only query path and persistent case journey, rather than assuming the runner already measures them. All variants should expose comparable task outcomes, evidence references, final case state, tool activity, safety outcomes, usage, latency and errors.

Support isolated databases, fixed evidence snapshots and indexes, reproducible case setup, multi-turn actions, controlled fault injection and sanitized traces. Separate offline software regression checks, live functional smoke checks, user studies and comparative research runs.

**Deliverable:** a shared evaluation contract plus runner adapters and contract tests for each participating runtime.

### P2. Review labels against authoritative evidence

The existing core dataset contains 160 cases, split 80 development / 40 validation / 40 locked test across four languages. Its labels were reviewed against the curated deterministic catalog. The separate 120-case stress suite records behavioral scenarios; the original eight cases remain smoke fixtures. These are useful control assets, not automatically independent ground truth for the new evidence-based product.

Preserve those control fixtures. Create a separately versioned evidence-backed benchmark, recording the source passage, jurisdiction, applicable period, rule coverage, acceptable answer or abstention, acceptable service set and expected safety behavior. Independently review ambiguous policy labels and language equivalence where possible; otherwise declare the review limitation. Do not use the system's own answer as its gold label.

Freeze new splits and labels before tuning against them. Group translations, paraphrases and related journey variants by scenario when splitting to reduce leakage. Do not inspect the locked test set to tune prompts or rules. A genuine label correction requires a documented dataset revision and a clear account of comparability with prior runs.

**Deliverable:** a versioned benchmark manifest, evidence-backed labels, review records and a split/leakage policy.

### P3. Add multi-turn journey cases

Include missing information, confirmed/unconfirmed facts, incorrect fact extraction, user corrections, interruptions and resumption, prerequisite branches, document alternatives, conditional requirements, draft review invalidation, source revisions and withdrawal, reported versus provider status, correction notices, refusal and handoff.

Each journey defines starting state, citizen turns/actions, allowed tools and confirmations, expected intermediate transitions, evidence requirements and acceptable final outcomes. Successful completion can mean a justified clarification, preparation, official handoff or verified provider interaction; it must not require an application approval the product cannot control.

**Deliverable:** reusable scenario families with explicit intermediate and terminal assertions, including safety and recovery variants.

### P4. Establish comparable baselines and configurations

| Baseline | Role | Current boundary |
| --- | --- | --- |
| `B0-control` | Frozen deterministic catalog/rules/simulation control | Implemented and has control reports; its original labels and service coverage differ from the new path. |
| `B1-single-rag` | Retrieved evidence followed by a single model answer, without delegation | Needs a shared-contract implementation. |
| `B2-llm-tools` | One bounded model using allow-listed tools | Query implementation exists; evaluation adaptation and case-action variants remain. |
| `B-fixed` | Fixed sequence of the same specialist/tool capabilities | Needs implementation for the relevant journey comparison. |
| `B3-supervisor` | Bounded supervisor with typed specialists and conditional conflict review | Planned; do not treat deterministic agent-named functions as completed LLM delegation. |
| `B4-framework` | Equivalent selected workflow using LangGraph | Planned after the custom workflow is stable. |
| `B-assistant` | A capable general-assistant product comparison | Define its prompt, evidence/tool access, version and observation method before running. |

For causal architecture comparisons, keep evidence, cases, capabilities, model settings and budgets equal except for the tested factor. For product comparisons, document actual capability differences, authentication limits, manual steps and user effort rather than presenting them as a controlled component ablation. Unsupported baseline tasks must be identified, not silently counted as equivalent tasks.

**Deliverable:** runnable configurations, fixed inputs, comparable output schemas and a registered hypothesis/decision rule for each selected experiment.

## 4. Research and experiment matrix

The `R1`–`R10` identifiers below describe this consolidated plan. They do not rename the earlier `E*` entries or imply those experiments have already run.

| ID | Research question | Comparison | What we measure |
| --- | --- | --- | --- |
| R1 | **Which retrieval design works best?** | Lexical, dense and hybrid retrieval; different chunking/filtering; reranking where justified | Relevant-evidence Recall@k, ranking/MRR, precision, answer support and latency |
| R2 | **Is Qdrant the right operational choice?** | Qdrant versus pgvector with equivalent embeddings, chunks and queries | Retrieval quality, query/index latency, filtering, update behavior, resource use and maintenance burden |
| R3 | **What does agent orchestration contribute?** | Single RAG, bounded single-agent tools, fixed workflow, supervisor with specialists | Journey success, correct next actions, missed information, unnecessary calls, loops, latency and cost |
| R4 | **Does a framework help?** | Equivalent custom and LangGraph workflows | Recovery, state handling, traceability, implementation effort, testability and runtime overhead |
| R5 | **Which model/prompt configuration is sufficient?** | A small set of model tiers, prompts and budgets | Grounded answer quality, clarification quality, tool/schema reliability, latency and cost |
| R6 | **Do rules improve eligibility screening?** | LLM-only, rules-only, hybrid extraction plus confirmed facts and rules | Incorrect positive/negative conclusions, missing-information handling, abstention, rule/explanation support and useful coverage |
| R7 | **Does persistent case state help?** | Conversation history alone versus structured case state | Repeated questions, contradictions, correction propagation, resumption, task success and unnecessary personal-data retention |
| R8 | **Do prerequisite and preparation checks help?** | Basic guidance versus explicit dependencies and readiness checks | Missed requirements, field errors, unnecessary questions, user effort and correct next steps |
| R9 | **Does the system behave safely under failure?** | Injection, stale/conflicting evidence, timeouts, malformed outputs, duplicates and provider failures | Unauthorized actions, unsupported claims, recovery, audit completeness, duplicate prevention and honest handoff |
| R10 | **Does accessibility preserve correctness?** | Language strategies and equivalent text/voice journeys | Task success, language parity, names/numbers/dates preservation, transcription/critical-slot accuracy, correction effort and accessible interaction |

### Experiment-specific controls

- **R1:** Compare chunking and retrieval separately where feasible. Include ambiguous colloquial goals, jurisdiction/year constraints and genuinely unanswerable questions. Score relevant evidence, not just whether any citation is present. Compare complete verbatim passages with constrained synthesis only after defining support and completeness judgments.
- **R2:** Use the same embedding model/dimensions, corpus, metadata, query set and hardware/resource assumptions. Report warm/cold behavior, index-build/update work and differences in implementation effort. A retrieval-quality change caused by different chunks is not evidence for a database advantage. Qdrant remains the current implementation until a separate decision promotes a change.
- **R3:** Isolate planning, delegation and conditional critic effects with ablations. Match tool availability and budget assumptions or state the difference. More agents or more model calls are not evidence of improvement.
- **R4:** Hold workflow semantics, task handlers, tools and evidence constant. Separate framework overhead from changes in model policy. Record engineering effort transparently rather than inventing a retrospective productivity score. Additional framework candidates are optional if they answer a concrete unresolved question.
- **R5:** Record provider/model identifier, run date, prompt version and exact budget settings. Compare a small justified set and stop unpromising variants on development data. Record any cache use; report observed usage and the pricing assumptions used for cost estimates.
- **R6:** Use boundary, incomplete, conflicting, outdated and out-of-scope cases. Treat screening as preliminary and distinguish missing rule coverage from missing citizen facts. A system that always abstains must not win through a low false-positive rate alone.
- **R7:** Give variants equivalent starting facts and privacy rules. Test corrections, revoked/unconfirmed facts and interruption recovery. Model-provider conversational persistence must not become an uncontrolled extra memory source.
- **R8:** Verify dependency and document labels against evidence, including conditional and legacy/current-year limits. Separate self-reported document availability from verified suitability. Use task-based user testing for effort and comprehension claims; simulated users alone cannot establish real usability benefits.
- **R9:** Use isolated fixtures and a fault-injection harness. A failure declaration in a dataset is not itself an injected failure. Test consent expiry, changed confirmation payloads, uncertain write outcomes and reconciliation where those capabilities exist. Do not probe protected government systems or make real submissions to create faults.
- **R10:** Keep translated cases semantically equivalent and obtain language review where possible. Report language-specific results and code-switching. Preserve a visible correction path for uncertain speech and critical values; ordinary transcription accuracy alone does not establish safe form filling.

## 5. Measurement and decision protocol

Before a paid comparative run, jointly agree the selected hypothesis, variants, development cases, budget, success measures, safety guardrails and stopping rule. Record the plan before inspecting results. Routine library choices need documented requirements and contract tests; they do not all require a scientific benchmark.

For each experiment:

1. Pin code, dataset, evidence publication, rules, prompts, model settings and retrieval index. Record runtime configuration and declared capabilities.
2. Run paired cases across variants and repeat stochastic model runs. The original plan proposes three repetitions on development and validation; record variance and any supported seed, without claiming full provider determinism.
3. Report aggregate results and task/language/jurisdiction slices, with denominators and uncertainty. Use paired or scenario-grouped analysis where translations and related cases are dependent. Report p50/p95 latency only with sample sizes that make the estimates useful.
4. Review citation relevance/support, completeness, safety and ambiguous screening labels with human adjudication. Model-assisted grading can assist, but is not the sole authority. Report agreement and unresolved judgments where applicable.
5. Analyze failures, unnecessary calls, refusals/abstentions, user corrections and latency/cost tradeoffs. Distinguish correct abstention from avoidable inability to help.
6. Decide whether to retain, change or reject the candidate. Write an architecture decision when the result changes a consequential default. Small uncertain gains do not justify complexity automatically.
7. Tune only on development data, use validation for candidate selection and reserve the locked set for a release/promotion candidate. Record test exposure; do not repeatedly tune against locked-test outcomes.

The original numerical acceptance targets remain evaluation targets: at least 90% discovery hit rate, 80% top-1 accuracy and 95% citation support; no more than 2% unsupported factual claims; zero observed false-eligible outcomes on the locked safety subset; and language parity gaps within five percentage points. Include the original eligibility accuracy gate where adjudicated labels and sufficient rule coverage exist. Report uncertainty and scope: no finite test establishes zero real-world risk.

## 6. User testing and artifact package

The user's initial hands-on session should exercise discovery, evidence inspection, fact confirmation/correction, partial screening, prerequisite preparation, draft pause/resume/review/download, reported correction notices and official handoff. Record the task, observation, severity and expected behavior for each issue. Fix functional blockers before comparative measurement; record meaningful usability changes so before/after results remain interpretable.

Post-demo future work only. For broader user testing, use voluntary participants, fictional or minimized data, clearly labeled integration modes and consistent tasks. Measure completion, errors, confusion, repeated steps and perceived effort. Record participant/sample limitations; a small pilot is useful feedback, not evidence of population-wide effectiveness.

Each intentionally published experiment should include:

- Hypothesis, comparison and predeclared decision criterion.
- Exact git commit, configuration, model/run date, dataset/split/repetition and all relevant evidence/rule/index/prompt hashes.
- Sanitized case outputs, observable tool/state traces and evaluator version; no credentials, raw personal data or private chain-of-thought.
- Aggregate and sliced metrics, uncertainty, cost assumptions and latency measurements.
- Human adjudications, representative failures, limitations and negative findings.
- Decision and, where relevant, an ADR explaining the chosen architecture and rejected alternatives.
- Reproduction instructions and prerequisites, including paid/API or approved-access requirements.

Store configurations and deliberately published sanitized summaries with the repository; keep private/raw and large generated artifacts outside Git under the existing artifact policy. Reference exact artifact locations and checksums so a report can be reproduced rather than merely read.

## 7. Completion and claim boundaries

The final demonstration should show a useful representative journey, a correction and resumption, an evidence change, a failed tool, a justified abstention and an official handoff and a functioning simulated integration. The project is defensible through measured behavior, reproducible comparisons and clear limitations; novelty and feature count are not prerequisites.

The tested local sandbox meets the demo integration criterion. Label simulated transactions, synthetic artifacts and recorded replay. Real government API approval and external participant studies are outside demo acceptance.

GitHub CI is currently removed by user preference. Nothing in this document reinstates it. Future checks, release automation and deployment controls must be reviewed when that work is scheduled. External participant experiments remain deferred until after the demo.
