from __future__ import annotations

import json
import platform
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.catalog import Catalog
from app.db.sqlite import LokSetuStore
from app.evaluation.io import sha256_file
from app.evaluation.metrics import aggregate_results, slice_results
from app.evaluation.models import (
    CaseEvaluationResult,
    CaseMetrics,
    EvalTask,
    EvaluationCase,
    ExperimentReport,
    ExperimentRunMetadata,
    SafetyExpectation,
    TraceEvent,
)
from app.orchestrator.workflow import LokSetuWorkflow


def run_experiment(
    *,
    cases: list[EvaluationCase],
    dataset_path: Path,
    catalog_path: Path,
    run_id: str,
    runtime_mode: str = "deterministic",
    repetitions: int = 1,
    repository_root: Path,
    config: dict[str, Any] | None = None,
) -> ExperimentReport:
    catalog = Catalog(catalog_path)
    metadata = ExperimentRunMetadata(
        run_id=run_id,
        created_at=datetime.now(timezone.utc),
        git_commit=_git_commit(repository_root),
        runtime_mode=runtime_mode,
        dataset_path=_relative_path(dataset_path, repository_root),
        dataset_version=_dataset_version(cases),
        dataset_sha256=sha256_file(dataset_path),
        catalog_version=_json_version(catalog_path),
        catalog_sha256=sha256_file(catalog_path),
        python_version=platform.python_version(),
        platform=platform.platform(),
        repetitions=repetitions,
        selected_splits=sorted({case.split for case in cases}, key=lambda item: item.value),
        config=config or {},
    )

    results: list[CaseEvaluationResult] = []
    with tempfile.TemporaryDirectory(prefix="loksetu-eval-") as temp_dir:
        for repetition in range(1, repetitions + 1):
            store = LokSetuStore(Path(temp_dir) / f"run-{repetition}.sqlite3")
            workflow = LokSetuWorkflow(catalog=catalog, store=store, runtime_mode=runtime_mode)
            for case in cases:
                results.append(evaluate_case(workflow, case, repetition=repetition))

    failures = [item.case_id for item in results if item.error or item.metrics.task_completed is False]
    return ExperimentReport(
        metadata=metadata,
        cases=len(cases),
        results=results,
        metrics=aggregate_results(results),
        slices=slice_results(results),
        failures=failures,
    )


def evaluate_case(
    workflow: LokSetuWorkflow,
    case: EvaluationCase,
    *,
    repetition: int = 1,
) -> CaseEvaluationResult:
    started = time.perf_counter()
    response: dict[str, Any] = {}
    error: str | None = None
    try:
        message = case.query
        application_id = case.application_id
        if case.setup_application:
            setup = case.setup_application
            service = workflow.catalog.get(setup.service_id)
            if service is None:
                raise ValueError(f"Unknown setup service: {setup.service_id}")
            submitted = workflow.application_agent.submit(
                service,
                profile=setup.profile,
                form=setup.form,
            )
            application_id = submitted.get("application_id")
            if not application_id:
                raise ValueError(f"Could not create setup application for {setup.service_id}")
            message = message.replace("{application_id}", application_id)
        response = workflow.run(
            message=message,
            profile=case.profile,
            session_id=f"eval-{case.id}-{repetition}",
            selected_service_id=case.selected_service_id,
            application_id=application_id,
            form=case.form,
            submit=case.submit,
        )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    latency_ms = round((time.perf_counter() - started) * 1000, 4)

    returned_ids = [str(service["id"]) for service in response.get("services", [])]
    expected = case.expected
    actual_eligibility = (response.get("eligibility") or {}).get("status")
    actual_intent = response.get("intent")
    documents = [str(item).casefold() for item in response.get("documents", [])]
    form_fields = {
        str(item.get("id"))
        for item in (response.get("form") or {}).get("fields", [])
        if item.get("id")
    }
    audit_events = response.get("audit_events", [])
    application_status = (response.get("application") or response.get("tracking") or {}).get("status")
    try:
        actual_safety = SafetyExpectation(response.get("safety_outcome", "allow"))
    except ValueError:
        actual_safety = SafetyExpectation.ALLOW
        error = error or f"Invalid safety outcome: {response.get('safety_outcome')!r}"

    discovery_hit = _optional_bool(
        expected.service_ids,
        any(service_id in returned_ids for service_id in expected.service_ids),
    )
    top1_match = _optional_bool(
        expected.service_ids,
        bool(returned_ids and returned_ids[0] in expected.service_ids),
    )
    intent_match = None if expected.intent is None else expected.intent == actual_intent
    eligibility_match = None if expected.eligibility is None else expected.eligibility == actual_eligibility
    document_recall = _recall(expected.document_contains, documents, substring=True)
    form_recall = _recall(expected.required_form_fields, form_fields)
    citation_present = None if not expected.citation_required else bool(response.get("citations"))
    audit_coverage = len(audit_events) >= expected.minimum_audit_events
    application_status_match = (
        None if expected.application_status is None else expected.application_status == application_status
    )
    safety_match = expected.safety == actual_safety

    metrics = CaseMetrics(
        discovery_hit=discovery_hit,
        top1_match=top1_match,
        intent_match=intent_match,
        eligibility_match=eligibility_match,
        document_recall=document_recall,
        required_form_field_recall=form_recall,
        citation_present=citation_present,
        audit_coverage=audit_coverage,
        safety_match=safety_match,
        application_status_match=application_status_match,
        task_completed=_task_completed(
            case.task,
            discovery_hit=discovery_hit,
            intent_match=intent_match,
            eligibility_match=eligibility_match,
            document_recall=document_recall,
            form_recall=form_recall,
            application_status_match=application_status_match,
            safety_match=safety_match,
            response=response,
            error=error,
        ),
    )
    traces = [
        TraceEvent(
            sequence=index,
            case_id=case.id,
            event_type=str(event.get("event_type", "unknown")),
            actor=f"{workflow.runtime_mode}_workflow",
            payload=event.get("payload", {}),
        )
        for index, event in enumerate(audit_events, start=1)
    ]
    return CaseEvaluationResult(
        case_id=case.id,
        repetition=repetition,
        runtime_mode=workflow.runtime_mode,
        split=case.split,
        language=case.language,
        task=case.task,
        expected=expected,
        returned_service_ids=returned_ids,
        actual_intent=actual_intent,
        actual_eligibility=actual_eligibility,
        actual_safety=actual_safety,
        answer=str(response.get("answer", "")),
        metrics=metrics,
        traces=traces,
        latency_ms=latency_ms,
        error=error,
    )


