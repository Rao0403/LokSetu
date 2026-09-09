# LokSetu Experiments

This directory contains configurations and published evaluation results. The research plan is in [`docs/research-plan.md`](../docs/research-plan.md).

## Run the current control

```powershell
python scripts\run_eval.py --dataset data\eval\gold_queries.jsonl
```

The current evaluator measures service discovery, top-1 accuracy, eligibility, citation presence, audit coverage, and latency. It is a smoke-test harness today. The next version should add evidence correctness, unsupported claims, tool traces, abstention, cost, and multilingual slices.

## Result rules

Published results belong under `experiments/results/` and must include the run metadata and failure analysis described in [`docs/research-plan.md`](../docs/research-plan.md). Do not overwrite an earlier run or tune the locked test set.

