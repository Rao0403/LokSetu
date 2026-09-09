# LokSetu V1 Architecture

LokSetu v1 is intentionally small: one FastAPI backend, one React frontend, curated JSON data, Qdrant-ready retrieval infrastructure, and SQLite app state. The architecture separates agent decisions from deterministic checks so the project can be evaluated and defended.

## Current V1 Workflow

1. **Intent Router** detects whether the user wants discovery, eligibility, documents, form preparation, submission, or tracking.
2. **Service Discovery Agent** searches the curated catalog and boosts records that match the citizen profile state.
3. **Eligibility Agent** runs deterministic rules from the selected service record.
4. **Form Agent** creates a reviewable application draft and identifies missing required fields.
5. **Application Agent** calls the simulated government adapter for submission or status tracking.
6. **Answer Composer** returns a concise response with citations and audit events.

The v1 orchestrator is framework-neutral and explicit. A future LangGraph, CrewAI, or LlamaIndex implementation can be benchmarked against this baseline without changing the external API.

## Target Workflow

The target runtime keeps the same external API but replaces the fixed decision path with a bounded supervisor and typed case state:

```text
citizen message
  -> supervisor: classify, clarify, and plan
  -> research agent -> official-source retrieval tools
  -> eligibility agent -> versioned deterministic rules
  -> document/form agent -> validation tools
  -> confirmation gate
  -> integration agent -> approved provider adapter
  -> receipt/status agent -> audit and response
```

The supervisor may delegate and re-plan after a tool result, but it cannot execute an external action directly. Every proposed tool call is schema-validated, allow-listed, authorized against the current case state, bounded by step/time/tool budgets, and recorded. Submission, consent, payment, and other irreversible operations require an explicit citizen confirmation. See [the product contract](product-spec.md), [the roadmap](roadmap.md), and [ADR 0004](adr/0004-develop-and-evaluate-in-parallel.md).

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
