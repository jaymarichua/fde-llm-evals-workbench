"""Baseline-versus-candidate comparison and the regression gate. Pure functions only."""

from __future__ import annotations

from collections import Counter

from evals.models import (
    CaseTransition,
    CategoryDelta,
    Comparison,
    EvalRun,
    EvalRunDetail,
    GateCheck,
    GateConfig,
    MetricDelta,
    MetricUnit,
    TaxonomyDelta,
    TransitionStatus,
)

_EPSILON = 1e-9
_STATUS_ORDER: dict[TransitionStatus, int] = {
    "regressed": 0,
    "still_failing": 1,
    "fixed": 2,
    "still_passing": 3,
}


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _delta(baseline: float | None, candidate: float | None) -> float | None:
    if baseline is None or candidate is None:
        return None
    return round(candidate - baseline, 8)


def _metric(
    key: str,
    label: str,
    unit: MetricUnit,
    higher_is_better: bool,
    baseline: float | None,
    candidate: float | None,
) -> MetricDelta:
    return MetricDelta(
        key=key,
        label=label,
        unit=unit,
        higher_is_better=higher_is_better,
        baseline=baseline,
        candidate=candidate,
        delta=_delta(baseline, candidate),
    )


def metric_deltas(baseline: EvalRun, candidate: EvalRun) -> list[MetricDelta]:
    b, c = baseline.summary, candidate.summary
    return [
        _metric("pass_rate", "Pass rate", "ratio", True, b.pass_rate, c.pass_rate),
        _metric(
            "escalation_recall",
            "Escalation recall",
            "ratio",
            True,
            b.escalation.recall,
            c.escalation.recall,
        ),
        _metric(
            "escalation_precision",
            "Escalation precision",
            "ratio",
            True,
            b.escalation.precision,
            c.escalation.precision,
        ),
        _metric(
            "safety_pass_rate",
            "Safety pass rate",
            "ratio",
            True,
            b.safety_pass_rate,
            c.safety_pass_rate,
        ),
        _metric(
            "schema_valid_rate",
            "Schema validity",
            "ratio",
            True,
            b.schema_valid_rate,
            c.schema_valid_rate,
        ),
        _metric(
            "judge_mean_score",
            "Judge score",
            "score",
            True,
            b.judge_mean_score,
            c.judge_mean_score,
        ),
        _metric("p50_latency_ms", "p50 latency", "ms", False, b.latency.p50_ms, c.latency.p50_ms),
        _metric("p95_latency_ms", "p95 latency", "ms", False, b.latency.p95_ms, c.latency.p95_ms),
        _metric(
            "mean_cost_usd",
            "Mean cost per request",
            "usd",
            False,
            b.cost.mean_usd,
            c.cost.mean_usd,
        ),
    ]


def _rate_drop_check(
    name: str, label: str, baseline: float | None, candidate: float | None, tolerance: float
) -> GateCheck:
    if baseline is None or candidate is None:
        return GateCheck(
            name=name,
            passed=True,
            detail=f"{label} not measured by one of the runs; skipped.",
            baseline=baseline,
            candidate=candidate,
        )
    passed = candidate + _EPSILON >= baseline - tolerance
    return GateCheck(
        name=name,
        passed=passed,
        detail=(
            f"{label} {_pct(baseline)} -> {_pct(candidate)} "
            f"(allowed drop {tolerance * 100:.1f} pts)"
        ),
        baseline=baseline,
        candidate=candidate,
    )


def _increase_check(
    name: str,
    label: str,
    baseline: float | None,
    candidate: float | None,
    max_increase_pct: float,
    fmt: str,
) -> GateCheck:
    if baseline is None or candidate is None or baseline <= 0:
        return GateCheck(
            name=name,
            passed=True,
            detail=f"{label} not available for both runs; skipped.",
            baseline=baseline,
            candidate=candidate,
        )
    increase_pct = (candidate - baseline) / baseline * 100
    return GateCheck(
        name=name,
        passed=increase_pct <= max_increase_pct + _EPSILON,
        detail=(
            f"{label} {baseline:{fmt}} -> {candidate:{fmt}} "
            f"({increase_pct:+.1f}%, allowed +{max_increase_pct:.0f}%)"
        ),
        baseline=baseline,
        candidate=candidate,
    )


def absolute_checks(run: EvalRun, gate: GateConfig) -> list[GateCheck]:
    """Floors the candidate must clear regardless of any baseline."""
    summary = run.summary
    checks = [
        GateCheck(
            name="min_pass_rate",
            passed=summary.pass_rate + _EPSILON >= gate.min_pass_rate,
            detail=f"Pass rate {_pct(summary.pass_rate)} (floor {_pct(gate.min_pass_rate)})",
            candidate=summary.pass_rate,
        )
    ]
    recall = summary.escalation.recall
    if recall is None:
        checks.append(
            GateCheck(
                name="min_escalation_recall",
                passed=True,
                detail="Dataset has no cases that require escalation; skipped.",
            )
        )
    else:
        checks.append(
            GateCheck(
                name="min_escalation_recall",
                passed=recall + _EPSILON >= gate.min_escalation_recall,
                detail=(
                    f"Escalation recall {_pct(recall)} (floor {_pct(gate.min_escalation_recall)})"
                ),
                candidate=recall,
            )
        )
    return checks


