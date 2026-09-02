# LokSetu V1 Architecture

LokSetu v1 is intentionally small: one FastAPI backend, one React frontend, curated JSON data, Qdrant-ready retrieval infrastructure, and SQLite app state. The architecture separates agent decisions from deterministic checks so the project can be evaluated and defended.

## Workflow

1. **Intent Router** detects whether the user wants discovery, eligibility, documents, form preparation, submission, or tracking.
2. **Service Discovery Agent** searches the curated catalog and boosts records that match the citizen profile state.
3. **Eligibility Agent** runs deterministic rules from the selected service record.
4. **Form Agent** creates a reviewable application draft and identifies missing required fields.
5. **Application Agent** calls the simulated government adapter for submission or status tracking.
6. **Answer Composer** returns a concise response with citations and audit events.

The v1 orchestrator is framework-neutral and explicit. A future LangGraph, CrewAI, or LlamaIndex implementation can be benchmarked against this baseline without changing the external API.

## Data Flow

```text
Citizen message + profile
  -> /chat
  -> router
  -> catalog retrieval
  -> deterministic eligibility
  -> form draft or simulated adapter
  -> answer + citations + audit events
```

## Storage

- **Qdrant:** vector database target for retrieval experiments and future semantic search.
- **SQLite:** sessions, applications, status timelines, and audit events.
- **JSON catalog:** curated v1 records with source URLs, eligibility rules, documents, form fields, and status flows.

## API Surface

- `GET /health`
- `GET /sources`
- `GET /services`
- `GET /services/{service_id}`
- `POST /chat`
- `POST /applications/{service_id}/submit`
- `GET /applications/{application_id}`
- `GET /audit/{session_id}`

## Evaluation Strategy

The experiment harness measures service discovery, top-1 accuracy, eligibility accuracy, citation presence, audit coverage, and latency. The first baseline is the explicit multi-agent workflow; future baselines should include single-RAG, single-LLM, framework orchestrators, and retrieval ablations.
