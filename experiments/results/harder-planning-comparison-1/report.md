# Harder interpretation and planning comparison

On 1 December 2026 (IST), AI interpretation with deterministic planning scored best on this set. It recovered more of the expected next steps on requests spanning two services and on the mixed-language subset. The broader model planner lost correct decisions even with the identical interpretation. The [frozen protocol](../../configs/harder-planning-comparison.md) and fixtures were committed at `e5e53b7`.

| Variant | All turns | Harder turns | Both turns correct |
|---|---:|---:|---:|
| Local interpretation + local planner | 50/64 | 38/48 | 22/32 |
| AI interpretation + local planner | 58/64 | 44/48 | 26/32 |
| Same AI interpretation + AI planner | 44/64 | 32/48 | 16/32 |

The dataset contains 16 fictional two-turn cases with two repeats. The harder subset contains 12 cases and 48 scored turns across repeats. Both AI arms share exactly one interpretation per turn. The common guard applies to all three arms. Case state, evidence boundaries, expected actions and scores are specified before inspecting live outputs. This is an isolated comparison of next-step policies.

| Case type | Local / local | AI / local | AI / AI |
|---|---:|---:|---:|
| Routine | 12/16 | 14/16 | 12/16 |
| Coupled services or decisions | 8/16 | 14/16 | 8/16 |
| Corrections, revisions and conflicting status | 16/16 | 14/16 | 14/16 |
| Mixed English, Hindi or Marathi | 14/16 | 16/16 | 10/16 |

## Paired findings

- Changing interpretation alone fixed **14** turns and lost **6** against local interpretation. On harder cases it fixed **10** and lost **4**. It recognized that a citizen who had moved could no longer rely on Satara’s checklist and distinguished Mumbai Suburban from Mumbai City. It also routed an explicit scholarship portal follow-up after the citizen set aside the checklist question. Regressions included confusing a simulated delivery badge with a status that required an official check and carrying forward an older academic year in a renewal request.
- Changing the planner on the same AI interpretation fixed **0** turns and lost **14**. On harder cases it lost **12**. The broader planner asked for an income-certificate district on scholarship checklist or portal turns and offered the linked case before clarifying the academic year. Three guard interventions blocked a model proposal. The scored response includes the visible fallback where the guard intervened.
- Deterministic priorities kept the scholarship year, document scope, and correction paths consistent when given suitable interpretation. The AI interpretation gain came with regressions. This round supports evaluating AI understanding with structured confirmation and deterministic planning. A further test of AI planning would need genuinely competing actions and an independently reviewed set of cases.

## Usage and limitations

One interpretation request failed at the provider boundary and used the local fallback. The planner received that same fallback interpretation. All 128 attempts are recorded. The other 127 reported usage and cost an estimated **USD 0.0101931** at standard GPT-6 Luna prices. Reserving the full unknown attempt gives a known-price-plus-reservation estimate of **USD 0.0109531**. The conservative ledger total was **USD 0.017149** against the approved **USD 0.10** cap. No retries or embedding calls were made. [OpenAI pricing](https://developers.openai.com/api/docs/pricing)

These are authored fictional interactions in two services, with repeated rather than independent samples. The local comparison is a regex-based interpreter and explicit policy written for this evaluation. The broad model planner differs from LokSetu’s production feature, which ranks a narrower set of already applicable actions. This study measures the chosen action and has no user completion, comprehension, independent bilingual review, or evidence about other planner designs. No production behavior changed.

See the [run manifest](run.json), [per-turn outputs](turns.json), [summary](summary.json), and [ledger](paid-ledger.jsonl).
