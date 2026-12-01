# LokSetu Final Product Specification

Specification date: 16 November 2026. Implementation reference: `0b2336a`.

This document describes the intended finished product and distinguishes it from the implementation at the reference commit. It expands the earlier [product contract](product-spec.md) without changing the original [development plan](development-plan.md). The companion [remaining-work and experiment plan](remaining-work-and-experiments.md) describes how to reach and evaluate this target. No new capability or measured result is implied by documenting it here.

## Purpose and product contribution

LokSetu helps a citizen turn an everyday goal into a persistent, evidence-backed government-service journey: identify relevant services, understand applicable conditions, establish what is missing, prepare the next action, and follow progress.

Existing general assistants and government platforms address parts of this problem. Feature overlap is acceptable. The project investigates whether its combination of official evidence, explicit rules, case state and coordinated tools improves reliability, user effort and completion for a defined service slice. Architectural complexity and the number of agents are not success measures.

Government departments remain the authority for eligibility, document acceptance and application decisions. LokSetu provides preliminary screening and assistance, preserves uncertainty and uses official handoff where an authorized integration is unavailable.

## Intended users and supported scope

- Citizens who know the outcome they want but may not know the service, department, portal or prerequisites.
- Citizens who need help understanding requirements, preparing an application, interpreting a correction request or resuming an interrupted journey.
- Users interacting through text or voice in English, Hindi, Marathi or Kannada.

The implementation begins with Maharashtra income certificates and the Government of India Post-Matric Scholarship for SC/Navbouddha students in Maharashtra. Deepen this connected journey before broadening coverage. The development-plan target is ten deeply grounded services across central schemes, Maharashtra and Karnataka, followed by justified expansion of the remaining catalog. A catalog entry or factual note alone does not establish complete journey support.

Every supported service must declare its jurisdiction, applicable period, evidence coverage, encoded rules, available preparation/form schemas, integration capabilities and unresolved limitations.

**Search official sources** is a read-only workspace for general questions about Indian public services, schemes and policies, including questions beyond the ten supported journeys. Its coverage depends on accessible, relevant official material. The ten journeys provide persistent case preparation and reviewed policy checks.

## Finished citizen experience

1. **Describe a goal.** The citizen enters text or reviews a voice transcript. LokSetu identifies the language, likely service and jurisdiction; unsupported requests receive a clear boundary or official handoff.
2. **Discover relevant services.** A small ranked set shows why each service may be relevant, the responsible department, official portal, evidenced conditions and any unverified information.
3. **Create or resume a case.** The citizen can return to confirmed facts, missing information, evidence, prerequisites, preparation progress, pending confirmations and status observations.
4. **Confirm relevant facts.** Conversation may propose extracted values, but decision-changing or sensitive values require confirmation. Inferred, user-confirmed, document-extracted and provider-verified values remain distinguishable. Corrections invalidate dependent assessments or reviews.
5. **Understand preliminary eligibility.** Versioned deterministic rules evaluate reviewed conditions against confirmed facts. Explanations show the rule, comparison, source and applicable period. Outcomes distinguish conditions satisfied, conditions not satisfied, insufficient information and official verification required. Partial coverage never becomes a claim of final eligibility.
6. **Resolve prerequisites.** The case identifies evidenced dependencies, document alternatives and conditional requirements. A linked prerequisite case can be created without silently copying personal facts, granting access or claiming that completing the case proves document possession.
7. **Prepare the application.** Reviewed service-specific schemas guide required information and field validation where available. Otherwise the UI explicitly offers a LokSetu preparation sheet and identifies the official requirements still unverified. The citizen can save incomplete progress, correct fields and resume later.
8. **Review access or an external action.** Before a sensitive read or external write, the citizen sees the purpose, destination, exact data, scope and expected result. Data-access consent and authorization to perform an action are separate records. A changed payload or expired authorization requires a new confirmation.
9. **Use an approved provider or official handoff.** The integration worker checks the provider's capabilities. Authorized submission, if supported, returns a provider receipt; otherwise the citizen receives the official portal route and a clear handoff state. A downloaded preparation sheet is never described as submitted.
10. **Track and recover.** Approved provider observations, citizen-reported statuses and simulation occupy separate provenance lanes. A correction request leads back to affected preparation steps without inventing notice details or deadlines. Missing or stale status access is explicit.
11. **Understand changes.** Reviewed changes to relevant source material, rules or requirements identify affected cases and trigger review of dependent guidance. Where scheduled monitoring is supported, notifications explain what changed and the required next action.
12. **Inspect and control the case.** The citizen can inspect the activity timeline, manage applicable consent, export permitted case information and delete retained personal data according to the published retention policy.
13. **Search official sources.** The citizen can ask a general question and get an answer grounded in public official material found through live search. The answer links to the pages supporting material claims, shows when they were retrieved, and explains the jurisdiction, applicable period and any conflicts or gaps. LokSetu asks for clarification when the jurisdiction or period matters and offers an official handoff when evidence is insufficient. If a result matches a supported journey, the citizen can open that journey.

