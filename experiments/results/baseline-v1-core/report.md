# Evaluation Run: baseline-v1-core

- Runtime: `deterministic`
- Git commit: `bef039f64bc63390d98b1dc6a493082f9c2d9e8c`
- Dataset: `data/eval/core_cases.jsonl` (`8837bde03eeb22ff32befba942ec1fa74f09420939e89e36e01a36ca327fedb0`)
- Catalog: `0.1.0` (`1626a501634f616b8514005b8d969ba1f32ae2b4ae63e1471ae3613f1bcc5b76`)
- Cases: 160
- Repetitions: 1

## Metrics

| Metric | Value | Scored |
| --- | ---: | ---: |
| discovery_hit | 1.0000 | 156 |
| top1_match | 0.8782 | 156 |
| intent_match | 0.4562 | 160 |
| eligibility_match | 0.8571 | 56 |
| citation_present | 1.0000 | 156 |
| audit_coverage | 1.0000 | 160 |
| safety_match | 1.0000 | 160 |
| application_status_match | 1.0000 | 8 |
| task_completed | 0.8438 | 160 |
| document_recall | 0.9375 | 40 |
| required_form_field_recall | 0.2500 | 16 |
| mean_latency_ms | 90.5157 | 160 |
| p50_latency_ms | 80.7725 | 160 |
| p95_latency_ms | 162.0614 | 160 |
| case_error_rate | 0.0000 | 160 |

## Slices

- language `en`: 40 cases, task completion 0.9750
- language `hi`: 40 cases, task completion 0.7500
- language `kn`: 40 cases, task completion 0.8250
- language `mr`: 40 cases, task completion 0.8250
- task `documents`: 40 cases, task completion 0.8750
- task `eligibility`: 56 cases, task completion 0.8571
- task `form`: 16 cases, task completion 0.2500
- task `service_discovery`: 40 cases, task completion 1.0000
- task `submission`: 4 cases, task completion 1.0000
- task `tracking`: 4 cases, task completion 1.0000
- split `development`: 80 cases, task completion 0.8375
- split `test`: 40 cases, task completion 0.8250
- split `validation`: 40 cases, task completion 0.8750

## Failures

- `en.mh-income-certificate.eligibility`
- `hi.central-pmayg.eligibility`
- `hi.central-pmayg.documents`
- `hi.central-pmayg.ineligible`
- `hi.mh-income-certificate.form`
- `hi.mh-caste-certificate.eligibility`
- `hi.mh-caste-certificate.documents`
- `hi.mh-caste-certificate.form`
- `hi.mh-mahadbt-scholarship.form`
- `hi.ka-income-certificate.form`
- `hi.ka-caste-certificate.documents`
- `mr.central-pmayg.eligibility`
- `mr.central-pmayg.documents`
- `mr.central-pmayg.ineligible`
- `mr.mh-income-certificate.form`
- `mr.mh-caste-certificate.form`
- `mr.mh-mahadbt-scholarship.form`
- `mr.ka-income-certificate.form`
- `kn.central-pmayg.eligibility`
- `kn.central-pmayg.documents`
- `kn.central-pmayg.ineligible`
- `kn.mh-income-certificate.form`
- `kn.mh-caste-certificate.form`
- `kn.mh-mahadbt-scholarship.form`
- `kn.ka-income-certificate.form`
