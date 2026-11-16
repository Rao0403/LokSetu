# LokSetu Product Contract

For the expanded finished-product definition and an explicit implementation-status boundary, see the [final product specification](final-product-spec.md). The [remaining-work and experiment plan](remaining-work-and-experiments.md) records the current delivery gaps and evaluation work. This earlier contract retains the original product direction; the new specification distinguishes targets from completed capabilities.

## Product Direction

LokSetu is a trustworthy government-service navigator and case-workflow assistant for citizens in India. A citizen describes an outcome in ordinary language. LokSetu identifies relevant official services, explains the evidence behind the answer, checks the available eligibility rules, prepares the next action, and helps the citizen submit or track an application when an authorized integration exists.

The product is an assistant for completing a service journey, not a general chatbot and not a replacement for a government department's decision.

## Finished Product Experience

1. The citizen starts with text or voice in English, Hindi, Marathi, or Kannada.
2. LokSetu identifies the goal, jurisdiction, language, and missing facts. It asks only the next useful clarification question.
3. A research agent searches an indexed collection of official government pages and approved APIs. Every factual claim is linked to a source passage, publisher, retrieval time, and freshness state.
4. LokSetu presents a small ranked set of services or schemes. The citizen can inspect the responsible department, official portal, requirements, deadlines, and source evidence.
5. An eligibility worker combines official evidence with a versioned deterministic rule set. It returns eligible, ineligible, insufficient information, or requires official verification. It never silently converts uncertainty into approval.
6. A document and form agent creates a checklist and a reviewable draft. The citizen can edit every field and can optionally provide consent to retrieve eligible documents from a supported document service.
7. Before any external action, LokSetu shows the exact action, destination, data to be shared, and expected result. The citizen must confirm.
8. An integration agent calls an approved government API through a typed adapter. If no approved API exists, LokSetu provides the official portal handoff and keeps the journey in a clearly marked demo or handoff state.
9. The citizen receives a receipt, official application identifier, next steps, and a status timeline. Tracking uses the official status API where available; otherwise the product links to the official tracking page.
10. The citizen can inspect the case timeline: questions asked, evidence retrieved, decisions made, tools called, data shared, confirmations, and failures.

## Core Capabilities

### Citizen workflow

- Goal-based service and scheme discovery.
- State and jurisdiction-aware recommendations.
- Clarifying questions and profile reuse within a consented case.
- Source-grounded answers with freshness and uncertainty labels.
- Deterministic eligibility screening with explanations.
- Document checklist and form draft with field validation.
- Consent-controlled document retrieval where approved.
- Application submission and status tracking through adapters.
- Text first, followed by voice input and spoken responses.
- English, Hindi, Marathi, and Kannada with consistent structured facts.

### Agent runtime

- A supervisor owns the case state and chooses the next bounded action.
- Specialist agents handle intent, research, eligibility, documents, forms, transactions, and communication.
- Agents communicate through typed case-state updates and task results, not unstructured hidden conversations.
- All model tool calls pass through an allow-list, schema validation, authorization checks, timeout, retry, and audit middleware.
- Planning is bounded by a step budget, tool budget, time budget, and terminal states.
- Disagreement between agents becomes an explicit review or clarification state.

### Trust and operations

- Official source registry, snapshots, content hashes, timestamps, and review status.
- Versioned rules and prompts with reproducible evaluation configurations.
- PII minimization, redacted logs, consent records, retention policy, and secret isolation.
- Human confirmation before consent, submission, payment, or other irreversible action.
- Safe fallback to official portals when integrations are unavailable.
- Evaluation dashboard for quality, safety, latency, cost, and integration reliability.

## Example Journey

> "I am a student in Karnataka and need help paying my college fees."

LokSetu asks for the missing state, institution, course, category, income, and academic details. It retrieves scholarship records from official sources, compares the relevant criteria, and displays the evidence for each recommendation. After the citizen selects a scheme, it produces the document checklist and draft fields. The citizen reviews the draft, grants consent only if document retrieval is available, confirms the submission payload, and receives either an official receipt or an official-portal handoff. The case remains trackable from the same workspace.

## Product Boundaries

LokSetu will not claim legal certainty, make an official eligibility determination, bypass OTP, captcha, payment, login, or access controls, submit an application without confirmation, or use unofficial scraping as a substitute for an authorized integration. Synthetic adapters remain available for development and evaluation, but are always visibly labelled.

## Product Success Criteria

The finished product is ready for portfolio demonstration when it can complete representative journeys for a defined service slice with source evidence, deterministic safety gates, consent and confirmation records, reproducible evaluation results, and at least one approved non-simulated integration or a documented provider-approved sandbox. It must also demonstrate when it refuses, abstains, asks for clarification, or hands off to the official portal.

