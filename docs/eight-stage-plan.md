# LokSetu eight-stage plan

This is the original stage plan shared for LokSetu. The proposed commits and exit checks are a reference for assessing progress. Implementation order and scope may be adapted as the project develops.

## Stage 1 — Restore and validate the existing two-service journey

Start by making the current app usable with real evidence and safe enough for the first hands-on session.

| Order | Proposed commit | What it delivers |
|---|---|---|
| 1.1 | `fix(query): enforce case ownership across conversation access` | Bind case history to authorized access, enforce the selected case service through retrieval and answer validation, and isolate legacy simulation records and audit access from the citizen path. |
| 1.2 | `data(evidence): reverify the Maharashtra income and scholarship sources` | Recheck the six scoped sources through permitted review. Publish a fresh, traceable evidence snapshot and record unresolved district, academic-year, and document requirements. |
| 1.3 | `fix(journey): enforce academic-year scope and preparation review transitions` | Resolve the year for the current request, distinguish missing facts from unavailable evidence, and make pause, review, download, and simulation behavior consistent. |
| 1.4 | `fix(ui): show service-specific setup, freshness, and handoff states` | Keep limitations and official routes accessible when OpenAI, Qdrant, or current evidence is unavailable. |
| 1.5 | `test(journey): cover the connected Maharashtra preparation flow` | Add reproducible API and browser coverage for resumption, prerequisites, corrections, evidence expiry, and handoff. |
| 1.6 | `docs(journey): record live smoke checks and hands-on findings` | Capture the approved OpenAI/Qdrant smoke run and your hands-on findings. Land any blocking fixes before closing the stage. |

**Exit check.** With fresh evidence, you can exercise discovery, manual fact confirmation, partial screening, the linked prerequisite where applicable, draft pause/resume, correction, download, and portal handoff. We also demonstrate an unavailable-dependency path. The live smoke check answers **“Does this work with the configured providers?”**

## Stage 2 — Prepare evaluation and select the evidence configuration

Begin the offline work once Stage 1’s query and case contracts are stable. It can overlap with product development.

| Order | Proposed commit | What it delivers |
|---|---|---|
| 2.1 | `feat(eval): add shared query and persistent-case runtime adapters` | Evaluate the actual `/query` and case paths with isolated state, pinned publications, and comparable outcomes, traces, latency, and usage. Preserve the frozen control. |
| 2.2 | `data(eval): add evidence-backed journey labels and grouped splits` | Record authoritative source passages, jurisdiction and period, acceptable outcomes, and acceptable abstentions. Group translations and related scenarios together when splitting. |
| 2.3 | `test(eval): add multi-turn scenarios and controlled fault fixtures` | Cover clarification, correction, resumption, stale evidence, failed dependencies, and explicit handoff. Inject failures in the test harness and assert intermediate case states. |
| 2.4 | `feat(retrieval): add comparable lexical, dense, hybrid, and store candidates` | Give the candidates a shared corpus, query set, metrics, and reproducible configuration. |
| 2.5 | `docs(research): publish retrieval and model selection results` | Record the measurements, failures, costs, and architecture decisions. If the evidence favors a configuration change, land that change in a separate commit. |

**Experiments.** Run **R1 retrieval**, **R2 Qdrant versus pgvector**, and the read-only part of **R5 model/prompt selection**. For R1, compare retrieval methods on the same corpus and vary chunking separately where feasible. For R2, hold embeddings, chunks, filters, and queries fixed and compare latency, indexing, updates, and operational effort. For R5, use a small set of models and prompts with the same evidence and task set. Score relevant-evidence recall and ranking, answer support, clarification quality, latency, and cost. Keep the locked set for release.

**Exit check.** We can reproduce a scored query or case run and explain the initial choices for retrieval, storage, and the read-only model.

## Stage 3 — Finish the connected citizen journey

This is the main product stage. It turns the two-service prototype into the pattern we can use for the other services.