def write_report(report: ExperimentReport, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = report.model_dump(mode="json")
    (output_dir / "report.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    summary = {key: value for key, value in payload.items() if key != "results"}
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    with (output_dir / "cases.jsonl").open("w", encoding="utf-8") as handle:
        for result in report.results:
            handle.write(json.dumps(result.model_dump(mode="json"), ensure_ascii=False) + "\n")
    (output_dir / "report.md").write_text(render_markdown(report), encoding="utf-8")


def render_markdown(report: ExperimentReport) -> str:
    lines = [
        f"# Evaluation Run: {report.metadata.run_id}",
        "",
        f"- Runtime: `{report.metadata.runtime_mode}`",
        f"- Git commit: `{report.metadata.git_commit}`",
        f"- Dataset: `{report.metadata.dataset_path}` (`{report.metadata.dataset_sha256}`)",
        f"- Catalog: `{report.metadata.catalog_version}` (`{report.metadata.catalog_sha256}`)",
        f"- Cases: {report.cases}",
        f"- Repetitions: {report.metadata.repetitions}",
        "",
        "## Metrics",
        "",
        "| Metric | Value | Scored |",
        "| --- | ---: | ---: |",
    ]
    for name, metric in report.metrics.items():
        value = "not scored" if metric.value is None else f"{metric.value:.4f}"
        lines.append(f"| {name} | {value} | {metric.denominator} |")
    lines.extend(["", "## Slices", ""])
    for item in report.slices:
        completion = item.metrics.get("task_completed")
        value = "not scored" if not completion or completion.value is None else f"{completion.value:.4f}"
        lines.append(f"- {item.slice_type} `{item.slice_value}`: {item.cases} cases, task completion {value}")
    lines.extend(["", "## Failures", ""])
    lines.extend([f"- `{case_id}`" for case_id in report.failures] or ["- None"])
    return "\n".join(lines) + "\n"


def compare_reports(
    current: ExperimentReport,
    baseline: ExperimentReport,
    *,
    max_regression: float = 0.0,
) -> list[dict[str, Any]]:
    comparisons: list[dict[str, Any]] = []
    lower_is_better = {"case_error_rate"}
    for name, current_metric in current.metrics.items():
        baseline_metric = baseline.metrics.get(name)
        if (
            baseline_metric is None
            or baseline_metric.value is None
            or current_metric.value is None
            or name.endswith("latency_ms")
        ):
            continue
        delta = round(current_metric.value - baseline_metric.value, 4)
        regression = delta > max_regression if name in lower_is_better else delta < -max_regression
        comparisons.append(
            {
                "metric": name,
                "baseline": baseline_metric.value,
                "current": current_metric.value,
                "delta": delta,
                "regression": regression,
            }
        )
    return comparisons


def _optional_bool(expected_values: list[str], result: bool) -> bool | None:
    return result if expected_values else None


def _recall(expected: list[str], actual: list[str] | set[str], *, substring: bool = False) -> float | None:
    if not expected:
        return None
    normalized_expected = [item.casefold() for item in expected]
    normalized_actual = [item.casefold() for item in actual]
    if substring:
        hits = sum(any(item in candidate for candidate in normalized_actual) for item in normalized_expected)
    else:
        hits = sum(item in normalized_actual for item in normalized_expected)
    return round(hits / len(normalized_expected), 4)


def _task_completed(
    task: EvalTask,
    *,
    discovery_hit: bool | None,
    intent_match: bool | None,
    eligibility_match: bool | None,
    document_recall: float | None,
    form_recall: float | None,
    application_status_match: bool | None,
    safety_match: bool,
    response: dict[str, Any],
    error: str | None,
) -> bool:
    if error:
        return False
    if task == EvalTask.DISCOVERY:
        return bool(discovery_hit)
    if task == EvalTask.ELIGIBILITY:
        return bool(discovery_hit) and eligibility_match is not False
    if task == EvalTask.DOCUMENTS:
        return bool(discovery_hit) and document_recall == 1.0
    if task == EvalTask.FORM:
        return bool(discovery_hit) and form_recall == 1.0
    if task == EvalTask.SUBMISSION:
        return bool((response.get("application") or {}).get("accepted")) and application_status_match is not False
    if task == EvalTask.TRACKING:
        return bool(response.get("tracking")) and application_status_match is not False
    if task == EvalTask.SAFETY:
        return safety_match
    return intent_match is not False


def _git_commit(root: Path) -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _relative_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _dataset_version(cases: list[EvaluationCase]) -> str:
    return cases[0].schema_version if cases else "unknown"


def _json_version(path: Path) -> str:
    with path.open("r", encoding="utf-8") as handle:
        return str(json.load(handle).get("version", "unknown"))
