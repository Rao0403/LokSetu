# LokSetu

LokSetu is a multilingual, evidence-grounded AI citizen agent for Indian government services. Describe an objective in ordinary language. LokSetu finds official information, builds a plan around relevant services, coordinates saved cases, and adapts when facts, policy, or application outcomes change. It executes citizen-authorized actions through an independent fictional department sandbox.

![LokSetu conversation](docs/media/conversation.png)

**[Run the flagship demo](docs/local-demo-runbook.md#run-the-flagship)** · **[Open the recorded replay locally](http://127.0.0.1:5173/#recorded-replay)** · **[Architecture](docs/architecture.md)**

| Coverage | What you can do |
| --- | --- |
| Broad official-source enquiries and discovery | Ask for cited guidance or discover named schemes, published requirements, unresolved criteria, and official handoff routes. |
| Six guided journeys | Manage cases for Maharashtra income and caste certificates, the Maharashtra SC/Navbouddha post-matric scholarship, Karnataka income and caste certificates, and PM-KISAN. Reviewed rules and checklists apply within their stated jurisdiction and period. |
| Simulated cross-department execution | Authorize fictional Revenue and Education packets, follow receipts, and recover from officer corrections. All simulated decisions and certificates are fictional. |

[Service coverage and applicability](docs/service-coverage.md)

## Citizen experience

The conversation is the starting point for questions, goals, attachments and saved journeys. LokSetu can propose a plan, ask for missing facts, run preliminary eligibility checks, help prepare an application, and show the next action. Separate workspaces let citizens inspect their goals, cases, documents, updates, and authorizations.

- Reviewed-source RAG and optional live search use official citations. Structured options distinguish guided services from official handoffs.
- Persistent goals use a service capability registry and a validated dependency graph. Workers observe department events and evidence changes, update progress, and prepare the next permitted action.
- Guided cases can offer a state of residence or application district already confirmed in another case in the same jurisdiction. The citizen chooses whether to confirm it again or enter a different answer.
- The private document vault extracts fields from PDF text and local OCR. Citizens review missing values and conflicts, confirm fields, and authorize selective reuse. Preparation PDFs include unresolved requirements and official links.
- English, Hindi, Marathi, and Kannada support text, mixed-script values and editable speech transcripts. Playback uses the device’s available voices. Verify critical values before using a transcript.
- Account ownership, scoped consent and payload-bound authorization protect cases and transactions. Citizens can inspect the history and revoke sharing or delete active records.

## Architecture

~~~mermaid
flowchart LR
    UI[Conversation and saved journeys] --> API[FastAPI and account ownership]
    API --> Discovery[Intent and structured discovery]
    Discovery --> Evidence[Reviewed evidence and Qdrant]
    Discovery --> Search[Optional official-source search]
    Discovery --> Proposal[Structured task proposal]
    Proposal --> Guard[Capability and dependency validation]
    Guard --> Goal[Persistent execution engine]
    API --> Vault[Private vault, PDF text and OCR]
    Goal --> Cases[Cases, reviewed rules and preparation]
    Vault --> Cases
    Cases --> Auth[Consent and payload-bound authorization]
    Auth --> Sandbox[Independent Revenue and Education sandbox]
    Sandbox --> Worker[Event and receipt reconciliation]
    Evidence --> Worker
    Worker --> Goal
    Goal --> State[(SQLite)]
    Cases --> State
    Vault --> State
    Worker --> UI
~~~

AI helps interpret ambiguous goals, propose tasks, and explain evidence. Deterministic components enforce service capabilities, approved prerequisites, fact confirmation, and safe transaction boundaries. Revision checks guard concurrent edits. Idempotent commands and receipt lookup let the system reconcile an uncertain submission. Corrections trigger a revised packet and renewed approval. Evidence publication can invalidate stale guidance and preparation reviews. [Architecture decisions](docs/adr)

## Flagship demonstration

1. Describe an education-funding need in Maharashtra. Review the scholarship option and approve the simulated Revenue prerequisite.
2. Add and confirm fictional income proof, share the required fields, and authorize the simulated application.
3. A demo officer requests replacement proof. LokSetu suggests a saved replacement, prepares a new packet after sharing, and waits for renewed authorization.
4. Revenue approves the correction and issues a watermarked synthetic certificate. LokSetu saves it and advances Education preparation. Share the certificate and enrolment letter, authorize the fictional scholarship packet, and follow the Education outcome.

![Simulated Revenue and Education journey](docs/media/simulated-journey.png)

The recorded replay shows seven captured checkpoints and works without sign-in or API calls. The certificate prerequisite in this demonstration is fictional. Check the applicable academic year, current scholarship checklist and individual eligibility with the official department.

## Run locally

Use Python 3.11, Node and npm. On Windows, image and scanned-PDF OCR needs the [Microsoft Visual C++ runtime](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/).

~~~powershell
python -m pip install -r backend/requirements.txt
npm.cmd ci --prefix frontend
python scripts/local_demo.py start
~~~

Open [the app](http://127.0.0.1:5173). The launcher starts the frontend, citizen API and independent department sandbox on ports 5173, 8000 and 8011. Run `python scripts/local_demo.py officer` for local officer credentials and sign in from a separate browser profile.

Set `OPENAI_API_KEY` in `.env` and use `python scripts/local_demo.py start --live` for optional hosted assistance, official search and speech. Hosted usage can incur charges. The default local launcher uses no OpenAI calls. With the launcher stopped, run `python scripts/local_demo.py reset` for a fresh fictional generation, or use `python scripts/local_demo.py start --replay-only` to open the recording. Reset preserves old generations and backups.

For separate terminals, set the same `LOKSETU_SANDBOX_TOKEN` (at least 24 characters) and `LOKSETU_SANDBOX_PORT` in both backend terminals. Start the sandbox, API and frontend as follows.

~~~powershell
python -m uvicorn app.integrations.department_sandbox:local_department_app --factory --app-dir backend --host 127.0.0.1 --port 8011 --no-access-log
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --no-access-log
npm.cmd --prefix frontend run dev -- --host 127.0.0.1 --port 5173
~~~

For that independent setup, provision an officer with `python scripts/create_local_admin.py demo-officer` using the same citizen database configuration as the API.

[Full local setup, recovery and demo steps](docs/local-demo-runbook.md)

## Research and engineering decisions

| Observation | Product decision |
| --- | --- |
| Dense retrieval ranked the expected passage first on 13/13 answerable probes. Qdrant and pgvector agreed on 120 top-three operations. | Retain dense Qdrant with service filtering, evidence applicability and citation checks. [Retrieval and store pilot](experiments/results/stage2-pilot-1/report.md) |
| Both reviewed-answer prompts passed 10/12 development questions. On the harder planning comparison, AI interpretation plus local planning scored 58/64, fully local scored 50/64, and AI interpretation plus broader AI planning scored 44/64. | Use AI for semantic interpretation and bounded proposals. Execute dependencies and sensitive state changes deterministically. [Prompt comparison](experiments/results/stage2-pilot-1/report.md) · [Harder planning](experiments/results/harder-planning-comparison-1/report.md) |
| Three paired goal-led and case-led fixtures reached their expected outcomes. Persistent goals coordinated mixed branches and guarded prerequisites. | Preserve direct cases for simpler work and goal orchestration for multi-service objectives. [Goal comparison](experiments/results/stage5-goals-1/report.md) |
| The recovery checks covered outage, receipt recovery, restart, reset, backup and restore, ownership and deletion. | Keep transactions idempotent and reconcile before retrying uncertain submissions. [Operational results](experiments/results/stage7-local-demo-1/report.md) |
| Local extraction found 14/14 fields across three independently generated fictional documents. Original speech replay improved from 10/16 to 14/16 with normalization. | Keep OCR local and require review of important extracted or spoken values. The Kannada sample still needed correction. [Document and language refinements](experiments/results/product-refinements-1/report.md) |
| Local profiling found repeated evidence parsing and unnecessary write locking on unchanged goals. The earlier hosted search took 3.6–10.0 seconds across four pilot turns. | Reuse validated public evidence with freshness checks, keep stable goal reads read-only, and show feedback as soon as a request starts. [Performance measurements](experiments/results/product-polish-1/report.md) · [Hosted pilot](experiments/results/stage5-official-search-1/report.md) |

The findings come from specific development probes, synthetic fixtures and documented evaluation splits. See each protocol for its sampling and limits. They do not establish population-level performance.

## Verify and reproduce

~~~powershell
python -m pytest -q backend/tests
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend exec playwright install chromium
python scripts/smoke_connected_journey.py
python scripts/check_demo_recovery.py
python scripts/run_eval.py --dataset data/eval/core_cases.jsonl --compare-to experiments/results/baseline-v1-core/report.json --fail-on-case-error
python scripts/profile_product.py
~~~

Set `LOKSETU_BROWSER_CHANNEL=msedge` in the environment to use installed Edge. The browser exercise uses disposable databases and mocked or recorded provider responses. The legacy simulation and audit endpoints are excluded from the citizen API. The frozen baseline stays reproducible through `run_eval.py`. [Experiment archive](experiments/README.md)

| Directory | Contents |
| --- | --- |
| `frontend/` | Conversation, managed workspaces, officer UI and recorded replay |
| `backend/app/` | FastAPI, evidence and retrieval, goals, cases, local OCR and department sandbox |
| `data/` | Scoped policy, reviewed publications, service catalog and evaluation inputs |
| `scripts/` and `experiments/` | Local operations, verification tools and experiment results |
| `docs/` | Runbook, coverage, architecture notes and historical plans |

## Limits

LokSetu is a local demonstration with fictional personal data. Actual departments decide eligibility and acceptance. Real government transactions, production deployment, regional-script and handwriting OCR validation, and participant studies remain future work. Backups retain captured data independently from active case and document deletion.
