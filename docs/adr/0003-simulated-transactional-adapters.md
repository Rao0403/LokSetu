# ADR 0003: Simulated Transactional Adapters

## Status

Accepted for v1.

## Decision

Application submission and tracking in v1 use simulated government adapters behind the same interface expected for future real integrations.

## Rationale

- Real submission/status systems often require login, OTP, captcha, payment, private data, or partner credentials.
- The portfolio demo still needs an end-to-end journey from query to application tracking.
- Simulated adapters make tests deterministic and safe.

## Consequences

- V1 must clearly label submitted applications as simulated.
- The adapter contract should remain stable so real public or approved APIs can be added later.
- Demo status timelines are representative, not authoritative government records.
