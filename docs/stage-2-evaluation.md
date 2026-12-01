# Stage 2 evaluation preparation

The first evaluation seed targets the Maharashtra income certificate and the SC/Navbouddha post-matric scholarship. It runs the real enquiry and case HTTP routes over a fresh SQLite database for each scenario and repetition. A scripted model and fixture retriever keep replay independent of API credentials. Reports record check results, citation references, case transitions, tool activity, per-step latency, and usage fields. They exclude prompts, answers, raw case values, and access credentials.

## Seed and evidence

The seed contains 10 scenarios covering single-turn and multi-turn flows, plus 10 retrieval probes. Scenario families stay together across the development and validation splits, including across the two task types. The Marathi, Hindi, and Kannada paraphrases are illustrative retrieval probes. Labels have assisted review status and still need independent evidence and language review. Prepare a separately held-out set before candidate selection.

The snapshot directory holds the exact registry, publication, manifest, rule policy, and service scope used by the seed. The report records input digests and evaluates evidence at the publication time. A source expiry or withdrawal step changes the isolated evidence store. A stale revision submits a real outdated revision to the case API, and retrieval or model failures are injected into the relevant boundary. These exercises cover confirmation, linked cases, preparation and resumption, correction, evidence withdrawal, and handoff.

## Run locally

```powershell
python scripts/run_journey_eval.py --split development --split validation --out backend/.data/journey-seed-report.json
python scripts/run_journey_eval.py --task retrieval --split development --split validation --top-k 3 --out backend/.data/retrieval-seed-report.json
python scripts/run_journey_eval.py --task vector-inputs --out backend/.data/embedding-inputs.json
```

The vector inputs command exports the document and query texts keyed by their IDs, with model, dimension, dataset, and corpus metadata. To compare dense and hybrid candidates, replace the values under `documents` and `queries` with their vectors from one embedding model and add `kind: provider` for approved provider outputs or `kind: synthetic` for wiring checks. Supply the resulting file with `--task retrieval --vectors PATH`. The runner checks IDs, digests, dimensions, and vector validity before building the stores. Both candidates use the same corpus and service filter.

For pgvector, install the optional `psycopg[binary]` driver in the evaluation environment, configure `LOKSETU_EVAL_PGVECTOR_DSN` for a dedicated test database with the extension installed, and add `--pgvector`. The runner uses temporary tables and exact cosine search. The implemented Qdrant candidate runs embedded. For an operational store comparison, use comparable on-server deployments and record the transport, hardware, warm-up, and index settings. [pgvector exact search and cosine distance](https://github.com/pgvector/pgvector#querying)

## Verified offline

- Replayed all 10 seed scenarios against the product endpoints. All 10 passed. The tests also replayed them twice to verify scenario isolation and challenged a deliberately incorrect label to verify failure reporting.
- Ran the lexical scorer on the 10 probes at k=3. Recall@3 was 0.80, precision@3 was 0.267, and MRR@3 was 0.70. These describe the assisted seed only.
- Exercised embedded Qdrant and hybrid ranking with synthetic vectors in the contract test. The subsequent pilot used real provider vectors and a local pgvector instance.

## Comparison protocol and results

The approved [Stage 2 pilot report](../experiments/results/stage2-pilot-1/report.md) records the completed retrieval, vector-store, and prompt comparisons. The outline below describes how to extend the pilot for later validation.

The [reserved prompt validation](../experiments/results/stage2-prompt-validation-1/report.md) is complete. The current prompt is the working default. Four cases fully met the rubric and four earned partial credit. Reuse their failures as regression checks and reserve fresh examples for later prompt decisions.

1. **R1 retrieval.** Review the seed labels and add representative paraphrases and unanswerable cases before treating it as a benchmark. On matched cases, compare lexical, dense, and hybrid retrieval at preselected k values. Use the same passages first, then vary chunking separately with explicit passage mappings. Review misses, answer support, and latency alongside Recall@k, precision@k, and MRR@k.
2. **R2 storage.** Reuse the exact same vectors, queries, filters, and corpus across Qdrant and pgvector. Verify result agreement and document tie handling. Measure warm and cold queries, index build/update work, and operational effort on comparable deployments before selecting a store.
3. **R5 read-only model and prompt.** Agree on variants, a call budget and stopping criteria before any paid comparison. The Stage 1 scholarship portal and conditions fixes passed offline and in a targeted live recheck. Compare the agreed model/prompt settings on the same evidence and cases. Track useful clarification, supported answers, abstention, tool reliability, latency, and token cost. Use human review for factual support and ambiguous outcomes. Save the final locked set for release. [Live verification record](connected-journey.md#live-openai-and-qdrant-smoke-test)