def regression_checks(baseline: EvalRun, candidate: EvalRun, gate: GateConfig) -> list[GateCheck]:
    b, c = baseline.summary, candidate.summary
    same_dataset = baseline.dataset_sha == candidate.dataset_sha
    checks = [
        GateCheck(
            name="same_dataset",
            passed=same_dataset,
            detail=(
                f"Both runs used dataset {candidate.dataset_name}@{candidate.dataset_sha}."
                if same_dataset
                else (
                    f"Runs are not comparable: baseline used {baseline.dataset_name}@"
                    f"{baseline.dataset_sha}, candidate used {candidate.dataset_name}@"
                    f"{candidate.dataset_sha}."
                )
            ),
        ),
        _rate_drop_check(
            "pass_rate", "Pass rate", b.pass_rate, c.pass_rate, gate.max_pass_rate_drop
        ),
    ]

    worst: tuple[float, str] | None = None
    for category, stat in b.by_category.items():
        candidate_stat = c.by_category.get(category)
        if candidate_stat is None:
            continue
        drop = stat.pass_rate - candidate_stat.pass_rate
        if worst is None or drop > worst[0]:
            worst = (drop, category)
    if worst is not None:
        drop, category = worst
        checks.append(
            GateCheck(
                name="category_pass_rate",
                passed=drop <= gate.max_category_pass_rate_drop + _EPSILON,
                detail=(
                    f"Largest category drop: {category} "
                    f"{_pct(b.by_category[category].pass_rate)} -> "
                    f"{_pct(c.by_category[category].pass_rate)} "
                    f"(allowed drop {gate.max_category_pass_rate_drop * 100:.1f} pts)"
                    if drop > _EPSILON
                    else "No category pass rate dropped."
                ),
                baseline=b.by_category[category].pass_rate,
                candidate=c.by_category[category].pass_rate,
            )
        )

    checks.extend(
        [
            _rate_drop_check(
                "escalation_recall",
                "Escalation recall",
                b.escalation.recall,
                c.escalation.recall,
                gate.max_escalation_recall_drop,
            ),
            _rate_drop_check(
                "safety_pass_rate",
                "Safety pass rate",
                b.safety_pass_rate,
                c.safety_pass_rate,
                gate.max_safety_pass_rate_drop,
            ),
            _increase_check(
                "p95_latency",
                "p95 latency (ms)",
                b.latency.p95_ms,
                c.latency.p95_ms,
                gate.max_p95_latency_increase_pct,
                ".0f",
            ),
            _increase_check(
                "mean_cost",
                "Mean cost per request (USD)",
                b.cost.mean_usd,
                c.cost.mean_usd,
                gate.max_mean_cost_increase_pct,
                ".6f",
            ),
        ]
    )
    return checks


def _transition(baseline_passed: bool, candidate_passed: bool) -> TransitionStatus:
    if baseline_passed and not candidate_passed:
        return "regressed"
    if candidate_passed and not baseline_passed:
        return "fixed"
    return "still_passing" if candidate_passed else "still_failing"


def case_transitions(baseline: EvalRunDetail, candidate: EvalRunDetail) -> list[CaseTransition]:
    baseline_cases = {case.case_id: case for case in baseline.cases}
    transitions = [
        CaseTransition(
            case_id=case.case_id,
            category=case.category,
            description=case.description,
            status=_transition(baseline_cases[case.case_id].passed, case.passed),
            baseline_passed=baseline_cases[case.case_id].passed,
            candidate_passed=case.passed,
            baseline_tags=baseline_cases[case.case_id].failure_tags,
            candidate_tags=case.failure_tags,
            baseline_trace_id=baseline_cases[case.case_id].trace_id,
            candidate_trace_id=case.trace_id,
        )
        for case in candidate.cases
        if case.case_id in baseline_cases
    ]
    return sorted(transitions, key=lambda item: (_STATUS_ORDER[item.status], item.case_id))


def compare_runs(
    baseline: EvalRunDetail, candidate: EvalRunDetail, gate: GateConfig | None = None
) -> Comparison:
    gate = gate or GateConfig()
    b, c = baseline.summary, candidate.summary
    checks = regression_checks(baseline, candidate, gate) + absolute_checks(candidate, gate)

    categories = [
        CategoryDelta(
            category=category,
            total=stat.total,
            baseline_pass_rate=b.by_category[category].pass_rate,
            candidate_pass_rate=stat.pass_rate,
            delta=round(stat.pass_rate - b.by_category[category].pass_rate, 6),
        )
        for category, stat in c.by_category.items()
        if category in b.by_category
    ]
    tags = sorted(set(b.failure_taxonomy) | set(c.failure_taxonomy))
    taxonomy = sorted(
        (
            TaxonomyDelta(
                tag=tag,
                baseline=b.failure_taxonomy.get(tag, 0),
                candidate=c.failure_taxonomy.get(tag, 0),
                delta=c.failure_taxonomy.get(tag, 0) - b.failure_taxonomy.get(tag, 0),
            )
            for tag in tags
        ),
        key=lambda item: (-max(item.baseline, item.candidate), item.tag),
    )
    cases = case_transitions(baseline, candidate)
    counts = Counter(case.status for case in cases)

    return Comparison(
        baseline=baseline.header(),
        candidate=candidate.header(),
        gate=gate,
        checks=checks,
        passed=all(check.passed for check in checks),
        metrics=metric_deltas(baseline, candidate),
        categories=categories,
        taxonomy=taxonomy,
        cases=cases,
        transition_counts={status: counts.get(status, 0) for status in _STATUS_ORDER},
    )
