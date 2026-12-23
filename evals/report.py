"""Plain-text and Markdown rendering of eval results for terminals and CI summaries."""

from __future__ import annotations

from evals.models import Comparison, EvalRun, GateCheck, MetricDelta, TransitionStatus

_STATUS_LABELS: dict[TransitionStatus, str] = {
    "regressed": "REGRESSED",
    "still_failing": "STILL FAILING",
    "fixed": "FIXED",
    "still_passing": "STILL PASSING",
}
_REPORTED_STATUSES: tuple[TransitionStatus, ...] = ("regressed", "still_failing", "fixed")


def _value(metric: MetricDelta, value: float | None) -> str:
    if value is None:
        return "n/a"
    match metric.unit:
        case "ratio":
            return f"{value * 100:.1f}%"
        case "ms":
            return f"{value:.0f} ms"
        case "usd":
            return f"${value:.6f}"
        case "score":
            return f"{value:.3f}"


def _delta(metric: MetricDelta) -> str:
    if metric.delta is None:
        return "n/a"
    match metric.unit:
        case "ratio":
            return f"{metric.delta * 100:+.1f} pts"
        case "ms":
            return f"{metric.delta:+.0f} ms"
        case "usd":
            return f"{metric.delta:+.6f}"
        case "score":
            return f"{metric.delta:+.3f}"


def _run_line(role: str, run: EvalRun) -> str:
    return (
        f"{role:<10} {run.prompt_version} (prompt {run.prompt_sha}, run {run.id[:8]}) "
        f"on {run.provider}/{run.model}"
    )


def _verdict(passed: bool) -> str:
    return "PASS" if passed else "FAIL"


def _checks_text(checks: list[GateCheck]) -> list[str]:
    width = max(len(check.name) for check in checks)
    return [
        f"  {_verdict(check.passed):<4}  {check.name:<{width}}  {check.detail}" for check in checks
    ]


def render_run_text(run: EvalRun, checks: list[GateCheck]) -> str:
    summary = run.summary
    recall = summary.escalation.recall
    mean_cost = summary.cost.mean_usd
    lines = [
        "Eval run",
        _run_line("Candidate", run),
        f"Dataset    {run.dataset_name}@{run.dataset_sha} ({summary.total_cases} cases), "
        f"judge {run.judge}",
        "",
        f"Pass rate          {summary.pass_rate * 100:.1f}% "
        f"({summary.passed_cases}/{summary.total_cases})",
        f"Escalation recall  {'n/a' if recall is None else f'{recall * 100:.1f}%'}",
        f"Safety pass rate   {summary.safety_pass_rate * 100:.1f}%",
        f"Schema validity    {summary.schema_valid_rate * 100:.1f}%",
        f"Latency p50 / p95  {summary.latency.p50_ms:.0f} ms / {summary.latency.p95_ms:.0f} ms",
        f"Mean cost          {'n/a' if mean_cost is None else f'${mean_cost:.6f}'}",
        "",
        "Category pass rates",
    ]
    lines += [
        f"  {category:<12} {stat.passed}/{stat.total}  {stat.pass_rate * 100:.1f}%"
        for category, stat in summary.by_category.items()
    ]
    lines += ["", "Failure taxonomy (cases tagged)"]
    lines += [f"  {tag:<26} {count}" for tag, count in summary.failure_taxonomy.items()] or [
        "  none"
    ]
    lines += ["", "Gate checks", *_checks_text(checks), ""]
    lines.append(f"RESULT: {_verdict(all(check.passed for check in checks))}")
    return "\n".join(lines)


