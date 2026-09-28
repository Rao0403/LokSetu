# LokSetu Continuous Development Plan

## Summary

Build one continuously evolving product rather than separate v1/v2 implementations. The existing deterministic system at `ac96d61` becomes the frozen `baseline-v1` control. Every major capability follows the same loop:

```text
contract → baseline → alternatives → experiment → decision → integration → regression
```

Development order:

```text
evaluation → official evidence → retrieval/RAG → LLM tools → orchestration
→ eligibility → documents/forms → integrations → multilingual → voice
→ AWS pilot hardening
```

Locked decisions:

- OpenAI first behind provider-neutral interfaces.
- OpenAI Responses API with strict function schemas and Structured Outputs, following [official function-calling guidance](https://developers.openai.com/api/docs/guides/function-calling).
- Balanced model policy: `gpt-6-luna` for routine work and `gpt-6-sol` for supervision/conflict resolution, both environment-configurable.
- Custom bounded supervisor first; equivalent LangGraph implementation used as the framework benchmark.
- Ten deeply grounded services before expanding the remaining catalog.
- 160 manually reviewed evaluation cases plus a separate 120-case stress suite.
- One approved sandbox or read-only government integration is required; production submission is not.
- Pilot-ready AWS deployment with authentication, privacy controls, monitoring, backups, and CI/CD.

## Architecture And Interfaces

Introduce a persistent `CaseState` containing the citizen goal, locale, consented profile facts, service candidates, selected evidence, eligibility result, form draft, plan, pending confirmation, integration state, and terminal status.

Add these public APIs while retaining `/chat` as a compatibility wrapper:

- `POST /cases` creates a citizen case.
- `POST /cases/{case_id}/messages` advances the workflow.
- `GET /cases/{case_id}` returns the current case view.
- `GET /cases/{case_id}/events` returns the redacted trace.
- `POST /cases/{case_id}/confirmations/{confirmation_id}` approves or rejects an external action.
- `DELETE /cases/{case_id}` deletes retained citizen data.
- Existing service, application, source, and tracking endpoints remain.
- Administrative endpoints handle source refresh jobs, evidence review, and rule publication.

Core types:

- `SourceDocument`: URL, publisher, jurisdiction, timestamps, hash, raw-object URI, fetch status.
- `EvidenceChunk`: source document, service, section/page, text, language, review status, embedding version.
- `EligibilityRule`: version, effective dates, deterministic condition, supporting evidence IDs, review status.
- `AgentTask` and `AgentResult`: specialist, objective, inputs, evidence, outcome, confidence, errors.
- `ToolCall` and `ToolResult`: schema version, authorization class, call ID, timing, redacted arguments/result.
- `TraceEvent`: case, actor, event type, model/config versions, evidence/tool references, latency and cost.

Tools are classified as `read`, `sensitive_read`, or `external_write`. Only the last two require consent or confirmation tokens. The supervisor is limited to eight steps, six tool calls, and a configurable interactive time/cost budget.

## Implementation And Commit Plan

### 1. Freeze The Control And Build Evaluation Infrastructure

Tag `ac96d61` as `baseline-v1`, preserve its behavior behind `LOKSETU_RUNTIME_MODE=deterministic`, and record its evaluation snapshot.

Commits:

1. `chore: freeze deterministic baseline and adopt continuous delivery roadmap`
2. `feat(eval): define versioned case trace and experiment schemas`
3. `feat(eval): add reproducible runners metrics and regression reports`
4. `test(eval): add 160 reviewed multilingual cases and locked splits`
5. `test(eval): add adversarial tool failure and safety stress suite`

Use 80 development, 40 validation, and 40 locked-test cases, balanced as 20/10/10 per language. The 120-case stress set remains separate. LLM variants run three repetitions on development and validation; locked tests run only for promotion candidates.

### 2. Build The Official Evidence Pipeline

Deeply ground these ten services: PM-KISAN, National Scholarship Portal, PM-JAY, PMAY-G, Maharashtra income certificate, Maharashtra caste certificate, MahaDBT scholarship, Karnataka income certificate, Karnataka caste certificate, and Gruha Lakshmi.

Fetch only permitted public content. Store raw HTML/PDF snapshots outside Git locally and in S3 on AWS; commit manifests, extracted reviewed evidence, and test fixtures. Dynamic or protected pages become manual-review or official-handoff sources.

Commits:

1. `feat(data): add source document evidence and review models`
2. `feat(data): add rate-limited fetch snapshot extraction and diff pipeline`
3. `feat(data): add HTML and PDF parsers with provenance preservation`
4. `data: publish reviewed evidence for ten representative services`
5. `feat(admin): add source freshness diff and evidence review workflow`
6. `test(data): add source connector parser and provenance fixtures`

Material changes to eligibility, documents, deadlines, or application procedures remain unpublished until reviewed.

### 3. Experiment With Retrieval And Select The RAG Stack

Create one retrieval interface used by keyword, Qdrant, and PostgreSQL implementations. Compare full records, semantic sections, and source-page chunks; lexical, dense, hybrid, and reranked retrieval; and metadata filtering by jurisdiction, state, service type, and language.

Commits:

1. `refactor(retrieval): introduce retrieval contract and lexical baseline`
2. `feat(retrieval): add OpenAI embeddings and Qdrant dense hybrid search`
3. `feat(retrieval): add PostgreSQL pgvector and full-text candidate`
4. `experiment(retrieval): compare chunking stores filters and reranking`
5. `feat(retrieval): promote selected retrieval configuration`
6. `docs(adr): record retrieval and vector store decision`

Select the highest-performing system meeting Recall@5, citation, and latency gates. If Qdrant and pgvector differ by less than two percentage points on Recall@5 and neither is at least 20% faster, prefer pgvector to reduce AWS operational complexity.

### 4. Add The LLM Gateway And Read-Only Tool Calling

Implement a provider-neutral model gateway with an OpenAI Responses API adapter, deterministic fake provider, strict Pydantic schemas, retries, timeout handling, refusal handling, usage telemetry, caching, and prompt/model versioning. API keys live only in environment variables locally and AWS Secrets Manager in deployment, following [OpenAI production guidance](https://developers.openai.com/api/docs/guides/production-best-practices).

Initial tools are read-only: service search, service details, official evidence search, document requirements, and clarification-state inspection.

Commits:

1. `feat(llm): add provider-neutral gateway and OpenAI Responses adapter`
2. `feat(llm): add structured outputs retries budgets and telemetry`
3. `feat(tools): add schema-validated read-only registry and executor`
4. `feat(agent): implement single-RAG and bounded tool-loop baselines`
5. `experiment(llm): compare model tiers prompts and tool reliability`
6. `feat(agent): promote selected read-only LLM configuration`

The deterministic path remains the fallback for unavailable models, invalid output, exhausted budgets, and provider failure.

### 5. Build And Evaluate Agent Orchestration

Persist the complete case state and implement a bounded custom supervisor. Specialists are typed task handlers for research, eligibility, documents, forms, integration, tracking, and response composition; they are not independent services.

The critic runs only for conflicting evidence, low-confidence service selection, or proposed unsafe actions. Its outcomes are clarify, abstain, official verification, or human review.

Commits:

1. `feat(cases): add persistent case state transitions and compatibility API`
2. `feat(agent): add bounded custom supervisor and planning loop`
3. `feat(agent): add typed specialist delegation and conflict review`
4. `feat(agent): implement equivalent LangGraph workflow`
5. `experiment(agent): compare fixed tool-loop custom and LangGraph runtimes`
6. `docs(adr): record final orchestration runtime decision`
7. `feat(ui): add plan tool and evidence trace viewer`

Promote an orchestrator only if it improves completion without increasing unauthorized actions, loops, unsupported claims, or unacceptable latency/cost. If quality differs by less than two percentage points, retain the simpler custom runtime.

### 6. Strengthen Eligibility And Clarification

The LLM extracts candidate profile facts and proposes clarification questions. Citizens confirm sensitive or decision-changing values. Only reviewed deterministic rules produce eligibility outcomes.

Commits:

1. `feat(policy): add versioned evidence-bound eligibility rules`
2. `feat(agent): add profile extraction clarification and confirmation`
3. `feat(policy): add hybrid evaluation abstention and official-verification states`
4. `experiment(policy): compare LLM rules and hybrid eligibility`
5. `feat(ui): show evidence-backed eligibility explanations`

Promotion requires zero false-eligible outcomes on the locked safety subset, at least 90% adjudicated accuracy, and explicit abstention when evidence or required facts are missing.

### 7. Implement Documents Forms And Consent

Generate document checklists and forms from reviewed service schemas. Every field records its source, confidence, validation state, and whether the citizen confirmed it. Consent and external-action confirmation are separate auditable records.

Commits:

1. `feat(forms): add evidence-backed document and form schemas`
2. `feat(forms): add drafting validation correction and missing-field flow`
3. `feat(consent): add consent ledger and external-action confirmation gates`
4. `feat(ui): add document form consent and submission review workspace`
5. `experiment(forms): evaluate field accuracy completion and question efficiency`

No LLM tool may turn a draft into a submission directly.

### 8. Implement Transaction And Tracking Adapters

Define one adapter contract for simulated, sandbox, real, and portal-handoff providers. Begin DigiLocker/API Setu onboarding during Step 1 because approval is an external dependency. Target a DigiLocker requester sandbox or another provider-approved read-only API.

Commits:

1. `refactor(integrations): add typed provider adapter and capability contract`
2. `feat(integrations): add idempotent simulated and fault-injection adapters`
3. `feat(integrations): add approved sandbox or read-only government connector`
4. `feat(integrations): add retries reconciliation status and portal handoff`
5. `test(integrations): cover timeout duplication partial success and stale status`
6. `feat(ui): add receipts status history and handoff states`

Credentials are never committed. Unsupported services always use explicit portal handoff or visibly labelled simulation.

### 9. Add Multilingual Text

Localize UI and workflow output for English, Hindi, Marathi, and Kannada. Compare translate-then-retrieve, multilingual aliases, and multilingual embeddings using equivalent cases.

Commits:

1. `feat(i18n): add locale resources normalization and language selection`
2. `feat(agent): add multilingual prompts retrieval and response composition`
3. `experiment(i18n): compare multilingual retrieval and translation strategies`
4. `feat(ui): add language-aware evidence forms and validation messages`

The promoted method must keep service-selection and eligibility parity within five percentage points of English and preserve names, identifiers, dates, and monetary values.

### 10. Add Voice Around The Proven Text Workflow

Use provider-neutral speech interfaces with OpenAI speech adapters first. Implement push-to-talk transcription and optional speech playback, not an independent voice agent. Display transcripts and require visual confirmation of names, identifiers, dates, money, consent, and submission actions.

Commits:

1. `feat(voice): add provider-neutral transcription and speech interfaces`
2. `feat(ui): add accessible recording transcript review and playback`
3. `experiment(voice): evaluate language accuracy code-switching and identifiers`
4. `feat(voice): promote validated voice configuration with text fallback`

### 11. Make The System Pilot-Ready On AWS

Target architecture:

```text
CloudFront + S3 React frontend
ALB + ECS Fargate FastAPI/worker containers
RDS PostgreSQL for cases, audit, rules, and pgvector if selected
S3 for source snapshots and evaluation artifacts
EventBridge + SQS/DLQ for ingestion and background jobs
Cognito for citizen/admin authentication and RBAC
Secrets Manager + KMS for credentials and encryption
CloudWatch/X-Ray for logs, traces, metrics, and alerts
WAF + TLS + rate limiting at the edge
Terraform + GitHub Actions for infrastructure and deployment
```

Use local SQLite only for lightweight development; PostgreSQL is authoritative in staging and production. Retain cases for 30 days by default, support immediate deletion, prohibit full Aadhaar/bank values, and redact sensitive values from prompts, logs, traces, and experiment exports.

Commits:

1. `feat(storage): add PostgreSQL repositories migrations and backup tests`
2. `feat(auth): add Cognito authentication citizen and admin roles`
3. `feat(security): add PII redaction retention deletion and audit export`
4. `build: add production containers workers and health probes`
5. `infra: provision AWS network compute database storage and security`
6. `ci: add test evaluation image scan and staged deployment pipelines`
7. `feat(ops): add tracing dashboards alerts budgets and recovery checks`
8. `docs: publish final architecture research report runbook and demo script`

## Test And Promotion Gates

Every implementation commit must pass unit and contract tests without live credentials. Provider calls use deterministic fakes or recorded sanitized fixtures in CI.

CI layers:

- Per commit: formatting, static checks, unit tests, API contracts, migrations, frontend build, and deterministic smoke evaluation.
- Pull request: integration tests, Playwright case journeys, tool authorization, prompt-injection tests, and accessibility checks.
- Scheduled: paid model evaluation, live source freshness checks, dependency/security scans, and sandbox integration health.
- Promotion: validation set, failure review, cost/latency report, ADR, then one locked-test run.
- Deployment: staging smoke test, database backup/restore test, load test, rollback verification, then production approval.

Finished-product acceptance:

- At least 90% service discovery hit rate and 80% top-1 accuracy on the locked set.
- At least 95% citation support and no more than 2% unsupported factual claims.
- Zero false-eligible outcomes on the locked safety subset.
- Valid middleware-approved tool calls and complete audit traces for every external action.
- Multilingual parity gap no greater than five percentage points.
- Successful simulated end-to-end journeys and one approved sandbox/read-only government integration.
- Explicit confirmation before consent, sensitive document access, or submission.
- AWS staging and production deployments with authentication, encryption, monitoring, backups, deletion, and rollback.
- Published experiment artifacts explain the selected retrieval, vector database, orchestration, eligibility, multilingual, voice, and integration designs.

## Assumptions

- Government provider approval is pursued immediately but remains externally controlled; lack of production submission access does not block completion because an approved sandbox/read-only integration satisfies the agreed goal.
- OpenAI model aliases remain configurable so availability changes require configuration rather than code changes.
- Raw government pages, credentials, PII, and large generated traces are not committed; reviewed evidence, manifests, schemas, sanitized fixtures, metrics, and decisions are committed.
- Release tags may mark demonstrations, but there are no separate v1/v2 codebases or rewrite phases.
- Every experiment produces a committed configuration, summarized result, failure analysis, and ADR when it changes the default architecture.
