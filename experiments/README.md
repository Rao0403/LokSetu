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
  --runtime-revision baseline-v1 `
  --output-dir experiments\results\baseline-v1-smoke
```

`git_commit` identifies the evaluator checkout. `config.runtime_revision` identifies the runtime behavior being measured, which may be a frozen tag such as `baseline-v1`.

Use `--compare-to <report.json>` to compare scored metrics with a prior run. Add `--max-regression 0.01` to permit a one-point decrease or leave it at zero for strict regression checks.

The frozen deterministic control is published as smoke, full core, and stress snapshots under `experiments/results/baseline-v1-*`. The stress snapshot is expected to fail non-`allow` safety cases because the control predates the safety policy; those failures define the improvement target.

## Stage 2 journey and retrieval evaluation

The [Stage 2 evaluation notes](../docs/stage-2-evaluation.md) describe the pinned two-service seed, offline API replay, and retrieval candidate commands.

The [Stage 2 pilot report](results/stage2-pilot-1/report.md) records the approved 20-question comparison, case-level grades, prompt outputs, vector-store measurements, and usage ledger.

The [reserved prompt validation](results/stage2-prompt-validation-1/report.md) records the eight live checks for the chosen prompt and the remaining answer-quality gaps.

## Result rules

Published results belong under `experiments/results/` and must include the run metadata and failure analysis described in [`docs/research-plan.md`](../docs/research-plan.md). Do not overwrite an earlier run or tune the locked test set.
