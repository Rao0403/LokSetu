# ADR 0004: Develop and Evaluate in Parallel

## Status

Accepted.

## Decision

LokSetu will develop the product and research the architecture in parallel using short vertical slices. The current deterministic workflow remains a frozen control baseline while LLM agents, tools, planning, retrieval, and integrations are introduced behind stable interfaces and feature flags.

## Rationale

- A product-only sequence would make it difficult to identify which architectural choices improved outcomes.
- A research-only sequence would optimize toy components before the full workflow and safety boundaries exist.
- A stable baseline allows paired comparisons and makes negative results useful.
- Interfaces let simulated, sandbox, and real providers share the same tests.

## Operating Rules

- Every capability has a baseline, an implementation, an evaluation, and an acceptance gate.
- Read-only LLM capabilities ship before external actions.
- Models propose structured actions; deterministic middleware authorizes and executes them.
- All external actions require citizen confirmation and an audit event.
- Real providers are added one narrow integration at a time and never block the simulated path.
- Experiment outputs record enough metadata to reproduce the result.

## Consequences

The repository will temporarily contain multiple implementations and more telemetry than a small application normally needs. This is intentional: the extra structure is the evidence needed to defend the final architecture.

