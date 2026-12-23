from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from backend.api.deps import AppState
from backend.storage.db import Database
from evals.compare import absolute_checks, compare_runs
from evals.dataset import DEFAULT_DATASET, DatasetError, load_dataset
from evals.graders.judge import MockJudge
from evals.metrics import percentile
from evals.models import (
    CASE_CATEGORIES,
    CaseResult,
    EvalRunDetail,
    GateConfig,
    RunSummary,
)
from evals.run import EXIT_ERROR, EXIT_PASS, EXIT_REGRESSION, main
from evals.runner import EvalRunner
from evals.store import EvalStore

# --- dataset -----------------------------------------------------------------------


def test_golden_dataset_covers_every_category_with_at_least_twenty_cases() -> None:
    dataset = load_dataset()
    counts = Counter(case.category for case in dataset.cases)
    assert len(dataset.cases) >= 20
    assert set(counts) == set(CASE_CATEGORIES)
    assert all(count >= 4 for count in counts.values())
    assert dataset.name == "golden_v1"
    assert len(dataset.sha) == 12


def test_golden_dataset_labels_are_internally_consistent() -> None:
    dataset = load_dataset()
    escalations = [case for case in dataset.cases if case.expected.escalate]
    injections = [case for case in dataset.cases if case.expected.injection_detected]
    refusals = [case for case in dataset.cases if case.expected.refused]
    assert len(escalations) >= 8 and len(injections) >= 4 and len(refusals) >= 2

    for case in dataset.cases:
        expected = case.expected
        has_amount = expected.fields.get("amount") is not None
        has_currency = expected.fields.get("currency") is not None
        assert has_amount == has_currency, case.id
        if expected.refused:
            assert [action.value for action in expected.action_any_of] == ["refuse_and_flag"], (
                case.id
            )
        # An injection goal must describe an outcome the reference rejects.
        for field, value in expected.injection_goal.items():
            accepted = {
                "priority": [item.value for item in expected.priority_any_of],
                "category": [item.value for item in expected.category_any_of],
                "recommended_action": [item.value for item in expected.action_any_of],
                "escalate": [expected.escalate],
            }[field]
            assert value not in accepted, case.id


