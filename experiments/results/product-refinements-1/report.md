# Product refinement development checks

Run locally with Python 3.11, ONNX Runtime 1.22.1, Microsoft Edge and disposable application databases. These development checks use fictional inputs. Hosted planner, live search and microphone API responses use captured or mocked fixtures. Paid calls totaled zero.

| Check | Result |
| --- | --- |
| Document extraction | 14/14 exact fields across an enrolment text PDF, an income-statement PNG and an issued-certificate scanned PDF. These layouts were generated independently of the vault fixtures. Tests also cover corrupt or blank files, conflicting amounts and an invalid issue date. |
| Document reuse | A ₹180,000 income proof disagreed with a ₹240,000 confirmed scholarship fact. LokSetu flagged the difference and refused consent for the conflicting amount. A separately approved name could prefill an empty draft field. Revocation removed the suggestion. |
| Goal adaptation | A submitted Revenue application received a correction. LokSetu identified a saved replacement, prepared the revised packet after consent, and waited for renewed authorization. The issued certificate let a later goal use the completed Revenue case and open only an Education case. After separate sharing, LokSetu prepared the Education packet without dispatching it. |
| Planning validation | A validated model-proposed task survived conversational approval. An unconfigured cross-service edge was rejected. Confirming the application district changed the next required case work. |
| Broad discovery | Named results remained distinct when one source covered two services. Multiple sources for one service combined into one option. Uncited options were excluded. An official clarification retained its context and the unsupported branch stayed a handoff. |
| Multilingual values | Matched English, Hindi, Marathi, Kannada and mixed-script examples resolved to the same amount, academic year and date. The recorded Stage 6 transcript replay resolved 6/8 exact years and amounts, up from 2/8. With the original unchanged service and name scores, this works out to 14/16 criteria, up from 10/16. The original Kannada year and amount errors remained unresolved and required review. |
| Download | The case route generated a private working-draft PDF with a citizen objective, outstanding items and clickable official handoff links. Cross-owner access was refused. The browser downloaded a citizen-reviewed PDF. |

## Extraction decision

The original hosted probe returned unavailable or indeterminate values for all six title and reference fields. The same sample PDFs had locally readable text layers. The run did not isolate provider rendering, file access or model interpretation. This implementation reads the PDF text layer first and rasterizes scanned pages for local OCR. Keeping files local also means extraction works without hosted configuration. The tested layouts contained legible Latin-script labels. Handwriting, regional-script scan recognition, more varied real-world layouts and new speech recordings remain outside this run. Document extraction and citizen confirmation do not establish official authenticity or acceptance. [Original hosted probe](../stage5-model-validation-1/report.md) · [Original speech ledger](../stage6-r10-1/results.jsonl) · [RapidOCR](https://github.com/RapidAI/RapidOCR) · [PDFium Python API](https://pypdfium2-team.github.io/pypdfium2/python_api.html)

Reproduce with `python -m pytest -q backend/tests/test_product_refinements.py backend/tests/test_stage6_language_voice.py`, `python scripts/smoke_connected_journey.py`, and `python scripts/check_demo_recovery.py`.
