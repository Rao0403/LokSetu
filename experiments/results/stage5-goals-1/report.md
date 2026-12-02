# Stage 5.6 matched goal workflow check

The offline comparison uses the case-led product path and the new goal-led path. Each pair uses the same public objective, bundled service catalog, policy and evidence publication. The test database treats the bundled sources as freshly checked. The official-search replies are fixtures. Model calls and paid API spend were both zero.

| Matched objective | Case-led result | Goal-led result |
| --- | --- | --- |
| Maharashtra income certificate | Found the service, opened a case and reviewed the preparation sheet. | Reached the same case and review state, then made the official handoff task ready. Rejected an attempt to confirm review before the linked case was ready. |
| Fishing licence renewal without a verified route | Catalog produced no match and official search abstained. | Saved the objective with a blocked verification task and created no case. |
| Maharashtra income certificate and fishing licence renewal | Opened and reviewed the income case. A separate search returned a cited official route from the fixture. | Kept the guided and handoff-only branches in one saved goal. The new route needed no case or preparation review. |

All three matched comparisons passed. Separate checks exercised session resumption, account isolation, stale confirmations, case deletion, evidence withdrawal, independent branch progress, adding options, pause and cancellation, and invalid model graph rejection. The browser smoke test covered goal creation and navigation on the existing connected journey.

Both paths achieved the expected outcome on these fixtures. The goal layer added persistent coordination across branches and explicit dependency checks, while the case-led path reached the same preparation state directly. This development check leaves citizen effort, live goal interpretation, and external correction recovery for their scheduled evaluation. The fixture URL is synthetic.

Reproduce using `python -m pytest -q backend/tests/test_goals.py`. To run just the paired comparison, add `-k compare_case_and_goal_paths`.
