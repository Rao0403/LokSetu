# Connected citizen journey

This work extends the initial query journey without changing `development-plan.md`. Research evaluation and comparative experiments remain deferred for joint work.

## 1. Persistent cases

Citizens can create and resume cases for the two scoped services from **My cases**. Confirmed and unconfirmed user statements are stored separately from cited government evidence. Queries within a case reuse its conversation and attach citations; editing a fact preserves a revisioned activity record. No facts are inferred from chat or silently sent to OpenAI.

Cases live in SQLite. Each case requires its own random access token, stored as a hash on the server and as a capability in the creating browser's local storage. There is no public case-list endpoint. This is prototype access control, not a production identity/account system; use fictional personal details during testing. Clearing browser storage loses access. Concurrent edits are rejected with HTTP 409 and require refreshing.

The general enquiry agent remains read-only. Case updates are explicit user actions through deterministic endpoints. These capabilities can later be exposed as consented agent tools after their behavior is evaluated.

Focused verification: case access isolation, persistence after reopening the store, conflicting edits, typed fact validation and query/evidence attachment. No research benchmark is run.

## 2. Explainable eligibility

`data/sources/journey_policy.json` encodes four partial scholarship conditions from the existing department note, with version and exact text hashes. Every condition exposes the confirmed user statement, comparison, explanation and current official evidence. Unknown/unconfirmed facts and changed/stale evidence never pass a rule. The income certificate has no encoded eligibility rules and is explicitly not assessed.

Even `published_conditions_met` is not an individual eligibility or approval decision. Coverage is partial, evidence is assisted research, and department verification remains necessary. Assessment snapshots preserve the policy digest, facts digest and evidence used; the displayed assessment is recalculated rather than trusting an old outcome. Focused checks cover the income boundary, unknown facts, evidence withdrawal and snapshot history.

## 3. Prerequisites and readiness

District-scoped checklists preserve Satara's one-of income alternatives and conditional age/medical evidence. Mumbai City examples are kept separate; unsupported districts do not inherit their checklist. Scholarship requirements retain legacy and current-year limits and conditional gap, hostel and marriage items. Availability is explicitly self-reported; this feature never verifies documents or asserts submission readiness.

The legacy scholarship income-certificate relationship has an evidence-backed preparation link, with current-year applicability marked unverified. Creating the linked income case and updating its parent is atomic and revision-checked. Tokens and personal facts are not copied between cases; completing a child case never silently establishes possession or acceptance of a certificate. Readiness definitions are versioned and hashed. Focused checks cover alternatives, conditional items, district boundaries, atomic linking and access isolation.

## 4. Resumable preparation and corrections

A versioned LokSetu preparation sheet supports partial saves, pause/resume, field corrections and bounded draft history. These fields are product preparation requirements, not claimed official form requirements. Raw identity/account numbers are not requested. User-entered name and address stay in the case and are not sent to OpenAI.

An explicit review confirmation binds the sheet to the saved fields, facts, reported documents, policy/readiness/form versions and available service evidence. Changed inputs invalidate that review. The citizen can download a JSON preparation packet with all unresolved items, source provenance and official handoff links. It always states `submitted_to_government: false`; downloading an incomplete-official-requirements packet does not imply readiness or approval. Focused checks cover partial drafts, resumption, correction history, review confirmation, protected downloads and review invalidation.

Citizen-reported or approved-provider status observations also invalidate a preparation review, so a newly recorded correction notice cannot be ignored by a previously reviewed packet. Simulated observations do not affect real preparation review state. Conditional minor-document guidance uses an explicit confirmed minor-status statement rather than introducing an unevidenced age threshold.

## 5. Policy-change impact and tracking

New cases capture an observed policy/evidence baseline. On open or refresh, differences in source revisions, availability and encoded policy/readiness/form definitions are shown for that case. Citizens can acknowledge changes and retain the previous baseline in bounded history. This never reapproves sources, resolves missing evidence, or silently rewrites eligibility rules. Monitoring is on demand against the publication store; there is no background website watcher or notification delivery in this implementation.

Tracking has separate provenance lanes: citizen-reported observations, an explicitly advanced local simulation, and observations through a provider-approved adapter. Citizen observations retain their actual observation time and original receipt reference. Correction/rejection states produce conservative next actions without inventing notice details or deadlines. Simulation starts only after preparation review, requires explicit confirmation, and cannot approve an actual application or create documents.

`GovernmentTrackingAdapter` defines the read-only approved-provider contract with validated status/timestamp output and a timeout parameter. The default adapter is unavailable; there are no real government credentials or approved integrations configured, and no generic scraping/login fallback. A future provider must enforce authorization for the relevant service and citizen, authentication, actual transport timeouts and provider-specific consent before deployment. No real submission integration is claimed. Focused checks cover impact changes, acknowledgement with unresolved evidence, observation ordering, reference isolation, simulation separation, adapter failures and case-linked query authorization.

## Next joint session

Configure the local OpenAI key, build the real embedding index, and user-test the connected journey. Then design and run retrieval/answer/journey experiments together. Existing implementation checks use an isolated database, test-only provider observations and no paid model calls. The original development plan, evaluation datasets and removed GitHub CI workflow remain untouched.

## Implementation verification

- Focused case tests passed after each complete feature; the final case suite contains 14 tests.
- The 25 existing OpenAI/Qdrant query-contract tests passed after integration.
- Frontend production builds passed for each feature.
- A desktop/mobile browser smoke check against a temporary backend database passed case creation, confirmed facts, partial eligibility, prerequisite linking, pause/resume, reviewed download, reported corrections and resumption after reload. No page errors or horizontal mobile overflow were found.
- Browser source freshness was simulated only in its isolated test database. Neither the real publication nor normal application database was refreshed by that check. Temporary backend/frontend processes were stopped afterward.
- No live OpenAI key was configured, no paid model calls were made, and no research evaluation was run.