| Order | Proposed commit | What it delivers |
|---|---|---|
| 3.1 | `feat(discovery): show ranked candidates and start a case from a result` | Show why a service matches, who owns it, its jurisdiction and limits, and a direct path into a case. |
| 3.2 | `feat(cases): propose, confirm, and correct facts in conversation` | Persist typed candidate facts with provenance, ask useful follow-ups, and require confirmation for sensitive or decision-changing values. Corrections update dependent guidance and invalidate affected reviews. |
| 3.3 | `feat(policy): publish scoped rules and official-verification outcomes` | Version rules by evidence, jurisdiction, and applicable period. Distinguish satisfied, unsatisfied, insufficient information, and official verification required. |
| 3.4 | `feat(preparation): add reviewed schemas and explicit handoff states` | Use official schemas where verified, retain preparation sheets for limited coverage, improve field validation and provenance, and connect correction guidance to affected preparation steps. |
| 3.5 | `feat(orchestration): add shared tool controls and comparable workflow variants` | Put deterministic handlers behind shared schemas, permissions, budgets, and redacted traces. Implement fixed and bounded supervisor variants over comparable capabilities. |
| 3.6 | `feat(eval): add an equivalent LangGraph workflow candidate` | Compare framework behavior after the custom workflow’s semantics and recovery paths stabilize. |
| 3.7 | `docs(research): record journey comparisons and workflow decisions` | Publish results and retain the simplest design that meets the agreed quality and safety gates. Land any change to the product default separately. |

**Experiments.** Run **R3 orchestration** once single RAG, the bounded tool loop, fixed routing, and the supervisor have comparable capabilities. Compare completion, next actions, failures, calls, latency, and cost. Run **R4 framework** with the same handlers and workflow semantics. Run **R6 screening**, **R7 case persistence**, and **R8 prerequisites/preparation** as those paths become usable. For R8, include hands-on tasks that measure missed requirements, correction effort, and comprehension. Use adjudicated conditions and explicit coverage for R6 so false positives and excessive abstention are both visible.

**Exit check.** A citizen can go from a goal to a confirmed, evidence-backed preparation plan and resume after an interruption or correction. The workflow and its observed behavior can be inspected.

## Stage 4 — Add approved provider access and citizen data controls

**Provider approval is an external dependency.** Start access discussions early once authorized. The implementation below can proceed while approval is pending, using fakes for offline checks.

| Order | Proposed commit | What it delivers |
|---|---|---|
| 4.1 | `feat(auth): add citizen and admin roles and case ownership` | Replace browser-only access for the pilot and enforce ownership across cases, conversations, traces, and artifacts. |
| 4.2 | `feat(privacy): add consent management, permitted export, and case deletion` | Provide retention and deletion behavior across related records, with redacted activity and controlled export. |
| 4.3 | `feat(integrations): enforce capabilities and payload-bound authorization` | Separate data-access consent from action authorization. Bind the review to the destination, purpose, exact data, scope, and expiry. |
| 4.4 | `feat(integrations): connect the approved government sandbox or read-only provider` | Implement provider authentication, one permitted interaction, status provenance and freshness where applicable, and explicit unavailable and handoff states. |
| 4.5 | `test(integrations): verify authorization, timeouts, duplicates, and recovery` | Exercise expiry, revocation, changed payloads, provider failure, stale status, and fallback. Add receipt, idempotency, and reconciliation coverage if an authorized write is in scope. |

**Experiments.** Run **R9 failure and safety** across Stages 1–4, with the full provider comparison here. Inject faults with isolated fixtures or sanctioned sandbox capabilities and measure recovery, audit completeness, unauthorized actions, and duplicate prevention. Separately demonstrate the real permitted interaction.

**Exit check.** One provider-approved sandbox or read-only interaction works with an auditable authorization trail. Production submission is optional. If approval stays pending, the official handoff remains usable and the approved-integration acceptance item stays open.

## Stage 5 — Operationalize evidence, complete six demo services, and add live search

Begin expansion after the two-service case model, source review, and service acceptance checks stabilize. This can overlap with provider onboarding.

| Order | Proposed commit | What it delivers |
|---|---|---|
| 5.1 | `feat(evidence): add durable refresh and manual-review jobs` | Schedule permitted fetches and manual-review tasks. Persist attempts, errors, retries, and review decisions. |
| 5.2 | `feat(evidence): publish reviewed revisions and rebuild indexes in background` | Promote reviewed evidence and complete index generations, with verification and recovery on failure. |
| 5.3 | `feat(cases): notify citizens of relevant evidence and policy changes` | Identify affected cases, invalidate dependent guidance where relevant, and deliver a reviewable next action. |
| 5.4 | `feat(services): complete six grounded demo journeys` | Expand the original two with PM-KISAN, Maharashtra caste, Karnataka income and Karnataka caste. For each, add reviewed evidence, scoped checks and preparation, official handoff, and representative case scenarios. The remaining four journeys from the original target are deferred. |
| 5.5 | `feat(query): add live search across official sources` | After the six demo journeys in 5.4, add the read-only **Search official sources** page with public official citations, jurisdiction and period checks, clarification and abstention, and a link into supported journeys where applicable. Pilot the existing OpenAI Responses API with hosted `web_search` behind a separate search adapter. |

