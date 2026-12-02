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

New cases capture a policy and evidence baseline for their service. The backend checks saved account-owned cases in batches against the local publication store. My Cases checks the signed-in citizen’s cases on load and while visible. Cases with an update show **Review update**, which opens the source or rule changes and the follow-up action. The comparison uses the scheduled evidence workflow and local publication state. Notices are delivered within LokSetu.

Acknowledging an update records the exact changes shown and saves a new baseline. If the evidence changes again before confirmation, refresh the case and review the latest details. Evidence gaps stay visible after acknowledgment. The background check invalidates an affected preparation review and requires a fresh review before download, even if withdrawn evidence later returns.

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

## Stage 1 verification and hands-on review

On 1 December 2026 (IST), six official sources for the two-service journey were rechecked and published as assisted, manually verified factual notes. Mumbai City and Satara provide district-specific guidance, and the notified-services table establishes a published service standard. The department summary supports the four partial scholarship conditions. The legacy scheme page provides historical document guidance. MahaDBT's notice directs 2026–27 applications to MahaDBT 2.0. Access to MahaDBT 2.0 timed out during this check, so the current checklist, deadline and acceptance of the linked income certificate still need official verification. [Mumbai City FAQ](https://mumbaicity.gov.in/en/income-certificate/) · [Satara checklist](https://www.satara.gov.in/en/service/income-certificate/) · [Notified services](https://aaplesarkar.mahaonline.gov.in/en/CommonForm/ViewAllServices) · [Department scholarship summary](https://sjsa.maharashtra.gov.in/en/scheme/government-of-india-post-matric-scholarship-scheme/) · [Legacy scheme page](https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51ACE99921E698B1EE85995B38445F14746E1B0DD7E66FFF88B) · [MahaDBT notice](https://mahadbt.maharashtra.gov.in/Home/Index)

Case queries now enforce case access and service scope, and scholarship enquiries resolve their academic year from the current turn. When evidence has expired, the eligibility panel asks for official verification. Pausing a reviewed preparation sheet makes the packet unavailable until the citizen resumes and confirms a new review. The enquiry screen offers official links when its question box is unavailable. On an existing database, startup can adopt a newer bundled recheck of identical facts from the same assisted reviewer while preserving independently reviewed or pending local evidence.

The backend suite passed 97 tests. The frontend production build and the isolated desktop/mobile smoke check passed. The smoke check uses the actual bundled evidence and exercises the browser with the model disabled. It covers portal fallback, fact confirmation, partial scholarship screening, prerequisite creation, pause/resume and re-review, packet download, fact correction, a reported correction notice, and re-opening the case at a mobile viewport.

With the backend dependencies installed in Python 3.11 and the frontend dependencies installed with `npm ci`, use the following from the repository root. The smoke runner uses ports 8000 and 5173, a temporary SQLite database, and a headless browser. It needs current evidence to exercise the evidence-dependent steps. The scholarship notice has a 24-hour freshness window, so recheck it when the UI reports it has expired.

```powershell
python -m pytest backend/tests -q
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend exec playwright install chromium
python scripts/smoke_connected_journey.py
```

Set `LOKSETU_BROWSER_CHANNEL=msedge` in the shell to use an installed Microsoft Edge browser instead of installing Playwright's Chromium.

### Live OpenAI and Qdrant smoke test

Run on 1 December 2026 (IST) at `da05f5d` with `gpt-6-luna` at low reasoning effort and `text-embedding-3-small` at 1,536 dimensions. The run used a temporary SQLite database and embedded Qdrant store. It indexed 10 current evidence passages with fingerprint `1f495c33e55f195f1d7ad17e7a33759e660684f3f4b05fc51f31b9bb0931f727`. Query limits were eight model steps, six tools, 24,000 model tokens and 60 seconds per turn.

| Live turn | Result |
| --- | --- |
| Satara income proof alternatives | Answered with a citation to the district checklist. |
| Scholarship documents without a year | Asked for the academic year. |
| Follow-up asking which portal to use for 2026–27 | Abstained after hitting the token reservation limit following two evidence searches. Official portal links remained available. |
| Verified complete 2026–27 scholarship checklist | Withheld an answer that did not pass evidence validation and returned the portal links. |
| Published scholarship conditions | Asked for a year unnecessarily. This question asks which published conditions apply to the scheme. |
| Notified income-certificate standard in a case | Cited the notified-services table, qualified the 15-day standard and attached the citation to the case. |

The index build used 732 embedding tokens. Six live turns used 26,775 input and 1,357 output tokens across 15 completed model calls, plus 147 query embedding tokens. Turn latency ranged from roughly 11 to 35 seconds. The run completed without a provider error. This was a functional smoke run.

