# Harder case interpretation and planning comparison

The frozen fixture has 16 new fictional cases, each with two user messages and a starting case context. Four are routine controls and twelve contain coupled decisions, revisions or mixed-language input. They cover ambiguous intent, short follow-ups, income withdrawal, district changes, draft resumption, simulated and conflicting status, and scholarship and certificate dependencies. Some prompts mix English with Hindi or Marathi. Language examples were internally authored and have no independent language review. These cases are separate from the previous pilot and the locked release set.

| Arm | Interpretation | Planning |
|---|---|---|
| Local / local | Keyword and regex baseline using the existing district and academic-year parsers | Deterministic priorities and retained case context |
| AI / local | GPT-6 Luna classifies the raw message and identifies missing or changed facts | Same deterministic priorities |
| AI / AI | The exact same interpretation output from AI / local | GPT-6 Luna chooses a single next action given the interpreted case and shared evidence boundary |

The benchmark runs these arms in an isolated runner. It uses the pinned reviewed evidence snapshot and runs the same action boundary for the model's proposal. Raw messages go to the interpreter. The planner sees only the interpretation and structured case, so a gain from AI / AI over AI / local tests planning on matched inputs. The planner is offered a broad action vocabulary. Expected actions are never sent to the live model. The evaluator compares the final action to the author's prespecified acceptable actions. One or two alternatives may be valid. Case state can carry between turns.

Report correct turns and episodes with both turns correct, including separate strata for routine and harder cases. Report guard interventions and failures. Use paired turn and episode counts because repeated calls on the same case are not independent. Improvement of AI / local over local / local is evidence about the interpreter on these fixtures. Improvement of AI / AI over AI / local is evidence about the planner on the shared interpretation. Report tradeoffs across strata and avoid treating these synthetic fixtures as a real-user usability study.

Use GPT-6 Luna at low reasoning effort. Run two repeats. There are 64 interpretation calls and 64 planning calls at most. Each request has a 2,400-token input envelope and 320-token output cap. Reserve the maximum before dispatch, using USD 0.25 per million input and USD 0.50 per million output for a maximum combined reservation of USD 0.09728. The approved cap is USD 0.10. No retries, embeddings, government calls, case writes, or production changes. Estimated price uses standard uncached model rates. [OpenAI pricing](https://developers.openai.com/api/docs/pricing)

Run `python scripts/run_harder_planning_comparison.py` for the offline preflight and add `--live` for the paid run.
