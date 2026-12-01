# Official Evidence

`source_registry.json` is the original catalog's reference list. It is not proof of a source fetch, reuse authorization, or current policy correctness.

`evidence_registry.json` is the versioned connector registry. Each source declares exact allowed government hosts, its access/reuse policy, refresh interval, jurisdiction, service coverage and evidence limitations. myScheme is permission-required. Department and district sources with prior-permission reproduction policies are manual-only. Never change a source to `fetch` merely because it is publicly readable.

`research_notes.json` contains independently worded factual notes checked against public official sources on 3 November 2026. Each note identifies its precise verification scope. English notes derived from Marathi guidance are identified by the note language and original source language. They are not downloaded source-page snapshots.

`review_decisions.json` records explicit hash-bound assisted review decisions. The reviewer is Codex; no independent human, legal or department approval is claimed. Human review is supported by the same contract.

`published_evidence.json` and its manifest contain 14 approved factual notes covering ten catalog service IDs. Three services are enabled in `query_scope.json`. The Stage 5 expansion adds PM-KISAN with a rechecked Cabinet release and a source note on verification and registration. NSP coverage in the archive is specifically PM-USP CSSS. MahaDBT coverage is specifically the SC/Navbouddha post-matric scholarship. See the [active service coverage](../../docs/service-coverage.md).

Coverage is not evidence completeness. In particular, the Karnataka certificate note establishes service identity only, Gruha Lakshmi exclusions remain unverified, and current application windows are not established by these notes. Source scope limitations must accompany any later RAG answer. Eligibility rules remain a later, separate reviewed artifact.

## Reproduce The Publication

From the repository root, with backend dependencies installed:

```powershell
python scripts/ingest_sources.py --db backend/.data/evidence-review.sqlite3 import-notes data/sources/research_notes.json
python scripts/ingest_sources.py --db backend/.data/evidence-review.sqlite3 review-batch data/sources/review_decisions.json
python scripts/ingest_sources.py --db backend/.data/evidence-review.sqlite3 --out backend/.data/reproduced-evidence.json export --include-stale
```

Use a fresh review database for reproduction. Document and chunk hashes reproduce; export time changes. `--include-stale` preserves archived approvals with their original verification dates. Runtime freshness checks still withhold expired material. Snapshot note bytes are reconstructed in ignored local storage. The published hashes refer to note bytes for `manual_note` records and original response bytes only for `http` records.

Raw HTML/PDF source bodies stay in ignored local storage or the configured S3 bucket. The repository contains no raw government pages or citizen documents. Synthetic parser fixtures are stored separately under backend tests and are never presented as government evidence.