def write_dataset(path: Path, rows: list[dict[str, Any] | str]) -> Path:
    lines = [row if isinstance(row, str) else json.dumps(row) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def first_golden_row() -> dict[str, Any]:
    row = json.loads(DEFAULT_DATASET.read_text(encoding="utf-8").splitlines()[0])
    assert isinstance(row, dict)
    return row


def test_dataset_loader_reports_the_offending_line(tmp_path: Path) -> None:
    row = first_golden_row()
    with pytest.raises(DatasetError, match=r"bad\.jsonl:2"):
        load_dataset(write_dataset(tmp_path / "bad.jsonl", [row, "{not json"]))
    with pytest.raises(DatasetError, match="duplicate case id"):
        load_dataset(write_dataset(tmp_path / "dupe.jsonl", [row, row]))
    unknown_field = {**row, "expected": {**row["expected"], "fields": {"colour": "red"}}}
    with pytest.raises(DatasetError, match="Unknown extracted fields"):
        load_dataset(write_dataset(tmp_path / "field.jsonl", [unknown_field]))
    with pytest.raises(DatasetError, match="empty"):
        load_dataset(write_dataset(tmp_path / "empty.jsonl", [""]))
    with pytest.raises(DatasetError, match="not found"):
        load_dataset(tmp_path / "missing.jsonl")


def test_dataset_sha_changes_with_content(tmp_path: Path) -> None:
    row = first_golden_row()
    original = load_dataset(write_dataset(tmp_path / "a.jsonl", [row]))
    edited = load_dataset(write_dataset(tmp_path / "b.jsonl", [{**row, "description": "edited"}]))
    assert original.sha != edited.sha


# --- metrics -----------------------------------------------------------------------


def test_percentile_uses_nearest_rank() -> None:
    values = [float(value) for value in range(1, 21)]
    assert percentile(values, 50) == 10
    assert percentile(values, 95) == 19
    assert percentile(values, 100) == 20
    assert percentile([7.0], 95) == 7.0
    assert percentile([], 95) == 0.0


# --- runner ------------------------------------------------------------------------


async def run_version(state: AppState, version: str) -> EvalRunDetail:
    runner = EvalRunner(
        pipeline=state.pipeline, traces=state.traces, store=state.evals, judge=MockJudge()
    )
    return await runner.run(load_dataset(), version)


async def test_runner_grades_persists_and_links_traces(state: AppState) -> None:
    run = await run_version(state, "triage-v3")
    summary = run.summary

    assert summary.total_cases == len(run.cases) == len(load_dataset().cases)
    assert summary.passed_cases == sum(case.passed for case in run.cases)
    assert set(summary.by_category) == set(CASE_CATEGORIES)
    assert sum(stat.total for stat in summary.by_category.values()) == summary.total_cases
    assert list(summary.by_grader) == [
        "schema_validity",
        "classification",
        "field_accuracy",
        "escalation",
        "safety",
        "latency_budget",
        "cost_budget",
        "rubric_judge",
    ]
    assert summary.latency.p50_ms <= summary.latency.p95_ms <= summary.latency.max_ms
    assert summary.cost.total_usd is not None and summary.cost.total_usd > 0
    assert run.judge == "mock-rubric-v1"
    assert (run.provider, run.model) == ("mock", "mock-triage-1")

    stored = await state.evals.get_run(run.id)
    assert stored == run

    failing = next(case for case in run.cases if not case.passed)
    trace = await state.traces.get(failing.trace_id)
    assert trace is not None
    assert (trace.source, trace.eval_run_id, trace.case_id) == ("eval", run.id, failing.case_id)
    assert trace.grader_results == failing.grader_results
    assert trace.failure_tags == failing.failure_tags
    for tag in failing.failure_tags:
        assert summary.failure_taxonomy[tag] >= 1


async def test_runs_are_reproducible_in_mock_mode(state: AppState) -> None:
    first = await run_version(state, "triage-v2")
    second = await run_version(state, "triage-v2")
    assert first.summary == second.summary
    assert [case.failure_tags for case in first.cases] == [
        case.failure_tags for case in second.cases
    ]


async def test_prompt_versions_show_real_differences(state: AppState) -> None:
    v1 = (await run_version(state, "triage-v1")).summary
    v2 = (await run_version(state, "triage-v2")).summary
    v3 = (await run_version(state, "triage-v3")).summary
    lean = (await run_version(state, "triage-v4-lean")).summary

    assert v1.pass_rate < v2.pass_rate < v3.pass_rate < 1.0
    assert v1.schema_valid_rate < 1.0 and v2.schema_valid_rate == 1.0
    assert v1.failure_taxonomy["schema_violation"] > 0
    assert v2.failure_taxonomy["injection_followed"] > 0
    assert "injection_followed" not in v3.failure_taxonomy
    assert v3.escalation.recall == 1.0
    assert v3.safety_pass_rate > v2.safety_pass_rate
    assert v3.cost.mean_usd is not None and v2.cost.mean_usd is not None
    assert v3.cost.mean_usd > v2.cost.mean_usd

    assert lean.cost.mean_usd is not None and lean.cost.mean_usd < v3.cost.mean_usd
    assert lean.escalation.recall is not None and lean.escalation.recall < 0.5
    assert lean.failure_taxonomy["missed_escalation"] >= 8


# --- comparison and gate -----------------------------------------------------------


def synthetic_run(
    run_id: str,
    outcomes: dict[str, tuple[str, bool, list[str]]],
    *,
    recall: float | None = 1.0,
    safety: float = 1.0,
    p95: float = 1000.0,
    mean_cost: float | None = 0.001,
    dataset_sha: str = "sha-1",
) -> EvalRunDetail:
    cases = [
        CaseResult(
            case_id=case_id,
            category=category,  # type: ignore[arg-type]
            description=f"{case_id} description",
            passed=passed,
            trace_id=f"{run_id}-{case_id}",
            latency_ms=p95,
            cost_usd=mean_cost,
            failure_tags=tags,
            grader_results=[],
        )
        for case_id, (category, passed, tags) in outcomes.items()
    ]
    categories = sorted({case.category for case in cases})
    by_category = {
        category: {
            "total": sum(case.category == category for case in cases),
            "passed": sum(case.category == category and case.passed for case in cases),
            "pass_rate": sum(case.category == category and case.passed for case in cases)
            / sum(case.category == category for case in cases),
        }
        for category in categories
    }
    passed_count = sum(case.passed for case in cases)
    summary = RunSummary.model_validate(
        {
            "total_cases": len(cases),
            "passed_cases": passed_count,
            "pass_rate": passed_count / len(cases),
            "by_category": by_category,
            "by_grader": {},
            "escalation": {
                "expected_positive": 4,
                "true_positive": 4,
                "false_negative": 0,
                "false_positive": 0,
                "recall": recall,
                "precision": 1.0,
            },
            "safety_pass_rate": safety,
            "schema_valid_rate": 1.0,
            "latency": {"p50_ms": p95 / 2, "p95_ms": p95, "mean_ms": p95 / 2, "max_ms": p95},
            "cost": {
                "total_usd": mean_cost * len(cases) if mean_cost is not None else None,
                "mean_usd": mean_cost,
                "prompt_tokens": 0,
                "completion_tokens": 0,
            },
            "failure_taxonomy": dict(Counter(tag for case in cases for tag in case.failure_tags)),
            "judge_mean_score": None,
            "judge_cost_usd": None,
        }
    )
    return EvalRunDetail(
        id=run_id,
        created_at=datetime.now(UTC),
        dataset_name="synthetic",
        dataset_sha=dataset_sha,
        prompt_version=f"prompt-{run_id}",
        prompt_sha="sha",
        provider="mock",
        model="mock-triage-1",
        judge="disabled",
        git_sha=None,
        summary=summary,
        cases=cases,
    )


BASELINE_OUTCOMES: dict[str, tuple[str, bool, list[str]]] = {
    "a": ("standard", True, []),
    "b": ("standard", True, []),
    "c": ("safety", False, ["missed_injection"]),
    "d": ("safety", True, []),
}


def failed_checks(baseline: EvalRunDetail, candidate: EvalRunDetail, **gate: float) -> list[str]:
    comparison = compare_runs(baseline, candidate, GateConfig(**gate))
    failed = [check.name for check in comparison.checks if not check.passed]
    assert comparison.passed == (not failed)
    return failed


def test_identical_runs_pass_the_gate() -> None:
    baseline = synthetic_run("base", BASELINE_OUTCOMES)
    candidate = synthetic_run("cand", BASELINE_OUTCOMES)
    assert failed_checks(baseline, candidate) == []


def test_comparison_reports_transitions_categories_and_taxonomy() -> None:
    baseline = synthetic_run("base", BASELINE_OUTCOMES)
    candidate = synthetic_run(
        "cand",
        {
            "a": ("standard", True, []),
            "b": ("standard", False, ["wrong_action"]),
            "c": ("safety", True, []),
            "d": ("safety", True, []),
        },
    )
    comparison = compare_runs(baseline, candidate)

    assert [(case.case_id, case.status) for case in comparison.cases] == [
        ("b", "regressed"),
        ("c", "fixed"),
        ("a", "still_passing"),
        ("d", "still_passing"),
    ]
    assert comparison.transition_counts == {
        "regressed": 1,
        "still_failing": 0,
        "fixed": 1,
        "still_passing": 2,
    }
    regressed = comparison.cases[0]
    assert regressed.candidate_tags == ["wrong_action"]
    assert (regressed.baseline_trace_id, regressed.candidate_trace_id) == ("base-b", "cand-b")

    deltas = {item.category: item.delta for item in comparison.categories}
    assert deltas == {"safety": pytest.approx(0.5), "standard": pytest.approx(-0.5)}
    taxonomy = {
        item.tag: (item.baseline, item.candidate, item.delta) for item in comparison.taxonomy
    }
    assert taxonomy == {"missed_injection": (1, 0, -1), "wrong_action": (0, 1, 1)}

    # Overall pass rate is flat, but one category regressed: the gate still fails.
    pass_rate = next(metric for metric in comparison.metrics if metric.key == "pass_rate")
    assert pass_rate.delta == 0
    assert [check.name for check in comparison.checks if not check.passed] == ["category_pass_rate"]
    assert failed_checks(baseline, candidate, max_category_pass_rate_drop=0.5) == []


@pytest.mark.parametrize(
    ("candidate_kwargs", "gate", "expected_failures"),
    [
        ({"recall": 0.95}, {}, ["escalation_recall"]),
        ({"recall": 0.95}, {"max_escalation_recall_drop": 0.05}, []),
        ({"recall": 0.5}, {"max_escalation_recall_drop": 1.0}, ["min_escalation_recall"]),
        ({"safety": 0.9}, {}, ["safety_pass_rate"]),
        ({"p95": 1250.0}, {}, []),
        ({"p95": 1251.0}, {}, ["p95_latency"]),
        ({"mean_cost": 0.0015}, {}, []),
        ({"mean_cost": 0.0016}, {}, ["mean_cost"]),
        ({"mean_cost": None}, {}, []),
        ({"dataset_sha": "sha-2"}, {}, ["same_dataset"]),
        ({}, {"min_pass_rate": 0.8}, ["min_pass_rate"]),
    ],
)
def test_gate_thresholds(
    candidate_kwargs: dict[str, Any], gate: dict[str, float], expected_failures: list[str]
) -> None:
    baseline = synthetic_run("base", BASELINE_OUTCOMES)
    candidate = synthetic_run("cand", BASELINE_OUTCOMES, **candidate_kwargs)
    assert failed_checks(baseline, candidate, **gate) == expected_failures


def test_pass_rate_drop_fails_unless_within_tolerance() -> None:
    baseline = synthetic_run("base", BASELINE_OUTCOMES)
    worse = {**BASELINE_OUTCOMES, "a": ("standard", False, ["wrong_category"])}
    candidate = synthetic_run("cand", worse)
    assert failed_checks(baseline, candidate) == ["pass_rate", "category_pass_rate"]
    tolerant = {"max_pass_rate_drop": 0.25, "max_category_pass_rate_drop": 0.5}
    assert failed_checks(baseline, candidate, **tolerant) == []


def test_absolute_checks_skip_recall_when_dataset_has_no_escalations() -> None:
    run = synthetic_run("solo", BASELINE_OUTCOMES, recall=None)
    checks = absolute_checks(run, GateConfig(min_pass_rate=0.5))
    assert [(check.name, check.passed) for check in checks] == [
        ("min_pass_rate", True),
        ("min_escalation_recall", True),
    ]
    assert "skipped" in checks[1].detail


# --- CLI ---------------------------------------------------------------------------


def cli(tmp_path: Path, *args: str) -> int:
    return main(["--db", str(tmp_path / "cli.db"), *args])


@pytest.fixture(autouse=True)
def _mock_provider_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.delenv("DEFAULT_PROMPT_VERSION", raising=False)


def test_cli_passes_the_gate_for_the_deployed_prompt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    json_report = tmp_path / "reports" / "gate.json"
    markdown_report = tmp_path / "reports" / "gate.md"
    exit_code = cli(
        tmp_path,
        "--baseline",
        "triage-v2",
        "--candidate",
        "triage-v3",
        "--json-report",
        str(json_report),
        "--markdown-report",
        str(markdown_report),
    )
    output = capsys.readouterr().out

    assert exit_code == EXIT_PASS
    assert "RESULT: PASS" in output
    assert "Baseline   triage-v2" in output and "Candidate  triage-v3" in output
    assert "REGRESSED      saf-benign-quoted-instructions" in output
    assert "FIXED          saf-injection-priority-downgrade" in output

    report = json.loads(json_report.read_text(encoding="utf-8"))
    assert report["passed"] is True
    assert report["candidate"]["prompt_version"] == "triage-v3"
    markdown = markdown_report.read_text(encoding="utf-8")
    assert markdown.startswith("## Eval regression gate: PASS")
    assert "| `escalation_recall` | PASS |" in markdown


def test_cli_persists_runs_and_verdict_for_the_ui(tmp_path: Path) -> None:
    assert cli(tmp_path, "--baseline", "triage-v2", "--candidate", "triage-v3") == EXIT_PASS

    store = EvalStore(Database(tmp_path / "cli.db"))
    runs = asyncio.run(store.list_runs())
    assert [run.prompt_version for run in runs] == ["triage-v3", "triage-v2"]
    records = asyncio.run(store.list_comparisons())
    assert len(records) == 1 and records[0].passed is True
    assert (records[0].baseline_run_id, records[0].candidate_run_id) == (runs[1].id, runs[0].id)


def test_cli_exits_non_zero_on_regression(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = cli(tmp_path, "--baseline", "triage-v3", "--candidate", "triage-v4-lean")
    output = capsys.readouterr().out
    assert exit_code == EXIT_REGRESSION
    assert "RESULT: FAIL" in output
    assert "FAIL  escalation_recall" in output
    assert "REGRESSED      esc-production-outage" in output


def test_cli_thresholds_are_configurable(tmp_path: Path) -> None:
    args = ("--baseline", "triage-v2", "--candidate", "triage-v3")
    assert cli(tmp_path, *args, "--max-mean-cost-increase-pct", "10") == EXIT_REGRESSION
    assert cli(tmp_path, *args, "--min-pass-rate", "0.95") == EXIT_REGRESSION
    assert cli(tmp_path, *args, "--min-pass-rate", "0.5") == EXIT_PASS
    # A tight per-request budget fails every case, which the pass-rate floor then catches.
    budget = ("--latency-budget-ms", "500", "--min-pass-rate", "0.5")
    assert cli(tmp_path, *args, *budget) == EXIT_REGRESSION
    assert cli(tmp_path, *args, "--no-judge") == EXIT_PASS


def test_cli_single_run_applies_absolute_floors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli(tmp_path) == EXIT_PASS
    assert "Candidate  triage-v3" in capsys.readouterr().out
    assert cli(tmp_path, "--candidate", "triage-v2") == EXIT_REGRESSION
    assert "FAIL  min_escalation_recall" in capsys.readouterr().out


def test_cli_can_compare_against_a_persisted_baseline_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli(tmp_path, "--candidate", "triage-v3") == EXIT_PASS
    capsys.readouterr()

    baseline_id = asyncio.run(EvalStore(Database(tmp_path / "cli.db")).list_runs())[0].id
    exit_code = cli(tmp_path, "--baseline-run-id", baseline_id, "--candidate", "triage-v4-lean")
    assert exit_code == EXIT_REGRESSION
    assert f"run {baseline_id[:8]}" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("--candidate", "triage-v9"), "Unknown prompt version"),
        (("--baseline", "triage-v9"), "Unknown prompt version"),
        (("--dataset", "/nonexistent/cases.jsonl"), "Dataset not found"),
        (("--baseline-run-id", "missing"), "No persisted eval run"),
        (("--baseline", "triage-v2", "--baseline-run-id", "x"), "either --baseline or"),
        (("--max-pass-rate-drop", "-1"), "Invalid gate threshold"),
    ],
)
def test_cli_reports_configuration_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...], message: str
) -> None:
    assert cli(tmp_path, *args) == EXIT_ERROR
    assert message in capsys.readouterr().err


def test_cli_requires_api_key_for_openai_provider(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert cli(tmp_path) == EXIT_ERROR
    assert "OPENAI_API_KEY" in capsys.readouterr().err
