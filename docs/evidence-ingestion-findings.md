# Section 2 Source Access Findings

Checked: 3 November 2026. This is a connector feasibility observation, not a retrieval or model-quality experiment.

## Live Access Attempt

The official connector attempted the four registered PIB sources for PM-KISAN, PM-USP CSSS, PM-JAY and PMAY-G. The copyright policy permits accurate reproduction with attribution, excluding third-party content. The connector independently checked robots.txt and could not verify it from this environment. All four attempts ended in `blocked`; no source-page HTTP snapshots were downloaded or published.

The absence of downloadable snapshots must not be reported as successful ingestion. The nine factual notes covering ten services were checked through official public-source research and recorded as `manual_note`. Their hashes identify local notes, not unseen government bytes. All publication reviews are explicitly `assisted`.

## Decisions Supported By This Observation

- Keep explicit per-source access modes and manual/official-handoff states. Public availability and API approval are different concerns.
- Retain the strict robots check. A network/access failure must not silently authorize a crawler.
- Keep source bytes separate from reviewed facts and preserve their capture method.
- Require review of every new revision. Do not automatically publish changed deadlines, eligibility, documents or procedures.
- Preserve detailed verification scope rather than treating every official summary as a complete policy specification.

## Remaining Evidence Work

- Obtain written authorization where site terms require it before enabling downloads or reproduction.
- Recheck PIB robots availability from the intended deployment environment; do not bypass blocks.
- Acquire full authoritative rules and document checklists for Karnataka certificates and Gruha Lakshmi.
- Verify current scholarship academic-year notices and PMAY-G continuation evidence.
- Commission independent domain review before treating the notes as production policy evidence.

The ingestion/parser alternatives will be compared with recorded fixtures and provenance assertions in backend tests. Retrieval quality comparisons begin in Section 3.

## Final Section Checks

Backend and frontend checks were run after Section 2 implementation, not after individual commits:

- 55 backend tests passed, including 33 evidence tests using synthetic fixtures and fake transports/storage.
- Frontend production build passed.
- All 80 development evaluation cases ran without case errors. Every non-latency metric matched the corresponding development slice of the frozen baseline report.
- Publication verification covers all ten service IDs and validates source identity, document/chunk/note digests, review methods, manifest counts, and freshness restoration.
- The locked evaluation test split was not rerun or tuned in Section 2.