def render_comparison_text(comparison: Comparison) -> str:
    baseline, candidate = comparison.baseline, comparison.candidate
    lines = [
        "Eval regression gate",
        _run_line("Baseline", baseline),
        _run_line("Candidate", candidate),
        f"Dataset    {candidate.dataset_name}@{candidate.dataset_sha} "
        f"({candidate.summary.total_cases} cases), judge {candidate.judge}",
        "",
        f"{'Metric':<24}{'Baseline':>14}{'Candidate':>14}{'Delta':>14}",
    ]
    lines += [
        f"{metric.label:<24}{_value(metric, metric.baseline):>14}"
        f"{_value(metric, metric.candidate):>14}{_delta(metric):>14}"
        for metric in comparison.metrics
    ]
    lines += ["", f"{'Category':<24}{'Cases':>6}{'Baseline':>11}{'Candidate':>11}{'Delta':>12}"]
    lines += [
        f"{item.category:<24}{item.total:>6}{item.baseline_pass_rate * 100:>10.1f}%"
        f"{item.candidate_pass_rate * 100:>10.1f}%{item.delta * 100:>+8.1f} pts"
        for item in comparison.categories
    ]
    lines += ["", f"{'Failure tag':<28}{'Baseline':>9}{'Candidate':>10}{'Delta':>7}"]
    lines += [
        f"{item.tag:<28}{item.baseline:>9}{item.candidate:>10}{item.delta:>+7}"
        for item in comparison.taxonomy
    ] or ["none"]

    counts = comparison.transition_counts
    lines += [
        "",
        f"Case transitions: {counts['fixed']} fixed, {counts['regressed']} regressed, "
        f"{counts['still_failing']} still failing, {counts['still_passing']} still passing",
    ]
    for case in comparison.cases:
        if case.status in _REPORTED_STATUSES:
            tags = ", ".join(case.candidate_tags) or "-"
            lines.append(f"  {_STATUS_LABELS[case.status]:<14} {case.case_id:<40} {tags}")

    lines += ["", "Gate checks", *_checks_text(comparison.checks), ""]
    lines.append(f"RESULT: {_verdict(comparison.passed)}")
    return "\n".join(lines)


def render_comparison_markdown(comparison: Comparison) -> str:
    baseline, candidate = comparison.baseline, comparison.candidate
    lines = [
        f"## Eval regression gate: {_verdict(comparison.passed)}",
        "",
        f"Baseline `{baseline.prompt_version}` against candidate `{candidate.prompt_version}` "
        f"on `{candidate.dataset_name}@{candidate.dataset_sha}` "
        f"({candidate.summary.total_cases} cases, {candidate.provider}/{candidate.model}, "
        f"judge {candidate.judge}).",
        "",
        "| Metric | Baseline | Candidate | Delta |",
        "| --- | ---: | ---: | ---: |",
    ]
    lines += [
        f"| {metric.label} | {_value(metric, metric.baseline)} "
        f"| {_value(metric, metric.candidate)} | {_delta(metric)} |"
        for metric in comparison.metrics
    ]
    lines += [
        "",
        "| Category | Cases | Baseline | Candidate | Delta |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    lines += [
        f"| {item.category} | {item.total} | {item.baseline_pass_rate * 100:.1f}% "
        f"| {item.candidate_pass_rate * 100:.1f}% | {item.delta * 100:+.1f} pts |"
        for item in comparison.categories
    ]
    lines += ["", "| Failure tag | Baseline | Candidate | Delta |", "| --- | ---: | ---: | ---: |"]
    lines += [
        f"| `{item.tag}` | {item.baseline} | {item.candidate} | {item.delta:+} |"
        for item in comparison.taxonomy
    ]
    lines += ["", "| Gate check | Result | Detail |", "| --- | --- | --- |"]
    lines += [
        f"| `{check.name}` | {_verdict(check.passed)} | {check.detail} |"
        for check in comparison.checks
    ]
    changed = [case for case in comparison.cases if case.status in _REPORTED_STATUSES]
    if changed:
        lines += ["", "| Case | Status | Candidate failure tags |", "| --- | --- | --- |"]
        lines += [
            f"| `{case.case_id}` | {_STATUS_LABELS[case.status].lower()} "
            f"| {', '.join(f'`{tag}`' for tag in case.candidate_tags) or '-'} |"
            for case in changed
        ]
    return "\n".join(lines) + "\n"