The two scholarship regressions pass offline. The portal follow-up stays inside the existing budget by sending compact evidence passages and referring to unchanged passages by ID when searches overlap. The public response still carries the complete citation metadata and exact quote. The year gate distinguishes questions about applying from questions about which published conditions apply.

A targeted live recheck at `f6821a4` on 1 December 2026 (IST) passed all three turns. The first asked for the missing academic year. The 2026–27 follow-up cited the public notice and returned the MahaDBT 2.0 route within the existing budget. The question about published conditions cited the department summary without asking for a year. On the same models and isolated setup, the run used 10,396 input tokens and 711 output tokens across eight model calls, plus 792 embedding tokens including the 10-passage index build. The owner walkthrough is next.

For the owner walkthrough, ask about scholarship documents and reply with `2026-27`. The reply should name the unverified checklist and prioritize MahaDBT 2.0 while the route notice is current. In **My cases**, create a scholarship case with fictional details. Under **Documents and preparation readiness**, choose **Create linked income-certificate case**, then **Open linked income-certificate case**. The second case saves preparation for that certificate. Use the saved scholarship case to return to the parent case, save or review a draft, and reopen it after a refresh. The certificate link is based on legacy guidance, so confirm whether the certificate is required for 2026–27. Record any blockers. See the [query setup](query-journey.md) for background index builds.

## Stage 3 service discovery

Choose **Find a service** in the sidebar and describe a goal, such as help with college fees or proof of income in Maharashtra. LokSetu ranks matches within the two-service pilot and shows the department, reason for the match, coverage limits, reviewed guidance when current, and official portals. **Start case** saves the goal for the selected service and opens it in **My cases**. Discovery and case creation work without an OpenAI key. Explicit requests for another state receive a scope message, and ambiguous state requests ask which state the service should cover.

## Stage 3 guided case facts

In **My cases**, **Answer a question about your case** asks for one missing detail at a time. Short replies such as “I live in Maharashtra”, “yes”, `2026-27`, or `₹2,00,000` work locally for the corresponding question. Review the suggestion and choose **Confirm value**, **Correct suggestion**, or **Dismiss suggestion**. An open suggestion is saved on the case so you can resume it. Screening uses the value only after confirmation. Saving a confirmed fact invalidates a dependent preparation review. The existing **Your facts** controls are available for manual entries or later corrections.

For a reply the local parser cannot interpret, the optional **Use OpenAI to interpret this reply if needed** checkbox allows one bounded extraction call when a key is configured. It sends the requested field, question, expected type, and that reply. Locally, LokSetu stores the typed suggestion and an audit event with field and source. It rejects recognized contact details or identification numbers before sending a reply to the provider. Use fictional details in this prototype. The browser and API checks exercised local suggestions and a test model. Live extraction remains unverified.

## Stage 3 screening and applicability

The scholarship case displays the comparison with the department's four published conditions and the academic-year verification status. Confirm the academic year to see which guidance can be applied. The current policy has no reviewed year-specific rule set. The 2026–27 notice supports the MahaDBT 2.0 route while the notice is current. The full checklist and eligibility for that year require official verification. The older document list remains visible as a historical reference, and the linked income-certificate case remains an optional preparation step.

