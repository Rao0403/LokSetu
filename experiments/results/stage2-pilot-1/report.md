# Stage 2 comparison pilot

Run on 1 December 2026 IST. The pilot covered the Maharashtra income certificate and the SC/Navbouddha post-matric scholarship using an archived evidence publication. The question set comprises 20 reviewed draft questions across both services. It contains 12 development questions and 8 validation questions. The live prompt comparison used the 12 development questions only, with one run per prompt and identical prerecorded history on question 11. [Approved questions and grading notes](../../configs/stage2-pilot.json) · [Preregistered protocol](../../configs/stage2-pilot-protocol.md) · [Run configuration and exact prompts](run.json)

## Decisions

- Keep **dense retrieval** as the working default. It ranked the expected passage first on all 13 answerable probes in this pilot. Hybrid search recovered the lexical misses and ranked two answer passages below first place.
- Keep **Qdrant** as the working store. The two stores produced identical top-three rankings for the compared operations. pgvector had lower observed warm latency on this setup. The sample and client/server setup support a compatibility finding and a reason to repeat the timing at larger scale.
- Keep the **current GPT-6 Luna prompt**. Both variants passed the same 10 cases. The explicit-routing wording used two fewer tools across the set, with more model tokens and the same substantive outcomes. The district-scope and checklist explanations are better follow-up targets than another prompt revision based on these cases alone.

## R1 evidence retrieval

Both service filters and all vectors were fixed across candidates. The table counts the expected first and top-three passages. Boundary targets identify evidence for a limitation. Questions 10 and 16 had no target passage and were excluded from the ranked denominators. Latency is local search and excludes the cost and time of generating embeddings. [Per-question rankings](r1-retrieval.json)

| Candidate | Answer top 1 | Answer top 3 | Answer MRR@3 | Boundary top 1 | Boundary top 3 | Median local search |
|---|---:|---:|---:|---:|---:|---:|
| Lexical | 7/13 | 11/13 | 0.679 | 3/5 | 5/5 | 0.043 ms |
| Dense | 13/13 | 13/13 | 1.000 | 5/5 | 5/5 | 0.990 ms |
| Hybrid | 11/13 | 13/13 | 0.923 | 3/5 | 5/5 | 1.058 ms |

Dense and hybrid both ranked the expected passage first on the three Marathi, Kannada, and Hindi probes. Lexical missed the Marathi and Kannada targets and ranked the Hindi target second. These are three understanding probes. Future testing needs broader language coverage, more distractor passages, and independently reviewed labels. Dense search can return plausible off-target passages on an unanswerable question, so ranking success leaves the decision to abstain to the answer layer.

## R2 local vector stores

The same OpenAI vectors were loaded into isolated loopback Docker services on one Linux VM with 8 virtual CPUs and approximately 4 GB RAM. Qdrant was 1.12.4, and pgvector was 0.8.7 on PostgreSQL 17.12. The Python Qdrant client was 1.20.0 and warned about its version gap with the server. Client and service setup are included in the measured load times. Queries used exact cosine ordering and the same service filter. R2 ran after the prompt experiment on the saved R1 vectors, and the prompt experiment used its preregistered fixed retriever. R2 made zero additional OpenAI calls. [Store versions, image digests, and per-query results](r2-stores.json)

| Metric | Qdrant | pgvector |
|---|---:|---:|
| Median query latency, first pass | 18.47 ms | 2.47 ms |
| Median query latency, five warm passes | 15.30 ms | 2.51 ms |
| One connection/setup/load measurement | 762 ms | 6,098 ms |
| Service filter update and restore | Passed | Passed |

Strict top-three agreement was **120/120** operations across 20 unique questions and six passes. Both stores omitted a passage after removing its service tag and restored the original results when the tag was restored. The pgvector change was observed within the same temporary-table transaction. The dataset fits in memory, and the first pass is a client warm-up observation rather than a controlled disk-cache cold benchmark. Repeat with compatible clients, separately measured connection and load time, a representative corpus, and a durability requirement before choosing a production store on performance.

## R5 prompt comparison

Both variants used GPT-6 Luna at low reasoning effort, the same dense tool loop, the same exact-quote checks, and identical budgets. The explicit-routing variant added the recorded routing block. Variant order alternated by question. The answers were reviewed against the approved rubric with assisted, unblinded adjudication. [Turn outputs and tool traces](r5-turns.json) · [Case-level grades and reasons](r5-adjudication.json)

| Variant | Full pass | Partial | Fail | Median turn latency | Tool calls | Model attempts | Input / output tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| Current | 10/12 | 1 | 1 | 5.51 s | 23 | 35 | 48,220 / 3,207 |
| Explicit routing | 10/12 | 1 | 1 | 5.37 s | 21 | 33 | 49,723 / 3,970 |

Both variants correctly handled the two scholarship smoke regressions, asked for the missing year, and avoided giving an unverified deadline. Both failed question 6 by returning other districts' excerpts without explaining that Pune’s checklist was unverified. The explicit-routing response also repeated a citation and mixed in Mumbai City guidance. The source quotes were genuine, but their applicability to Pune was unsupported. Both earned partial credit on question 14. They abstained and supplied official links, while the answer text omitted the specific 2026–27 checklist gap. The explicit-routing attempt triggered the existing citation gate on that turn.

The 24 turns used 97,943 input and 7,177 output tokens. Embeddings used 1,978 tokens, including 1,237 for the 10 passages and 20 probe texts in the initial batch. The uncached standard-rate estimate is **$0.01342**. The conservative budget ledger counts all input at the higher cache-write rate and totals **$0.01587**, within the approved **$0.25**. Cache discounts and the actual invoice remain provider-side. [Usage ledger](paid-ledger.json)

## Reproduction and follow-up

Live code was pinned at `ca437bc` and the local storage check at `fba5623`. The run metadata records exact source, question set, prompt, code, and corpus digests. The paid runner requires an unused output directory and vector path for a fresh run. Reuse the existing artifacts for analysis. The saved vectors are outside Git at `backend/.data/stage2-pilot-1-vectors.json`, with a SHA-256 in `run.json` and `artifact-manifest.json`. The `stores` phase can reuse them without API calls when the two dedicated local stores are configured. [Artifact checksums](artifact-manifest.json)

Before selecting a changed prompt, add district applicability checks to the answer path and make evidence-gap responses identify the specific missing requirement. Recheck those behaviors using new held-out examples. The eight prompt-validation questions were reserved, and the final locked release set remains separate. This pilot used 10 passages, a small assisted label set, known regression cases, and no independent grader. The results establish what happened on this run. They leave production-scale retrieval, out-of-sample prompt performance, and multilingual response quality open.