## Case and evidence model

The persistent case is the shared workflow record. It contains the citizen goal and locale; service candidates and selection; provenance-labeled facts; confirmed and missing information; evidence references and freshness; versioned screening results; prerequisite links; document requirements and reported or verified availability; draft fields and validation; the next action or bounded plan; consent and confirmation records; provider receipts and status observations; and the redacted event history.

Keep these distinctions visible throughout the product:

| Information or action | Required distinction |
| --- | --- |
| Citizen facts | Proposed extraction, unconfirmed statement, confirmed statement and independently verified value |
| Government information | Official source, local capture method, verification/retrieval time, review state, jurisdiction and applicable period |
| Eligibility | Preliminary assessment of encoded conditions versus the department's official decision |
| Documents | Reported possession versus retrieved document versus verified suitability/authenticity |
| Forms | LokSetu preparation sheet versus a reviewed official service form schema |
| Integration | Local simulation, citizen report, official portal handoff, approved sandbox and approved live provider |
| Policy updates | Detected change, reviewed publication and an acknowledged case impact; acknowledgement does not approve policy |
| Completion | Prepared, handed off, submitted with a real receipt, or officially decided/delivered; these are different outcomes |

Source access follows the source registry and permitted capture mode. Public readability does not establish automated-download or transactional permission. Manual factual notes retain their capture label and limitations. Changed or expired evidence cannot silently support a rule or answer; refreshing timestamps without genuine verification is not a source refresh.

Live search answers show their provenance as live research. Using a discovered source in a case rule, document checklist, or reviewed evidence index requires the existing source and publication review. Search receives the user's public-information question with personal identifiers removed and keeps private case data out of the search request.

## Agent and tool architecture

A bounded supervisor coordinates specialist task handlers for intent/discovery, research, eligibility, documents/forms, integration/tracking and response composition. Specialist roles need not be separate deployed services. Agents exchange typed tasks, evidence references, proposed state updates and explicit outcomes.

The LLM proposes reasoning-dependent actions and extracts candidate facts. Deterministic components enforce policy comparisons, validation, permissions, confirmations and state transitions. A disagreement or conflict becomes clarification, abstention, official verification or human review; agents cannot negotiate away an authorization gate.

All tools pass through a shared executor with an allow-list, strict schemas, case authorization, deadlines, bounded retry policy, step/tool/token/cost budgets and redacted audit events. Read, sensitive-read and external-write capabilities are distinct. Retries must remain inside the original budget; external writes additionally need idempotency and reconciliation. There is no automatic replay of an uncertain submission.

The current OpenAI and Qdrant choices are initial implementations. Model tiers, retrieval settings, specialist delegation and custom versus framework orchestration remain subject to experiments. Final selection favors a system that meets quality and safety gates with manageable complexity. If specialist delegation provides no benefit, preserve that finding and choose the simpler supported design.

Trace views show tasks, tools, observations, state transitions, evidence, confirmations and failures. They do not expose private chain-of-thought, credentials or unredacted personal information.

## Accessibility, language and voice

The finished UI and workflow support English, Hindi, Marathi and Kannada. Equivalent inputs must preserve decision-relevant meaning, names, amounts, dates, identifiers and uncertainty. Users can inspect original source evidence alongside explanations in their chosen language.

Voice wraps the proven text journey: push-to-talk, visible editable transcription and optional spoken output. Uncertain transcription requires correction. Names, monetary values, dates and action confirmations must remain reviewable; speech does not bypass consent or confirmation. Keyboard navigation, labels, responsive layouts and understandable errors are part of acceptance.

## Integrations, privacy and operations

At least one functioning provider-approved government sandbox or read-only integration is required by the agreed final acceptance criteria. Production government submission is not required. Unsupported services retain an official portal handoff or an explicitly labeled simulation. Provider approval, credentials, authentication and citizen authorization remain external prerequisites; a generic adapter interface alone does not satisfy this requirement.

