# Conversation assistance validation

This development check compares the separate goal and case path with in-chat guidance on fictional scenarios. It uses existing evidence and capabilities. Official-source search for the mixed case uses a fixture. No held-out examples were used.

| Scenario | Previous behavior | In-chat result |
| --- | --- | --- |
| Vague household hardship | Saving the vague statement produced a verification task. The citizen had to supply a more specific search. | The conversation asked what help was needed and which state applied, then offered the matching guided option. The browser went from the initial conversation to a confirmed case fact without switching workspaces. |
| Guided service plus unfamiliar official route | The saved goal could contain both, with the outside option handled as a handoff. | The conversation proposed both with provenance. Selecting only the official option created a handoff task and no case. |
| Resume an existing case | A citizen could reopen the goal or case from its workspace and request guidance. | A named saved case resumed from chat. The same case and next action returned after resumption. Another account did not receive the case. |
| Simulated correction | The stored goal reopened the affected preparation task. | The conversation surfaced the correction and pointed to the affected Revenue case. It did not resubmit the packet. |

The checks also rejected fabricated selections, approvals from another account and non-boolean confirmation, and verified that retrying the same approval preserves a single case. The browser tested the clarification, approval, guided fact confirmation and resumption sequence. These are fixture and browser results. User effort remains for the owner walkthrough.

## Hosted intent probe

Four valid input fixtures compared the same local and hosted intent path. The hosted classifier matched **4/4** expected routes and the local fallback matched **1/4** on this deliberately difficult sample. The direct factual question remained a question. The hosted classifier recognized three requests stated as a situation, including the Hindi hardship example. This small sample checks the request path and routing output, and does not measure general accuracy or live-source coverage.

The first Hindi attempt was corrupted by shell encoding. It is retained in the ledger and excluded from the accuracy count. The corrected Unicode attempt is included. All five provider requests used 778 input tokens and 411 output tokens, approximately **USD 0.00028** at the pinned GPT-6 Luna rates. The probe used no hosted web-search calls. [Live intent ledger](live-intent.jsonl)

Reproduce the behavioral fixtures with `python -m pytest -q backend/tests/test_conversation_assistance.py` and the browser flow with `python scripts/smoke_connected_journey.py`.