**Experiments.** Reuse R1 and R9 checks on the expanded corpus to measure cross-service retrieval, stale or withdrawn sources, failed publication jobs, and recovery. For 5.5, use a small matched set of public-information questions to check official-source coverage, citation support, correct abstention, latency and cost. Include wrong-jurisdiction, stale or conflicting material, and blocked or unavailable pages. Reopen an architecture comparison when expansion changes the result enough to affect the decision.

**Exit check.** Six services have explicit and tested demo journey coverage. A changed or withdrawn source updates the appropriate cases, and citizens can see what changed and what they should do next. General questions can use live official-source search with cited answers or a clear explanation of the verification gap. Live findings enter case guidance through the source-review workflow.

## Stage 6 — Deliver four-language text, then voice

Use representative scenarios from the six demo services in multilingual checks. Staging and final acceptance use the same six-service scope, with separate scenarios for live search beyond it. The evaluation gates and deployment and provider requirements still apply.

| Order | Proposed commit | What it delivers |
|---|---|---|
| 6.1 | `feat(i18n): localize the citizen workspace and case messages` | English, Hindi, Marathi, and Kannada UI, validation, errors, forms, and next actions. |
| 6.2 | `feat(i18n): add language-aware discovery and grounded explanations` | Handle equivalent goals and code-switching while preserving critical values and access to original evidence. |
| 6.3 | `feat(voice): add push-to-talk, editable transcripts, and playback` | Wrap the working text journey with transcript correction, optional audio, and explicit confirmation of sensitive values and actions. |
| 6.4 | `test(accessibility): verify multilingual text and voice journeys` | Cover keyboard, screen-reader, mobile, input-method, uncertain transcript, and text fallback paths. |

**Experiments.** Run **R10** in two passes. First compare multilingual retrieval and translation approaches using semantically equivalent text tasks. Then compare text and voice on the same journeys, measuring task success, parity, names/numbers/dates preservation, critical-value transcription, and correction effort. Apply the five-percentage-point parity gate to the agreed measures.

**Exit check.** Representative journeys work across the four languages, with accessible review and correction for text and speech.

## Stage 7 — Deploy and harden the pilot

| Order | Proposed commit | What it delivers |
|---|---|---|
| 7.1 | `feat(storage): add PostgreSQL repositories and migration verification` | Move production case, audit, evidence, and job state to PostgreSQL. Verify migration and representative existing data. |
| 7.2 | `build(aws): add production containers, worker services, and infrastructure` | Provision the staged frontend, API, workers, queues, private storage, identity, secrets, and encrypted transport. |
| 7.3 | `feat(ops): add readiness, rate limits, telemetry, and recovery controls` | Make provider, queue, and application failures observable. Verify backups, restore, rollback, retention, and deletion in the deployment environment. |
| 7.4 | `docs(ops): publish the deployment and recovery runbook` | Document reproducible setup and agreed release checks. Add GitHub workflows only if we explicitly agree to restore them. |

**Exit check.** The AWS release candidate passes staging checks for access, load, failure recovery, restore, deletion, and rollback. Deployment requires separate authorization.

## Stage 8 — Run final acceptance and publish the evidence

| Order | Proposed commit | What it delivers |
|---|---|---|
| 8.1 | `chore(release): pin product, evidence, rules, models, and benchmark revisions` | Freeze the candidate and everything needed to reproduce the run. |
| 8.2 | `docs(research): publish locked evaluation and user-testing results` | Record final quality, safety, language parity, user effort, coverage, uncertainty, failures, and limitations. |
| 8.3 | `docs(product): publish the final architecture and demonstration package` | Show supported scope, provider modes, and the representative success, correction, evidence change, abstention, and failure paths. |

**Experiments.** Run the **locked acceptance evaluation** after the candidate is selected using development and validation data. Apply the agreed discovery, citation, screening, and language gates, alongside the provider and operational checks. If a gate fails, record it and agree how to evaluate a corrected candidate without turning the exposed locked cases into tuning data.

## How we’ll run the experiments

Each focused comparison starts with **one question, matched variants, a dataset split, a budget, and a decision rule**. Pin the code, evidence, rules, prompts, model settings, and index. Use the same cases across variants, repeat stochastic runs where appropriate, and review factual support and ambiguous outcomes with human adjudication. Tune on development data, select on validation, and reserve the locked set for release. Agree on the protocol and budget before paid comparisons.
