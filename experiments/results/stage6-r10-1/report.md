# Stage 6 R10 development results

## Matched text discovery

Eight objectives in each of four languages use the same service catalog and scoring rules. They cover the six services, an unsupported state, and code-switching. The comparison disables only the new phrase projection in the baseline. Both variants preserve the original citizen input. The measure is top-1 service or correct no-match. This evaluates discovery scope over a small development set. It does not measure dense evidence recall.

| Language | Existing phrases | Locale-aware phrase projection |
| --- | ---: | ---: |
| English | 8/8 | 8/8 |
| Hindi | 2/8 | 8/8 |
| Marathi | 1/8 | 8/8 |
| Kannada | 2/8 | 8/8 |
| Total | 13/32 | 32/32 |

The discovery parity gap was zero percentage points on these fixtures. In a separate check, all three hosted translations of one fixed public answer retained the source’s amount, named scheme, citation markers and verification qualification. The workflow retains the exact sourced answer as the fallback and as an inspectable original when a translation succeeds.

## Matched text and speech

Four short fictional recordings were generated from matched text and sent through the product’s `gpt-transcribe` adapter. The checks scored service, name, academic year and amount independently. Year and amount checks require numeric text usable by the current deterministic parsers. Spoken-number wording was inspected separately.

| Language | Typed criteria | Raw transcript criteria | Observation |
| --- | ---: | ---: | --- |
| English | 4/4 | 4/4 | Service, name, year and amount matched. |
| Hindi | 4/4 | 2/4 | The year and amount were rendered as semantically equivalent words. |
| Marathi | 4/4 | 2/4 | The year and amount were rendered as semantically equivalent words. |
| Kannada | 4/4 | 2/4 | The year became unclear and the amount did not match in the synthetic round-trip. |
| Total | 16/16 | 10/16 | Raw numeric parity missed the five-point gate. |

Service discovery and name preservation passed in all four raw transcripts. The synthetic Kannada result combines synthesis and transcription, so it cannot isolate which provider step introduced the error. The browser fixture verifies that an uncertain recording produces an editable transcript, correction preserves the values, and only an explicit send uses the text. Retain the review step and the typed fallback. Human-speaker accuracy, correction effort and accessibility testing with participants are future work.

## Cost and reproduction

Eleven paid requests used 432 text input tokens, 917 text output tokens and 54.25 seconds each for synthetic recording generation and transcription. The standard-rate estimate was **USD 0.01813**. Fixture synthesis used the Speech endpoint for this development run. Product read-aloud uses available on-device voices. [OpenAI pricing](https://developers.openai.com/api/docs/pricing) · [GPT-Transcribe pricing](https://developers.openai.com/api/docs/models/gpt-transcribe)

Use `python scripts/evaluate_stage6.py --output <new-path>` for the offline comparison. The optional `--paid` parameter repeats the hosted probes on the same fictional values within a new approved evaluation budget. The [results ledger](results.jsonl) contains the fixture text, returned transcripts, timings and scores.
