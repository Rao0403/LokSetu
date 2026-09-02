# ADR 0002: Qdrant as Default Retrieval Target

## Status

Accepted for v1.

## Decision

LokSetu v1 includes Qdrant as the default vector database target through Docker Compose, while keeping a local keyword fallback for zero-dependency development and tests.

## Rationale

- Qdrant is straightforward to run locally with Docker.
- It supports metadata payloads, filtering, and hybrid-search experiments that matter for government-service retrieval.
- It keeps semantic search infrastructure separate from application state.

## Consequences

- Docker is part of the recommended local setup.
- The first commit does not require Qdrant for unit tests or backend logic.
- Retrieval experiments must document whether results came from keyword fallback, dense vectors, or hybrid search.