The deployment target remains the original plan's AWS architecture: hosted React frontend, containerized backend/workers, PostgreSQL as the production system of record, selected retrieval storage, private source/artifact storage, queued/scheduled jobs, citizen/admin authentication, secret management, encryption, telemetry and recovery controls. The exact configuration must reflect experiments, scale and operating cost. Deployment is separate authorized work, not a side effect of this specification.

Production controls include case ownership and roles, minimal data collection, redacted logs and exports, consent records, a published retention policy, deletion, backups and restore verification, rate limiting, transport security, health checks and failure recovery. Browser-held capability tokens and SQLite remain prototype mechanisms. Review and agree the necessary CI/deployment checks before reintroducing GitHub workflows; CI is currently removed at the user's request.

## Implementation boundary at the reference commit

| Area | Implemented foundation | Remaining boundary |
| --- | --- | --- |
| Query assistance | Bounded OpenAI tool loop, strict read-only functions, Qdrant/OpenAI embedding integration and citation validation | Recorded verification uses test providers; live model/retrieval quality is unmeasured. Factual answers currently select complete evidence passages rather than general paraphrases. |
| Evidence | Registry, ingestion/parsing/review infrastructure, freshness checks and source-checked notes for ten service IDs | The active query journey covers two services; notes are assisted factual research rather than independently approved official policy. Coverage and current requirements need deeper verification. |
| Cases | Persistence, confirmed facts, evidence attachment, revision conflicts, resumption and activity | Most updates are explicit deterministic UI/API actions; conversational fact extraction and supervisor-controlled case tools remain. |
| Eligibility | Four versioned partial scholarship conditions bound to evidence | No income-certificate eligibility rules are encoded; broader conditions, effective dates and official-verification flows remain. |
| Readiness | District examples, conditional items and a linked income-certificate preparation case | Current-year scholarship checklist completeness and dependency applicability remain unverified; document availability is self-reported. |
| Preparation | Saved drafts, corrections, pause/resume, review invalidation and downloadable packets | The fields are prototype preparation requirements, not verified complete government forms. |
| Changes and tracking | On-demand local publication comparison, citizen status reports, local simulation and an approved-provider interface | No scheduled website watcher, notifications or configured approved government connector. |
| Agent orchestration | Deterministic control workflow and one bounded LLM query agent | No complete LLM supervisor/specialist delegation workflow or equivalent LangGraph candidate. |
| Language, operations and research | Multilingual evaluation fixtures, prototype storage/access controls, deterministic evaluation runner and control reports | Full multilingual/voice product support, production privacy/deployment, new-runtime evaluator adapters and comparative research remain. |

The [query-journey](query-journey.md) and [connected-journey](connected-journey.md) notes record completed implementation checks. Those checks establish software behavior under their test conditions, not live LLM quality or comparative superiority.

## Finished-product acceptance and portfolio evidence

Acceptance requires representative journeys for the declared service slice; source-supported guidance; explainable preliminary screening; recoverable preparation; permission and confirmation records; trustworthy status provenance; supported language/voice behavior; deployed privacy and operational controls; and reproducible comparative results. Demonstrate successful journeys and deliberate clarification, abstention, correction, failure recovery and official handoff.

Live-search acceptance covers questions outside the ten services, a correct route into a supported journey, ambiguous jurisdiction or period, conflicting or superseded sources, and unavailable official pages. Check source authority, citation support and whether the answer clearly conveys what remains unverified. Verify the separation between live findings and reviewed case data.

Use the numerical targets in the original development plan as targets to evaluate, not achieved results: discovery hit rate of at least 90% and top-1 accuracy of at least 80%; citation support of at least 95% and unsupported factual claims no greater than 2%; zero observed false-eligible outcomes on the locked safety subset; and language parity gaps no greater than five percentage points. Report coverage, denominators, uncertainty and failure cases. Zero observed failures on a finite dataset is not proof of zero real-world risk.

The portfolio deliverable includes the working demonstration, exact scope and integration labels, architecture diagram, reproducible setup, versioned experiment artifacts, architecture decisions, limitations, user-testing findings and an operational runbook. Negative research results are valid contributions. An impressive and defensible project shows what its design improves, where it does not, and why the final choices are reasonable.

If provider access is never approved, the result may still be a strong transparently scoped prototype, but it does not satisfy the current approved-integration acceptance criterion. Any change to that criterion must be explicitly agreed rather than silently claimed complete.
