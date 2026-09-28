# LokSetu Experiments

This directory contains configurations and published evaluation results. The research plan is in [`docs/research-plan.md`](../docs/research-plan.md).

## Run the current control

```powershell
python scripts\run_eval.py --dataset data\eval\gold_queries.jsonl
```

The evaluator validates versioned JSONL cases, captures dataset/catalog hashes and runtime metadata, normalizes audit traces, and reports aggregate plus language/task/split metrics. It can write reproducible JSON, JSONL, and Markdown artifacts:

```powershell
python scripts\run_eval.py `
  --dataset data\eval\gold_queries.jsonl `
  --run-id baseline-v1-smoke `
  --output-dir experiments\results\baseline-v1-smoke
```

Use `--compare-to <report.json>` to compare scored metrics with a prior run. Add `--max-regression 0.01` to permit a one-point decrease or leave it at zero for strict regression checks.

## Result rules

Published results belong under `experiments/results/` and must include the run metadata and failure analysis described in [`docs/research-plan.md`](../docs/research-plan.md). Do not overwrite an earlier run or tune the locked test set.
