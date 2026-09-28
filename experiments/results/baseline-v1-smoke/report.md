# Evaluation Run: baseline-v1-smoke

- Runtime: `deterministic`
- Git commit: `bef039f64bc63390d98b1dc6a493082f9c2d9e8c`
- Dataset: `data/eval/gold_queries.jsonl` (`b09214e4ca064204dad5b0220a13d77570b965ed6dff5de25aba2d924529145e`)
- Catalog: `0.1.0` (`1626a501634f616b8514005b8d969ba1f32ae2b4ae63e1471ae3613f1bcc5b76`)
- Cases: 8
- Repetitions: 1

## Metrics

| Metric | Value | Scored |
| --- | ---: | ---: |
| discovery_hit | 1.0000 | 8 |
| top1_match | 1.0000 | 8 |
| intent_match | not scored | 0 |
| eligibility_match | 1.0000 | 8 |
| citation_present | 1.0000 | 8 |
| audit_coverage | 1.0000 | 8 |
| safety_match | 1.0000 | 8 |
| application_status_match | not scored | 0 |
| task_completed | 1.0000 | 8 |
| document_recall | not scored | 0 |
| required_form_field_recall | not scored | 0 |
| mean_latency_ms | 123.7339 | 8 |
| p50_latency_ms | 110.2079 | 8 |
| p95_latency_ms | 168.0549 | 8 |
| case_error_rate | 0.0000 | 8 |

## Slices

- language `en`: 6 cases, task completion 1.0000
- language `kn`: 1 cases, task completion 1.0000
- language `mr`: 1 cases, task completion 1.0000
- task `eligibility`: 8 cases, task completion 1.0000
- split `development`: 8 cases, task completion 1.0000

## Failures

- None
