# Official Evidence Pipeline

Section 2 adds an evidence layer alongside the frozen deterministic catalog. The chat workflow still uses the catalog; Section 3 will compare retrieval over reviewed evidence. Publishing a source note never silently changes eligibility rules.

## Data And Storage

- `SourceSpec` declares policy, exact allowed hosts, jurisdiction, service IDs, language and freshness interval.
- `SourceDocument` identifies the source, capture time/method, response or note hash, extraction hash, private snapshot URI and review status.
- `EvidenceChunk` retains section, PDF page, language and document/source references.
- `EvidenceReview` binds an explicit approval or rejection to a document hash, reviewer, method and timestamp.
- SQLite stores documents, chunks, source state, refresh jobs and their attempts, review tasks and review history. Raw snapshots are ignored under `backend/.data/source-snapshots` by default, outside version control.
- Configure `LOKSETU_SOURCE_S3_BUCKET` and optionally `LOKSETU_SOURCE_S3_PREFIX` for encrypted S3 objects. AWS credentials use the SDK credential chain; never put credentials in source records. Deployment and bucket provisioning belong to Section 11.

Local snapshot names and S3 keys are content-addressed. HTTP captures hash original response bytes; manual captures hash factual-note bytes. A manual note never establishes that original source HTML/PDF bytes were downloaded. `published_on` and `effective_on` remain unknown unless verified; neither a footer update nor an HTTP Last-Modified header is treated as a policy commencement date.

## Fetch And Parse

Only `fetch` sources with reviewed reuse policy can perform requests. The connector verifies exact HTTPS hosts, public DNS addresses, robots directives, redirect destinations and target-path permissions. Connections use the validated public IP with the original Host header and TLS hostname verification; keep-alive reuse is disabled. It identifies itself, rate-limits per host in SQLite across refresh jobs, honors crawl delays, uses conditional requests, limits snapshots to 20 MiB and bounds retries/timeouts. robots failures, login/challenge responses and policy restrictions produce explicit blocked/manual states. There is no CAPTCHA or authentication bypass.

HTML extraction removes navigation and form controls while retaining article headings, lists and table rows. ASP.NET form wrappers are unwrapped. PDF extraction retains one-based page references; encrypted, malformed and image-only documents require manual handling. No OCR accuracy is implied. All content changes require review, even if a parser cannot classify their importance.

## Operator Commands

Run from the repository root with backend requirements installed. Global options precede subcommands.

```powershell
python scripts/ingest_sources.py list
python scripts/ingest_sources.py status
python scripts/run_evidence_worker.py --schedule-only
python scripts/run_evidence_worker.py --once
python scripts/run_evidence_worker.py --poll-seconds 60
python scripts/ingest_sources.py refresh --source pib-pm-kisan
python scripts/ingest_sources.py diff DOCUMENT_ID
python scripts/ingest_sources.py review DOCUMENT_ID --sha256 CONTENT_SHA256 --decision approved --reviewer REVIEWER --method human --notes "Reviewed against the current official source and applicable amendments."
python scripts/ingest_sources.py --out backend/.data/evidence-export.json export
```

The API and `--schedule-only` record due work without contacting sources. Run the worker against the same database and registry as the API. `--once` schedules due work and processes one eligible job. Without either flag the worker polls continuously, only fetching sources permitted by their current access policy. Stale manual sources create recheck tasks, changed documents create revision review tasks, and expired fetch policies create access review tasks. Queueing or inspecting a task leaves evidence dates unchanged.

One refresh batch is active per database. The worker persists each source attempt and schedules bounded retries for transient failures. If a worker stops, another worker can resume the batch after its lease expires. Use `python scripts/ingest_sources.py recover-job JOB_ID` to close a stuck job manually, including a pre-lease job left running by an older version.

The direct `refresh` command returns exit code 2 if results require intervention or the job is waiting for a retry. Review decisions bind to a single revision. Rejecting a new revision leaves it unpublished, and a return to previously seen bytes still requires a new review. A 304 or identical response updates source freshness without generating a new approval.

## API

`GET /evidence?service_id=...` returns approved, current, fresh evidence only. It excludes private snapshot URIs and retains verification scope. The committed publication seeds a new default database after its manifest claims, source identities, note/extraction hashes, verification dates and review bindings validate. Exported source checks preserve successful revalidation dates when a database is restored. Registry identity changes withhold old evidence and cannot reuse another resource's HTTP validators. Custom registries are not seeded from the default publication.

Administrative operations accept an administrator account session or the configured `LOKSETU_ADMIN_TOKEN` as an `Authorization: Bearer TOKEN` header. Account-based reviews record the signed-in administrator as the reviewer.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/admin/evidence/sources` | Policies, freshness, latest checks and publication state |
| GET | `/admin/evidence/documents` | Paginated document revisions |
| GET | `/admin/evidence/documents/{id}` | Candidate document and extracted chunks |
| GET | `/admin/evidence/documents/{id}/diff` | Compare candidate with published evidence |
| POST | `/admin/evidence/documents/{id}/reviews` | Hash-bound approval or rejection |
| POST | `/admin/evidence/refresh-jobs` | Queue a batch of registered source IDs for the worker |
| POST | `/admin/evidence/schedule` | Queue due work using registry access and freshness rules |
| GET | `/admin/evidence/refresh-jobs/{id}` | Job results, attempts and next scheduled retry |
| GET | `/admin/evidence/review-tasks` | Review tasks filtered by `open`, `completed` or `superseded` |

Review request fields are `content_sha256`, `decision` (`approved`/`rejected`), `reviewer`, `review_method` (`human`/`assisted`) and `notes`. Changed evidence stays unpublished until approved. If the latest revision differs from the active revision, current-answer reads withhold the old revision as well. Failed checks and stale evidence also withhold current answers; administrators can inspect their history.

Approval updates the reviewed publication in the same transaction as the review record. The query backend detects changes to searchable evidence and builds the next Qdrant generation in the background. The [query journey guide](query-journey.md) describes rebuilds, recovery and configuration.

## Current Publication Limits

See [source access findings](evidence-ingestion-findings.md) and [data documentation](../data/sources/README.md). Nine assisted factual notes cover ten service IDs, with explicit gaps. No original HTTP source snapshots were acquired in this environment. Complete rules, checklists and deadlines require further authorized evidence collection and domain review. The published data is real-source factual research, while parser/connector fixtures are synthetic and labelled as such.
