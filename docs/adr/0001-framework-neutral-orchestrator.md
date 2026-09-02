# ADR 0001: Framework-Neutral Orchestrator First

## Status

Accepted for v1.

## Decision

LokSetu v1 starts with a custom, explicit state-machine orchestrator instead of adopting LangGraph, CrewAI, or LlamaIndex as the main runtime.

## Rationale

- The workflow is small enough to express directly.
- Every routing decision and intermediate result can be audited without framework-specific behavior.
- The implementation becomes a baseline for future framework experiments.
- The public API remains stable if a later experiment replaces the internal orchestrator.

## Consequences

- V1 has less built-in workflow tooling than a framework-based implementation.
- The research track must compare this baseline against at least one mature orchestration framework before final portfolio polish.
