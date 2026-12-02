# Initial Query Resolution Journey

This delivery implements steps 1-5 of the agreed immediate order. The original development plan remains unchanged. Evaluation, paid benchmarking, model comparisons, and promotion decisions are deliberately deferred for joint work.

## Scope And Evidence Audit

| Service | Supported questions | Remaining limits |
| --- | --- | --- |
| Maharashtra income certificate | Purpose, application routes, district document alternatives, conditional items, published 15-day standard | District guidance is not a statewide exhaustive checklist; individual approval and completion are not guaranteed |
| Government of India Post-Matric Scholarship for SC/Navbouddha students in Maharashtra | Scheme identity, published conditions, benefit categories, legacy checklist guidance, academic-year portal route | Current deadline and complete 2026-27 checklist are unverified; conflicting maintenance rates are withheld |
| PM-KISAN | Scheme period, the published landholding condition, benefit-release checks and registration channels | Complete exclusions, current local documents, live forms and payment data require official verification |
| Maharashtra caste certificate | Application route, selected proof alternatives, and distinction from caste validity | Individual eligibility, complete documentary sufficiency, signed-in form, fees and processing times require official verification |
| Karnataka income certificate | Nadakacheri/AJSK route and Tumakuru document examples | Other districts, signed-in form, fees, timing and individual acceptance require official verification |
| Karnataka caste certificate | Nadakacheri/AJSK route, distinction from the combined certificate, and Tumakuru document examples | District requirements, the applicable certificate category, signed-in form, fees and timing require official verification |

Source notes preserve document alternatives, conditional requirements, district boundaries and academic-year limitations. The MahaDBT notice directs 2026-27 applications to MahaDBT 2.0. See the current [service coverage](service-coverage.md) and [hash-bound review records](../data/sources/review_decisions.json).

The evidence is independently worded official-source factual research, not synthetic policy. Capture methods remain `manual_note`; no new source-page snapshot or automated-download authorization is claimed. Reviews are assisted, not independent department or human approval.

## Request Flow

1. A citizen selects a service or describes a goal.
2. OpenAI Responses chooses schema-validated read-only functions: `search_services`, `search_evidence`, or `read_evidence`.
3. Evidence search uses real OpenAI embeddings and Qdrant cosine search, filtered by service.
4. Retrieved IDs and hashes are checked against a consistent current SQLite evidence snapshot. Stale, rejected, changed or unauthorized evidence is withheld.
5. The model asks a clarification, selects relevant evidence passages verbatim, or abstains. Each factual answer needs a retrieved evidence ID and an exact supporting passage.
6. The server validates citations and quotes, attaches authoritative URLs, verification dates and limitations, and records tool/usage events.

The initial implementation displays complete evidence passages verbatim and rejects factual paraphrases. A matching quote alone cannot establish whether a different generated claim is true. Generative paraphrasing, answer completeness, relevance, and citation support will be examined in the deferred evaluation stage. No final eligibility determination or transactional action is exposed to this agent. Academic-year clarification for scholarship documents/application questions is enforced in code.

The loop is bounded to eight model steps, six tool calls, a token budget and an interactive time budget. Traces contain tool activity and validation outcomes, not private chain-of-thought. Citizen query/history text has common identifiers, email addresses and API-key patterns redacted; the profile form from the simulation is not sent to this workflow. Authentication and comprehensive production privacy controls remain in their existing later stage.

## OpenAI And Qdrant Configuration

An unbound question in the primary conversation can use live official-source search if the reviewed catalog has no match. Citizens can also select **Search official websites**. Case conversations continue to use reviewed evidence. Live search shows clickable citations and retrieval dates and can run without a ready Qdrant index. It only receives the public question and optional public clarification context. Set `LOKSETU_LIVE_SEARCH=0` to disable hosted search. Hosted search uses the configured Responses model and incurs usage charges.

Install backend requirements and configure `.env` using `.env.example`. Keep the key on the local machine; never commit it or paste it into a browser form.

```dotenv
OPENAI_API_KEY=your-local-key
LOKSETU_QUERY_MODEL=gpt-6-luna
LOKSETU_QUERY_REASONING_EFFORT=low
LOKSETU_EMBEDDING_MODEL=text-embedding-3-small
LOKSETU_EMBEDDING_DIMENSIONS=1536
LOKSETU_EVIDENCE_QDRANT_PATH=backend/.data/evidence-qdrant
```

