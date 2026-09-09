# LokSetu Delivery Roadmap

## Execution Strategy

Development and research should proceed alongside each other in short vertical slices. Experimenting before there is a realistic product would measure toy behavior. Building the product without a frozen baseline would make architecture claims impossible to defend. The working rule is:

> Every product capability gets an interface, a baseline implementation, an experiment, and an acceptance gate before it becomes the default path.

The current deterministic workflow is the control system. It stays runnable while the LLM workflow is introduced behind a feature flag.

## Starting Point

The v1 repository already provides:

- A FastAPI API and React workbench.
- A 24-record curated service catalog.
- Keyword retrieval and Qdrant-ready indexing.
- Deterministic eligibility and form validation.
- Simulated submission and tracking adapters.
- SQLite audit events.
- A small evaluation harness and gold query set.

Its main limitation is that the catalog is manually curated, the workflow is deterministic, and transactions are simulated.

## Phases

### Phase 0: Product contract and research foundation

Deliverables:

- Product contract, architecture target, integration policy, and experiment protocol.
- Frozen `baseline-v1` evaluation snapshot.
- Dataset schema for source evidence, cases, tool traces, and adjudicated labels.
- Evaluation outputs stored with model, prompt, catalog, rules, and code versions.

Exit gate: a new experiment can be run against the same cases and compared with the current workflow without changing the evaluator.

### Phase 1: LLM read-only vertical slice

Deliverables:

- Provider-neutral model gateway with structured output and token/cost telemetry.
- LLM intent extraction and clarification proposal.
- Read-only tool calling for catalog search, service details, and source retrieval.
- Grounded answer generation that cannot cite an unreturned source.
- Deterministic fallback to the current workflow on model, schema, or budget failure.

Experiment: fixed workflow versus LLM-assisted discovery and answer composition.

Exit gate: no regression in service discovery, citation presence, or audit coverage; invalid tool calls are rejected and recoverable.

### Phase 2: Supervisor, planning, and bounded delegation

Deliverables:

- Explicit case state and task protocol.
- Supervisor that plans a bounded sequence of specialist tasks.
- Specialist delegation for research, eligibility, documents, and forms.
- Conflict resolution policy: clarify, abstain, or escalate; never silently select a risky result.
- Trace viewer showing plan, tasks, tool calls, observations, and final state.

Experiments: single-agent tool use versus specialist workflow; fixed graph versus model-selected next step; different step and tool budgets.

Exit gate: planning improves task completion or information completeness without exceeding agreed latency, cost, loop, and safety thresholds.

### Phase 3: Live official-source retrieval

Deliverables:

- Source connector interface for official HTML, PDF, open-data, and approved API sources.
- Fetch jobs with rate limits, robots and terms review, retries, content hashes, and timestamps.
- Evidence extraction into versioned service records with page/section references.
- Human review queue for changed eligibility, document, deadline, and application information.
- Hybrid retrieval: metadata filters plus lexical and dense search, with reranking only when evaluated.

Experiments: keyword versus dense versus hybrid retrieval; record versus section chunks; stale-source detection; multilingual retrieval methods.

Exit gate: every production answer has retrievable evidence and a source freshness state; changed records cannot silently replace reviewed rules.

### Phase 4: Eligibility, forms, and consented documents

Deliverables:

- Policy/rule versioning and effective dates.
- Structured extraction of facts from conversation with user confirmation for sensitive values.
- Deterministic rule evaluation with evidence links and abstention.
- Schema-driven form drafts and field-level validation.
- Consent ledger and a document-provider adapter, initially targeted at an approved DigiLocker or equivalent integration.

Experiments: LLM-only versus deterministic-only versus hybrid eligibility; extraction accuracy by language; document retrieval impact on completion; consent failure handling.

Exit gate: the system never treats an LLM claim as the eligibility authority and never shares a document without an auditable consent event.

### Phase 5: Real application and tracking integrations

Deliverables:

- Typed adapter contract shared by simulated, sandbox, and real providers.
- One provider-approved application or status integration for a narrowly scoped service.
- OAuth or provider-approved authentication, secret management, idempotency keys, timeout handling, retries, and reconciliation.
- Submission preview and explicit confirmation screen.
- Official portal handoff for all unsupported services.

Experiments: simulated versus sandbox versus real adapter behavior; retry and idempotency correctness; tracking freshness; failure and partial-success recovery.

Exit gate: at least one non-simulated integration works under provider rules, while all other services remain safe and clearly labelled as handoff or simulated.

### Phase 6: Multilingual, voice, and final portfolio polish

Deliverables:

- Speech-to-text and text-to-speech behind language-specific interfaces.
- Evaluation of meaning preservation, names, numbers, dates, and documents across languages.
- Deployment, observability, redacted trace samples, architecture diagram, experiment report, and demo scenarios.
- Security and privacy review, runbook, limitations, and reproducible setup.

Exit gate: the final demo shows successful journeys, abstentions, source changes, failed tools, consent, and official handoff, backed by quantitative results.

## Dependency Order

The product should progress in this order: typed tools and case state, LLM read-only use, bounded planning, live source evidence, deterministic policy integration, consented documents, one approved transaction integration, then voice and broadening. Real government access is an external dependency and must not block the simulated journey or research track.