Income-certificate checklists are scoped to the district where the citizen will apply. The pilot has reviewed guidance for Satara and Mumbai City. A Pune request receives a district-specific official handoff even if retrieval returned a Satara passage. A request with ambiguous district information asks for clarification. The local district lookup uses the [Maharashtra Planning Department's district directory](https://plan.maharashtra.gov.in/en/36-districts/).

## Stage 3 preparation sheets and official handoff

In **Application preparation**, the scholarship sheet pulls in the confirmed academic year and the income-certificate sheet pulls in the confirmed application district. Each value is labeled as a confirmed case fact or guided reply, and can be corrected in **Your facts**. Values entered directly on the sheet have their own label. Existing saved fields and correction history carry forward. The sheet organizes information for review while the current government form and document requirements still need confirmation on the portal.

Save progress at any point. Once the sheet is filled, review the saved values and **Items to check before applying**, then confirm the review to download a JSON copy with field sources and handoff instructions. If evidence changes after the page loads, refresh before confirming. The income-certificate handoff opens the relevant service on Aaple Sarkar. The scholarship sheet highlights MahaDBT 2.0 for 2026–27 while the source-checked notice is current. Opening either portal leaves the saved draft in LokSetu for later use.

## Stage 3 shared tools

The two-service query and case APIs use the same dispatcher for tool allow-lists, argument validation, call limits, deadlines and redacted trace metadata. The query model can invoke public service and evidence tools. An internal case-progress tool returns field identifiers, statuses and reviewed evidence references for a case authorized by its access key. Saved fact values, draft text, receipts and provider references stay out of its result.

Existing case routes authorize their specific action and keep the case access key outside the tool arguments. Local changes retain revision checks and their existing confirmation rules. The approved tracking route preserves its existing availability and confirmation checks and passes the remaining time budget to the approved adapter.

## Stage 3 case supervisor

In **My cases**, choose **Get next step** to get one action and a link to the relevant part of your case. The initial local supervisor reads a case-progress snapshot once and selects a step within a two-second decision budget. It responds to pending fact confirmations, document evidence gaps, changes needing review, unfinished preparation and reported corrections. Conflicting status observations prompt an official check, and simulated status stays out of the recommendation.

**How this step was chosen** shows the progress check, the specialist that handled the selected action, and the decision. The recommendation clears when the case view is updated.

With OpenAI configured, **Get next step** uses AI only when multiple actions are available. You can choose an overall, documents or preparation focus. A model request sends the selected focus and the allowed action codes and labels. The supervisor makes at most one model call, checks that the choice is allowed, and checks case progress again before handing it to a local specialist. The assisted request has a ten-second budget. Clear decisions, including required confirmations and official-status conflicts, use local rules. LokSetu also uses those rules when OpenAI is unconfigured, unavailable or returns an invalid choice, provided case progress still matches. Specialist handlers work from the authorized case snapshot and return guidance and relevant reviewed evidence references.

## Stage 4 accounts and case ownership

Open **My cases**, then sign in or choose **Create a new account**. For a local demo, create a fictional account with a password of at least 12 characters. A signed-in citizen can open their saved cases again from another browser connected to the same backend. Service discovery and official portal links are available before sign-in.

If this browser has older saved case keys, **My cases → Import cases saved in this browser** lets you move each case to the signed-in account. A successful import consumes its old key. Import any linked legacy cases from the same browser as needed. New linked cases inherit the account ownership of the parent case. Imported case conversations carry forward. Standalone enquiries start a fresh conversation under the account.

The backend checks account ownership for case reads, plans, conversations, drafts, tracking, and preparation downloads. It stores salted scrypt password hashes and hashed, revocable session tokens. The local sign-in cookie is HttpOnly and SameSite Strict, and HTTPS uses a Secure cookie. Sessions expire after eight hours. [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) · [OWASP session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)

To provision an optional pilot administrator, run `python scripts/create_local_admin.py <username>` from a trusted interactive terminal using the same database configuration as the backend. Administrator sign-in exposes an aggregate citizen-account count. Citizen routes are role-restricted. Use the same host name for both frontend and backend on loopback so the sign-in cookie works across the local ports. Account recovery and deployed identity hardening are later work.

## Stage 4 case data controls

In a signed-in case, open **Export or delete this case**. **Export case data** downloads a private JSON copy of the case, with saved facts, drafts, messages and activity. The case owner can confirm permanent deletion from the same panel. The case, its conversation records and case activity are deleted from the local application database. Links to the deleted case are cleared. Separately saved cases have their own deletion controls.

The local pilot retains saved cases until their owners delete them. Keep downloaded exports private. Production backup retention and account-wide deletion are separate from this local case action.

## Stage 4 provider status permissions

When an approved read-only provider is configured, **Application status and corrections** shows the destination, purpose, scope, service and exact application reference before sending a status lookup. The citizen grants 30 minutes of data-access consent and separately authorizes one specific lookup. The authorization is tied to the case revision, provider and reviewed reference, expires within five minutes and is consumed before dispatch. Changing the case or request requires fresh review. A failed lookup takes a new authorization to try again. Consent can be revoked from its case history.

The pilot currently has no government provider credentials. Status entered by the citizen, local simulation and approved-provider observations remain separate in the case. The approved path is verified locally with a fictional adapter, including changed references, changed provider identity, expiration, revocation and a provider outage.

## Stage 5.6 citizen goals

Open **My goals** while signed in, or use **Plan this as a goal** from a conversation draft. Save the outcome you want and review the suggested steps. You can add to an existing goal with **Find more options**. When live official search is available, use public wording and leave out personal details.

Confirm **Create guided case** to start a supported service. Reviewing its preparation sheet advances the related goal task. Broader options show any available official sources and can be recorded as handoffs. Use **Goal activity** to see transitions and **Pause goal**, **Resume goal** or **Cancel goal** to control progression. Saved goals and linked cases can be reopened by their owner.

## Stage 5.7 simulated departments

Set `LOKSETU_SANDBOX_TOKEN` in the local `.env` to a private random value of at least 24 characters before starting both processes. Run the department sandbox from the repository root in a separate terminal.

```powershell
python -m uvicorn app.integrations.department_sandbox:local_department_app --factory --app-dir backend --host 127.0.0.1 --port 8011
```

Use the same `LOKSETU_SANDBOX_PORT` in the main API if you change the port. Keep the sandbox SQLite file separate from the main case database. An empty sandbox token keeps the integration disabled. Provision a local administrator with `python scripts/create_local_admin.py <username>` and use a separate browser profile for the officer view under **Account**.

1. As a citizen, open a Maharashtra income certificate case from a goal. Review the original fictional packet and authorize the simulated submission.
2. In the officer view, refresh the queue and request replacement proof. The case and active goal show the correction after the next refresh. **Refresh simulated status** checks immediately.
3. Review and authorize the replacement fictional packet. The officer can approve it and issue a synthetic certificate reference. The corrected submission keeps the same application reference and gets a new receipt.
4. Follow the Stage 5.8 checklist below to reuse the synthetic certificate in the Education workflow. The Education sandbox accepts only a Revenue reference issued to the same demo citizen. The requirement is a fictional rule.

In an outage, an uncertain command stays visible. **Check receipt and retry if eligible** first looks for the original receipt. An unexpired approval can retry the same command. If the approval expired or the case changed, reconcile it and review a new packet. The background worker reads receipts and status without sending applications. Case export includes local simulated activity. Deleting a case clears its local sandbox references and observations. The separate sandbox retains only fictional packets and pseudonymous references for its demo queue and receipts.

## Stage 5.8 document vault and correction workflow

1. Save a Maharashtra college funding goal and choose **Add simulated department journey**. The goal adds a Revenue prerequisite if needed and shows the simulated Education task waiting for Revenue issuance.
2. In the Revenue case, add the original synthetic income proof. Review and confirm its extracted title and reference, then share the selected fields with this case. Review the resulting packet and authorize the simulated submission.
3. In the officer view, request a correction. The active goal reopens the Revenue preparation task when the observation arrives. Add the replacement income proof, confirm and share it, then review and authorize the corrected packet. Approve it in the officer view.
4. Save the issued synthetic certificate to **My documents**. Its downloadable PDF bears a **SYNTHETIC - DEMO ONLY** watermark. The Education case can now receive the confirmed certificate fields and synthetic enrolment letter. Review and authorize that packet and approve it in the officer view.

**My documents** keeps saved PDFs and images private to the account. The demo extracts the title and reference of the built-in PDF templates. Other uploads use manual confirmation and remain private. Document revision changes, revoked sharing and deletion invalidate future packet use. Case deletion clears shares to that case. Documents stored separately remain in the vault until their owner deletes them.

## Stage 6 language and voice

Choose English, हिन्दी, मराठी or ಕನ್ನಡ with **Language**. LokSetu remembers the choice in the browser. The selected language changes common workspace controls, discovery guidance and supported answer explanations. The underlying case data, amounts, identifiers and original source passages remain accessible. Some provider messages, specialist notes and source passages appear in their original language.

With OpenAI configured, use **Record voice** in the conversation, goal, discovery or guided fact form. Stop within 20 seconds. **Transcribe recording** sends that recording to OpenAI. Edit and review the returned text, paying particular attention to names, years and amounts. **Use reviewed transcript** fills the existing field. You still choose whether to send the question or confirm a case value. Set `LOKSETU_VOICE=0` to disable hosted transcription. Typing is available whenever the corresponding text workflow is available.

**Read answer aloud** uses an on-device voice in the answer’s language when the browser provides one. The answer stays visible if playback is unavailable. The automated R10 results cover matched discovery and synthetic speech and identify numeric transcription limitations. [Stage 6 R10 results](../experiments/results/stage6-r10-1/report.md)
## Start in the conversation

In **Questions**, describe what you need help with. LokSetu asks for a missing detail where it changes the possible options. Direct questions still use reviewed answers or official-source search. Enable **Search official websites** when you want hosted interpretation and broader discovery using public wording.

Review the proposed options in the same conversation. Each option shows the action LokSetu can support. Approving the selected plan saves the goal and opens its chosen guided cases. An official-source-only option stays an official handoff. You can also opt into the fictional Revenue and Education journey when it is available.

The conversation shows the next action as cases progress. Guided questions and preparation can be handled in chat. Open the linked case for document operations, official routes or authorization of simulated submissions. To resume, ask for your saved case or select **Continue in conversation** from its case or goal. Separate approval remains required to share documents or send a simulated application.