OpenAI model and embedding identifiers are configurable. No API key means an explicit setup-required state; the production path never silently substitutes a fake provider or hash embeddings. The Responses adapter uses strict function schemas, structured final output, usage telemetry, bounded network timeouts and `store=False`. Provider calls have automatic retries disabled so retries cannot reset the request budget. Conservative UTF-8 input bounds reserve the next call's input and output before dispatch.

The default routine model uses low reasoning effort to fit the interactive output budget. Set `LOKSETU_QUERY_REASONING_EFFORT` to an empty value for models without that parameter. Encrypted reasoning items are replayed only inside the current request's tool loop; they are not written to history or displayed in traces. These are initial settings, not experimentally promoted choices.

Qdrant defaults to persistent embedded mode for one local application process. Use `LOKSETU_EVIDENCE_QDRANT_URL` and optionally `LOKSETU_QDRANT_API_KEY` for a separate service or multiple workers. Server and CLI must not simultaneously open the same embedded directory. The old `scripts/build_index.py` belongs to the frozen catalog demo; it is not used by this workflow.

With an API key configured, the backend checks current reviewed evidence at startup and every 30 seconds. A changed corpus triggers a background generation build, which uses paid embedding calls. SQLite records the build lease and a five-minute retry interval for a failed generation. A stopped worker can be replaced after its lease expires. Set `LOKSETU_BACKGROUND_INDEX=0` for operator-driven builds only.

Each generation records the embedding model, dimensions, corpus fingerprint, chunk count and physical collection. The worker checks the Qdrant point count and confirms that the reviewed corpus still matches before it atomically promotes the generation. The previous collection is retained for inspection and recovery. While a new corpus is waiting for its index, questions report that search is being prepared and official portal links remain available. Search revalidates evidence after fetching results.

```powershell
python scripts/build_evidence_index.py --describe
# With OPENAI_API_KEY configured; this makes paid embedding calls:
python scripts/build_evidence_index.py
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

The indexing CLI supports manual builds and `--rebuild` for a forced replacement. With embedded storage, stop the server before running the indexing CLI. To use the UI, start `npm.cmd run dev` under `frontend` and open the reported URL.

## API

- `GET /query/status` returns configuration, current evidence counts and index readiness without provider requests.
- `POST /query`: `message`, optional `selected_service_id`, optional returned `session_id`.
- Response: answer status, supporting citations/quotes, verification limits, official portals, actual tool trace, token usage and latency.
- Statuses: `answered`, `clarification`, `abstained`.
- Provider setup, index preparation or Qdrant-open failures use explicit 503 responses. Provider/tool/output failures during a turn return an auditable abstention.

Short redacted conversation history supports clarification across turns. Each factual answer must retrieve current evidence again; prior assistant text is not authoritative evidence. `/chat` and the frozen deterministic runtime retain their original contract.

## Verification Boundary

Backend unit/contract checks, real embedded-Qdrant integration checks with fake embeddings, and frontend build/browser checks run only after steps 1-5 are integrated. These checks verify implementation behavior. They do not run the evaluation harness, modify locked datasets, claim measured quality improvements, or select a winning configuration. Live OpenAI calls require a locally configured API key and available account access.

Implementation references: [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling), [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs), [embeddings](https://developers.openai.com/api/docs/guides/embeddings), [Qdrant local mode](https://github.com/qdrant/qdrant-client#local-mode), [Qdrant Query API](https://api.qdrant.tech/api-reference/search/query-points).

## Checks Performed

- 80 backend tests passed, including real embedded-Qdrant integration with explicitly synthetic test embeddings.
- Frontend production build passed.
- Desktop and mobile Playwright checks passed for the actual missing-key state and mocked HTTP answer, citation, error and simulation-navigation flows; no page errors or mobile horizontal overflow were found.
- No live OpenAI calls were made because no key was configured. Model quality, retrieval quality and research evaluation remain unmeasured.
- The development plan and evaluation datasets are unchanged. GitHub Actions CI has been removed for now; checks are run locally when requested. The OpenAI/Qdrant research evaluation is deferred.
