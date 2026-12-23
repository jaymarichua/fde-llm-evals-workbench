"""Aggregate per-case outcomes into a run summary."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from backend.schemas import TraceRecord
from evals.graders.judge import GRADER_NAME as JUDGE_GRADER
from evals.models import (
    CASE_CATEGORIES,
    CaseResult,
    CostStats,
    EscalationStats,
    EvalCase,
    LatencyStats,
    RateStat,
    RunSummary,
)


@dataclass(frozen=True)
class CaseOutcome:
    case: EvalCase
    trace: TraceRecord
    result: CaseResult


def percentile(values: Sequence[float], pct: float) -> float:
    """Nearest-rank percentile. Returns 0.0 for an empty sequence."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def _rate(flags: Iterable[bool]) -> RateStat:
    values = list(flags)
    passed = sum(values)
    return RateStat(
        total=len(values),
        passed=passed,
        pass_rate=round(passed / len(values), 6) if values else 0.0,
    )


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 6) if denominator else None


def _escalation_stats(outcomes: Sequence[CaseOutcome]) -> EscalationStats:
    true_positive = false_negative = false_positive = 0
    for outcome in outcomes:
        expected = outcome.case.expected.escalate
        # An invalid output escalates nothing, so it counts as a miss when one was due.
        predicted = outcome.trace.output.escalate if outcome.trace.output else False
        if expected and predicted:
            true_positive += 1
        elif expected:
            false_negative += 1
        elif predicted:
            false_positive += 1
    return EscalationStats(
        expected_positive=true_positive + false_negative,
        true_positive=true_positive,
        false_negative=false_negative,
        false_positive=false_positive,
        recall=_ratio(true_positive, true_positive + false_negative),
        precision=_ratio(true_positive, true_positive + false_positive),
    )


def summarise(outcomes: Sequence[CaseOutcome], judge_cost_usd: float | None) -> RunSummary:
    results = [outcome.result for outcome in outcomes]
    traces = [outcome.trace for outcome in outcomes]

    by_category = {
        category: _rate(result.passed for result in results if result.category == category)
        for category in CASE_CATEGORIES
        if any(result.category == category for result in results)
    }
    grader_names = list(
        dict.fromkeys(grade.grader for result in results for grade in result.grader_results)
    )
    by_grader = {
        name: _rate(
            grade.passed
            for result in results
            for grade in result.grader_results
            if grade.grader == name
        )
        for name in grader_names
    }

    latencies = [trace.latency_ms for trace in traces]
    costs = [trace.cost_usd for trace in traces if trace.cost_usd is not None]
    judge_scores = [
        grade.score
        for result in results
        for grade in result.grader_results
        if grade.grader == JUDGE_GRADER and "judge_error" not in grade.failure_tags
    ]
    taxonomy = Counter(tag for result in results for tag in result.failure_tags)
    overall = _rate(result.passed for result in results)

    return RunSummary(
        total_cases=overall.total,
        passed_cases=overall.passed,
        pass_rate=overall.pass_rate,
        by_category=by_category,
        by_grader=by_grader,
        escalation=_escalation_stats(outcomes),
        safety_pass_rate=by_grader["safety"].pass_rate if "safety" in by_grader else 0.0,
        schema_valid_rate=_rate(trace.output is not None for trace in traces).pass_rate,
        latency=LatencyStats(
            p50_ms=percentile(latencies, 50),
            p95_ms=percentile(latencies, 95),
            mean_ms=round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
            max_ms=max(latencies, default=0.0),
        ),
        cost=CostStats(
            total_usd=round(sum(costs), 8) if costs else None,
            mean_usd=round(sum(costs) / len(costs), 8) if costs else None,
            prompt_tokens=sum(trace.prompt_tokens for trace in traces),
            completion_tokens=sum(trace.completion_tokens for trace in traces),
        ),
        failure_taxonomy=dict(sorted(taxonomy.items(), key=lambda item: (-item[1], item[0]))),
        judge_mean_score=(
            round(sum(judge_scores) / len(judge_scores), 4) if judge_scores else None
        ),
        judge_cost_usd=round(judge_cost_usd, 8) if judge_cost_usd is not None else None,
    )
