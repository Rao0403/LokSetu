# Official Data and Integration Strategy

## Three Integration Classes

### A. Public official information

Use official government pages, PDFs, open-data catalogues, and public search endpoints for service discovery and explanatory evidence. Store the URL, publisher, retrieval time, content hash, page or section location, and review state. Information is not considered production-ready merely because its domain ends in `.gov.in`.

### B. Approved data and document APIs

Use APIs only through provider-approved credentials and documented consent flows. Examples to investigate are API Setu marketplace services and DigiLocker requester integrations. These may require organization registration, provider approval, OAuth credentials, consent, and contractual or legal review.

### C. Transactional government services

Submit or track applications only through an official API or an explicitly approved integration. Each provider gets an adapter with typed request/response schemas, authentication, idempotency, retries, reconciliation, and audit events. Login, OTP, captcha, payment, and private portal automation are never bypassed.

## Source Pipeline Target

```text
source registry
  -> scheduled connector
  -> raw snapshot and content hash
  -> structured extraction
  -> evidence and service-record diff
  -> human review for material changes
  -> versioned retrieval index and rules
```

The index should distinguish explanatory evidence from executable eligibility rules. A model can summarize evidence, but a rule change must be reviewed and versioned before it affects eligibility screening.

## Integration Priority

1. Improve official-source evidence for the existing 24 services.
2. Add an approved, read-only API or document-provider integration in a sandbox or test account.
3. Add one narrowly scoped application or status integration after provider approval.
4. Expand only after the first integration demonstrates consent, failure recovery, and reconciliation.

The first real integration is a research dependency, not a reason to automate public portals without authorization. Until approval and credentials exist, the product uses a simulated adapter or official-portal handoff and labels that state in the UI and trace.

## Relevant Official Entry Points

- [API Setu](https://www.apisetu.gov.in/) and its [documentation](https://docs.apisetu.gov.in/) for API discovery, subscription, and access rules.
- [DigiLocker partner integration](https://www.digilocker.gov.in/web/partners/requesters) for requester registration, OAuth, and consented document access.
- The existing registry in [`data/sources/source_registry.json`](../data/sources/source_registry.json) for the initial public information sources.

## Privacy and Security Requirements

- Keep real Aadhaar, bank, identity, and document data out of development fixtures.
- Store only the minimum profile fields needed for a case.
- Separate case data, consent records, audit metadata, and secrets.
- Redact sensitive values from prompts, logs, traces, and evaluation exports.
- Give the citizen a purpose, scope, destination, and revocation path before data access.
- Make retention and deletion explicit before any real integration is enabled.

