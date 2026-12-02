# LokSetu

LokSetu is a text-first, multi-agent prototype for Indian government services and schemes. It helps a citizen describe a need in ordinary language, discover relevant services, check eligibility, prepare a document/form checklist, submit through simulated government adapters, and track application status with an audit trail.

The v1 scope covers central Indian services/schemes plus Maharashtra and Karnataka. It uses official public sources for grounded service knowledge and simulated transactional APIs where real government submission/status integrations require credentials, OTP, captcha, or protected access.

## V1 Features

- Query resolution for services and schemes using a curated official-source catalog.
- Framework-neutral multi-agent workflow with explicit routing, discovery, eligibility, form, application, and answer-composition steps.
- Deterministic eligibility checks and form validation for safety-critical decisions.
- Simulated application submission and tracking behind a typed adapter interface.
- Audit events for routing decisions, retrieval, eligibility, validation, submission, and tracking.
- Qdrant-ready retrieval infrastructure, with local keyword fallback for easy development.
- React UI for chat, profile input, service candidates, eligibility, documents, form review, status timeline, and audit inspection.
- Evaluation harness for comparing the multi-agent workflow with simpler baselines.

## Target Product And Research Plan

The first screen provides read-only query assistance for income and caste certificates in Maharashtra and Karnataka, the Maharashtra SC/Navbouddha post-matric scholarship, and PM-KISAN. It uses OpenAI Responses function calling, OpenAI embeddings and Qdrant over current approved evidence. Configure `OPENAI_API_KEY` locally using `.env.example`. The deterministic application simulation remains available as a separate view. [Service coverage](docs/service-coverage.md) · [Query setup](docs/query-journey.md)

The **My cases** tab adds a [connected citizen journey](docs/connected-journey.md): persistent confirmed facts and evidence, versioned partial eligibility assessments, district-specific document preparation, linked prerequisite cases, resumable preparation sheets, policy-change impact and provenance-labeled tracking. Case preparation works without an OpenAI key. Official requirements remain subject to the documented evidence limits; real government submission and approved tracking are not configured. Use fictional personal information while testing the prototype.

V1 is the deterministic control workflow. The target product adds bounded LLM planning, typed tool calling, specialist delegation, live official-source evidence, consented data access, and one provider-approved application or tracking integration. Development and evaluation proceed together: each capability keeps a baseline, an implementation, a reproducible experiment, and an acceptance gate.

The frozen control is tagged as `baseline-v1`. Set `LOKSETU_RUNTIME_MODE=deterministic` to select it explicitly; this remains the default until an evaluated candidate is promoted.

- [Final product specification and current implementation boundary](docs/final-product-spec.md)
- [Eight-stage implementation and experiment plan](docs/eight-stage-plan.md)
- [Remaining product work, research preparation and experiments](docs/remaining-work-and-experiments.md)
- [Original development plan (preserved)](docs/development-plan.md)
- [Earlier product contract](docs/product-spec.md)
- [Delivery roadmap](docs/roadmap.md)
- [Research and experiment plan](docs/research-plan.md)
- [Official integration strategy](docs/integration-strategy.md)
- [Architecture decisions](docs/architecture.md)

## Source Strategy

The curated v1 catalog references:

- myScheme: national scheme discovery and scheme detail pages.
- National Government Services Portal: searchable service listings.
- API Setu: government API discovery and integration patterns.
- DigiLocker and UMANG: document and service ecosystem references.
- ServicePlus: service delivery, application, and tracking workflow pattern.
- Maharashtra Aaple Sarkar and MahaDBT: Maharashtra certificates and benefit workflows.
- Karnataka Seva Sindhu: Karnataka certificate, welfare, and status workflows.
- data.gov.in: open government datasets and API catalog for research/evaluation support.

See [docs/source-registry.md](docs/source-registry.md) for the registry used by v1.

Section 2 adds a separate [official evidence pipeline](docs/evidence-pipeline.md), with access-policy gates, HTML/PDF parsing, private local/S3 snapshots, freshness checks, review history, and administrative APIs. The [published evidence](data/sources/README.md) contains source-checked factual notes for ten services with explicit capture methods and limitations. It does not replace the frozen catalog. Live PIB fetch attempts were blocked at robots verification; see the [recorded findings](docs/evidence-ingestion-findings.md).

## Repo Layout

```text
backend/        FastAPI app, workflow, agents, rules, adapters, tests
frontend/       React + Vite citizen-facing UI
data/           Curated service catalog, source registry, evaluation data
experiments/    Baseline configs and evaluation outputs
docs/           Architecture, ADRs, and research report
scripts/        Ingestion, indexing, and evaluation utilities
```

## Local Setup

For the repeatable fictional demo, use the [local demo runbook](docs/local-demo-runbook.md). The launcher starts the two backends and frontend, and the guide covers recorded replay, reset, and restore.

Python 3.11 is recommended because many AI and vector packages lag the newest Python releases.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
docker compose up -d qdrant
uvicorn app.main:app --reload --app-dir backend
```

In another shell:

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

PowerShell may block `npm.ps1`; use `npm.cmd` on Windows.

## Verification

Backend pure-Python tests:

```powershell
py -3.11 -m unittest discover -s backend\tests
```

Evaluation harness:

```powershell
py -3.11 scripts\run_eval.py --dataset data\eval\gold_queries.jsonl
```

## Limitations

- V1 does not perform real protected government submissions.
- Eligibility logic is a demo rule layer over curated records, not legal advice.
- Multilingual support starts with language detection, multilingual keywords, and response labels; full translation/voice is planned after the text workflow is stable.
- Official source content should be periodically refreshed before any real deployment.
