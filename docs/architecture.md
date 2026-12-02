# LokSetu architecture

The [frozen product specification](final-product-spec.md) defines the demo scope. The [eight-stage plan](eight-stage-plan.md) defines delivery order and the [research plan](research-plan.md) defines how to measure it.

## Current application and baseline

The React workspace calls the FastAPI backend. Six services use account-owned SQLite cases and a reviewed evidence index in Qdrant. `/query` answers reviewed-case enquiries and supports live official search for general questions. `/query/discovery` ranks the reviewed catalog. Native live-search citations carry retrieval provenance. The live path receives only the current public question and optional public clarification context. It does not read case history or publish findings into the reviewed index.

The original workflow, catalog, deterministic rules and simulated adapter are the frozen research control. Run `python scripts/run_eval.py` to exercise it in an isolated database. The former `/chat`, `/applications/*` and `/audit/*` routes are absent from the citizen API. The single-case supervisor and specialist functions remain reusable in the current goal workflow.

Stage 5.6 adds account-owned goals and a versioned capability contract at `/goals/capabilities`. The goal service builds and validates a task graph from the reviewed catalog and optional official-source results. Case creation and its goal transition commit together in SQLite. The executor reconciles saved case reviews and current evidence on goal reads and in a background worker at startup and every 30 seconds. It records task transitions with revision checks and suspends progress for paused or cancelled goals. Live findings supply official guidance and handoff tasks.

Stable goal refreshes preview changes in a read transaction. An actual transition is recomputed under a write lock. Background batches share a reviewed snapshot. The evidence cache compares publication rows and the current registry and expires at the next source-validity boundary. Readiness and redacted timing logs expose request routes, workers and provider usage. [Current setup and scope](../README.md) · [Performance and operational checks](../experiments/results/product-polish-1/report.md)

Stage 5.7 adds a separate loopback FastAPI process and SQLite database for simulated Revenue and Education. The case API journals approval of the reviewed command before sending it. Transport timeouts leave the command uncertain. Startup and periodic reconciliation look up receipts and import sequenced events without resubmitting. An explicit retry looks up the receipt then uses the same command key if still authorized. An expired or changed command is closed at the provider before a fresh review can proceed. The provider stores each command result and event atomically with its application transition. Active goals project observations from the linked case and surface corrections and status changes.

Stage 5.8 stores private demo documents and revision-scoped sharing grants in the citizen database. The case API derives the sandbox packet from confirmed references and checks that the same grants remain valid at dispatch. An opted-in goal composes the fictional Revenue prerequisite from the sandbox capability, reopens its preparation step after a correction, and checks the linked certificate before Education submission. The local PDF extractor and manual confirmation keep document processing independent of the model provider.

Stage 6 passes the citizen’s chosen locale to the query API. Local aliases augment discovery and retrieval while original questions and evidence remain available. Reviewed answers validate exact citations first. A bounded translation may then produce a separate display explanation, with deterministic checks for protected numeric and reference tokens. The authenticated transcription endpoint receives a bounded WAV recording only after the citizen requests transcription. It returns an editable draft. The text submission and case permission checks still govern every action.

The conversation entry point can ask for a missing goal detail, find options, and resume an owned case. Optional hosted interpretation supplies public search terms. The capability registry and existing goal executor choose the permitted steps. Plan approval resolves an expiring, account-bound proposal and saves the goal with its selected guided cases in one SQLite transaction. The conversation reads the same case state and simulated observations as the management workspaces, and uses the existing fact, draft and authorization APIs for changes.

## Target demo execution

```text
Citizen conversation -> questions, discovery, official search, or case actions
                     -> goal interpreter -> validated task composer
                     -> persistent goal graph -> deterministic executor
                     -> cases, document vault, or authorization gate
                     -> separate Revenue / Education sandbox + officer review
                     <- receipts and observations -> state updates and notices
```

The service capability registry describes available reviewed rules, document requirements, preparation, reuse, sandbox submission, tracking and handoff with jurisdiction, applicable period and mode. Dynamically compose goal graphs from typed tasks and available capabilities. Service templates supply reviewed procedures for individual services. A broad goal can include both guided cases and handoff-only branches. A dependency or observation makes a permitted task ready, and a persistent executor advances ready work. The citizen can pause or cancel and inspect pending and completed actions. Revised inputs invalidate affected work while preserving completed actions and receipts.

The model interprets language, proposes tasks, extracts candidate values and explains unfamiliar observations. Deterministic handlers enforce dependencies, eligibility, validation, ownership, consent, payload-bound approval, transitions and limits. Persist events and idempotency keys. Reconcile uncertain submissions by their key before retrying and deduplicate repeated events. The sandbox has its own database and independent Revenue and Education application state; the local deployment can run them together in one sandbox service.

A private document vault persists the fictional enrolment letter and household income proof, confirmed fields, revisions and provenance. Supply selected confirmed information to other cases with scoped, revocable consent. Document extraction, citizen confirmation and simulated verification have distinct labels. The in-app update view surfaces policy changes, blocked tasks, correction requests and application updates. Audit and traces expose decisions and state transitions without private model reasoning or credentials.

Four-language conversation uses editable push-to-talk transcripts and spoken responses where feasible, with a text fallback and explicit review of critical values and actions. The local demo provides reset and recorded replay. Label recorded replay, synthetic documents and simulated transactions in the interface and on artifacts. Real government interactions go through official handoff. AWS staging and real integrations require separate approval.

## Evidence and research boundaries

Reviewed publications remain the authority for case rules and checklists. New live findings enter through manual review or permitted connectors. The flagship sandbox uses versioned fictional rules with explicit provenance where an official requirement is unverified. Keep held-out evaluations and sandbox tests reproducible, and report live search, the six services and sandbox execution as separate results.
