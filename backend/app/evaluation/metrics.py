from __future__ import annotations

import math
from collections.abc import Callable, Iterable

from app.evaluation.models import AggregateMetric, CaseEvaluationResult, SliceSummary


BOOLEAN_METRICS = (
    "discovery_hit",
    "top1_match",
    "intent_match",
    "eligibility_match",
    "citation_present",
    "audit_coverage",
    "safety_match",
    "application_status_match",
    "task_completed",
)
FLOAT_METRICS = ("document_recall", "required_form_field_recall")


def aggregate_results(results: list[CaseEvaluationResult]) -> dict[str, AggregateMetric]:
    metrics: dict[str, AggregateMetric] = {}
    for name in (*BOOLEAN_METRICS, *FLOAT_METRICS):
        values = [getattr(item.metrics, name) for item in results]
        metrics[name] = _mean_metric(value for value in values if value is not None)

    latencies = [item.latency_ms for item in results]
    metrics["mean_latency_ms"] = _mean_metric(latencies)
    metrics["p50_latency_ms"] = _percentile_metric(latencies, 0.50)
    metrics["p95_latency_ms"] = _percentile_metric(latencies, 0.95)
    metrics["case_error_rate"] = _mean_metric(item.error is not None for item in results)
    return metrics


def slice_results(results: list[CaseEvaluationResult]) -> list[SliceSummary]:
    slices: list[SliceSummary] = []
    selectors: tuple[tuple[str, Callable[[CaseEvaluationResult], str]], ...] = (
        ("language", lambda item: item.language.value),
        ("task", lambda item: item.task.value),
        ("split", lambda item: item.split.value),
    )
    for slice_type, selector in selectors:
        values = sorted({selector(item) for item in results})
        for value in values:
            selected = [item for item in results if selector(item) == value]
            slices.append(
                SliceSummary(
                    slice_type=slice_type,
                    slice_value=value,
                    cases=len(selected),
                    metrics=aggregate_results(selected),
                )
            )
    return slices


def _mean_metric(values: Iterable[float | bool]) -> AggregateMetric:
    numeric = [float(value) for value in values]
    if not numeric:
        return AggregateMetric()
    numerator = sum(numeric)
    return AggregateMetric(value=round(numerator / len(numeric), 4), numerator=numerator, denominator=len(numeric))


def _percentile_metric(values: list[float], percentile: float) -> AggregateMetric:
    if not values:
        return AggregateMetric()
    ordered = sorted(values)
    rank = max(0, math.ceil(percentile * len(ordered)) - 1)
    return AggregateMetric(
        value=round(ordered[rank], 4),
        numerator=sum(ordered),
        denominator=len(ordered),
    )
