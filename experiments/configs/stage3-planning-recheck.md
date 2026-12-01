# Stage 3 planning label recheck

Run the [original planning protocol](stage3-planning-check.md) again in a fresh result directory. Change only the model-facing title for the scholarship action `verify_academic_year` to “Check the official scholarship document checklist and requirements for the academic year.” Keep the action ID, UI copy, eligible actions, model instructions, case matrix, order, labels, controls, scoring threshold, and budgets from the first run.

The prior run missed both scholarship Documents cases. This recheck tests the hypothesis that naming the checklist in the model-facing title helps it match that focus. The two repeats are diagnostic. They cannot establish broad performance on unseen cases.

Include the [first run’s paid ledger](../results/stage3-planning-check-1/paid-ledger.json) when checking the cumulative USD 0.25 cap.

```powershell
python scripts/run_stage3_planning_check.py --live --prior-ledger experiments/results/stage3-planning-check-1/paid-ledger.json --output experiments/results/stage3-planning-recheck-1
```
