# Active service coverage

Stage 5.4 adds supported journeys one service at a time. The enabled services are in [query_scope.json](../data/sources/query_scope.json). The full catalog and archived source collection cover additional services.

| Service | Jurisdiction and period | Case, rules and preparation | Handoff and open verification |
| --- | --- | --- | --- |
| Maharashtra Income Certificate | Maharashtra. Checklist examples cover Mumbai City and Satara. | Preparation sheet, scoped document alternatives, conditional checklist items and the published service standard. | Aaple Sarkar. The local office confirms applicable documents and individual requirements. |
| Government of India Post-Matric Scholarship for SC/Navbouddha students | Maharashtra. The 2026–27 notice supports the application route while fresh. | Four partial comparisons with the department summary, a preparation sheet and a linked income-certificate case based on the legacy checklist. | MahaDBT. The complete current-year checklist, deadline and individual eligibility require official verification. |
| PM-KISAN | India. The Cabinet release documents continuation from 2026–27 to 2030–31. | One reviewed cultivable-land condition based on a confirmed citizen statement. Three self-reported verification steps cover land records, bank linking and e-KYC. The preparation sheet saves a selected next step. | Official PM-KISAN portal or a Common Service Centre. Complete exclusions, local documents, live forms, individual eligibility, and payment status and dates require official verification. |
| Maharashtra Caste Certificate | Maharashtra. Public Aaple Sarkar service page reviewed on 2 December 2026 IST. | Self-reported identity, address and supporting-document alternatives, plus a saved next step. The Revenue Department determines individual eligibility. | The Aaple Sarkar caste certificate service. Confirm applicable proofs, signed-in form fields, fees and timing there. Caste validity has its own scrutiny process. |

## PM-KISAN source review

On 1 December 2026 IST, the Cabinet announcement and PIB's October 2026 update were checked for the scheme period, landholding, verification steps and registration channels. The primary portal timed out during the review. The product uses the official link as a handoff. LokSetu stores the reported condition and completion flags. The preparation sheet uses a fixed list of next steps so Aadhaar and bank identifiers belong in the official process. [Cabinet announcement](https://www.pib.gov.in/newsite/erelcontent.aspx?lang=2&reg=48&relid=292444) · [PIB verification and registration summary](https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2330414&lang=2&reg=48)

The [source registry](../data/sources/evidence_registry.json) records access permissions. The October status source uses manual review. The archived publication preserves other notes' existing verification dates. New or changed rules bind to exact reviewed passages in the [policy artifact](../data/sources/journey_policy.json).

## Maharashtra caste certificate source review

The statewide portal supplies the document categories and selected examples. The Mumbai City FAQ supports the distinction between the certificate and caste validity. The public sources give different fee figures, so the journey leaves fees and processing times for official confirmation. The preparation sheet records the next step and reported document availability. It does not collect document numbers or copies. Both publications use assisted manual review. [Aaple Sarkar service page](https://aaplesarkar.mahaonline.gov.in/en/Login/Certificate_Documents?ServiceId=1289) · [Mumbai City FAQ](https://mumbaicity.gov.in/en/faq-for-caste-certificate/) · [State fee and checklist PDF](https://aaplesarkar.mahaonline.gov.in/pdf/Fees%2C%20Procedure%2C%20Checklist_Caste%20Certificate.pdf#page=2)
