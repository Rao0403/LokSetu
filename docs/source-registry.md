# Official Source Registry

The table below is the original v1 reference list, not an ingestion allow-list or proof of permissions. The Section 2 connector registry is `data/sources/evidence_registry.json`; see [the evidence pipeline](evidence-pipeline.md). myScheme automated access requires written authorization. Prior-permission department/district sources remain manual-only. No provider authorization has been obtained.

LokSetu v1 uses public official sources for service and scheme knowledge. Protected transactional flows are represented through simulated adapters.

| Source | URL | V1 Use |
| --- | --- | --- |
| myScheme | https://www.myscheme.gov.in/ | Scheme discovery, eligibility summaries, documents, apply links |
| National Government Services Portal | https://services.india.gov.in/ | Searchable service listings across jurisdictions |
| API Setu | https://apisetu.gov.in/ | API marketplace and integration reference |
| API Setu Docs | https://docs.apisetu.gov.in/ | API categories, subscription flow, and constraints |
| DigiLocker | https://www.digilocker.gov.in/ | Digital document and consent-pattern reference |
| UMANG | https://www.umang.gov.in/ | Unified service access and multilingual delivery reference |
| ServicePlus | https://serviceonline.gov.in/ | Application/status workflow reference |
| Aaple Sarkar | https://aaplesarkar.mahaonline.gov.in/ | Maharashtra certificate services and tracking |
| MahaDBT | https://mahadbt.maharashtra.gov.in/ | Maharashtra DBT and scholarship workflows |
| Seva Sindhu | https://sevasindhu.karnataka.gov.in/ | Karnataka certificates, schemes, and tracking |
| data.gov.in | https://data.gov.in/ | Open datasets and API catalog for evaluation support |

## Inclusion Rules

- Prefer official `.gov.in`, state government, NIC, NeGD, or ministry-owned domains.
- Store every service record with at least one official source URL.
- Do not treat third-party summaries as authoritative service rules.
- Mark demo eligibility rules as curated approximations unless copied from an official source refresh.
- Use simulated adapters for protected flows involving login, OTP, captcha, payment, or private citizen data.
