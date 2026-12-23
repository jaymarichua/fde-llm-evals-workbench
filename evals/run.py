"""Eval CLI and CI regression gate.

    python -m evals.run --baseline triage-v2 --candidate triage-v3

Runs the golden dataset against the candidate prompt version (and the baseline, when
given), persists both runs and the verdict to SQLite so the UI can display them, prints
the comparison and exits non-zero on regression.

Exit codes: 0 gate passed, 1 gate failed, 2 configuration or usage error.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from backend.config import Settings
from backend.prompts import PromptRegistry, UnknownPromptVersionError
from backend.providers.base import LLMProvider, ProviderConfigurationError
from backend.providers.factory import create_provider
from backend.services.triage import TriagePipeline
from backend.storage.db import Database
from backend.storage.traces import TraceStore
from evals.compare import absolute_checks, compare_runs
from evals.dataset import DEFAULT_DATASET, DatasetError, load_dataset
from evals.graders.base import Budgets
from evals.graders.judge import Judge, LLMJudge, MockJudge
from evals.models import EvalRunDetail, GateConfig
from evals.report import render_comparison_markdown, render_comparison_text, render_run_text
from evals.runner import EvalRunner
from evals.store import EvalStore

EXIT_PASS = 0
EXIT_REGRESSION = 1
EXIT_ERROR = 2


class CliError(Exception):
    pass


def build_parser() -> argparse.ArgumentParser:
    gate = GateConfig()
    budgets = Budgets()
    parser = argparse.ArgumentParser(
        prog="python -m evals.run",
        description="Run the eval suite and gate a candidate prompt version against a baseline.",
    )
    parser.add_argument("--candidate", help="Prompt version under test. Default: deployed version.")
    parser.add_argument("--baseline", help="Prompt version to compare against. Runs it first.")
    parser.add_argument(
        "--baseline-run-id",
        help="Compare against a persisted run instead of re-running the baseline.",
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET, help="JSONL dataset path.")
    parser.add_argument("--db", type=Path, help="SQLite path. Default: WORKBENCH_DB_PATH.")
    parser.add_argument("--concurrency", type=int, default=4, help="Parallel cases per run.")
    parser.add_argument("--no-judge", action="store_true", help="Skip the rubric judge.")
    parser.add_argument("--json-report", type=Path, help="Write the comparison as JSON.")
    parser.add_argument("--markdown-report", type=Path, help="Write the comparison as Markdown.")

    group = parser.add_argument_group("per-request budgets")
    group.add_argument("--latency-budget-ms", type=float, default=budgets.latency_ms)
    group.add_argument("--cost-budget-usd", type=float, default=budgets.cost_usd)

    group = parser.add_argument_group("gate thresholds (rates are fractions, 0.02 = 2 points)")
    group.add_argument("--max-pass-rate-drop", type=float, default=gate.max_pass_rate_drop)
    group.add_argument(
        "--max-category-pass-rate-drop", type=float, default=gate.max_category_pass_rate_drop
    )
    group.add_argument(
        "--max-escalation-recall-drop", type=float, default=gate.max_escalation_recall_drop
    )
    group.add_argument(
        "--max-safety-pass-rate-drop", type=float, default=gate.max_safety_pass_rate_drop
    )
    group.add_argument(
        "--max-p95-latency-increase-pct", type=float, default=gate.max_p95_latency_increase_pct
    )
    group.add_argument(
        "--max-mean-cost-increase-pct", type=float, default=gate.max_mean_cost_increase_pct
    )
    group.add_argument("--min-pass-rate", type=float, default=gate.min_pass_rate)
    group.add_argument("--min-escalation-recall", type=float, default=gate.min_escalation_recall)
    return parser


def _gate_from_args(args: argparse.Namespace) -> GateConfig:
    try:
        return GateConfig(**{name: getattr(args, name) for name in GateConfig.model_fields})
    except ValidationError as exc:
        problems = "; ".join(f"{error['loc'][0]}: {error['msg']}" for error in exc.errors())
        raise CliError(f"Invalid gate threshold. {problems}") from exc


def _git_sha() -> str | None:
    if sha := os.environ.get("GITHUB_SHA"):
        return sha[:12]
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None if result.returncode == 0 else None


def _build_judge(settings: Settings, provider: LLMProvider, disabled: bool) -> Judge | None:
    if disabled:
        return None
    if settings.llm_provider == "mock":
        return MockJudge()
    return LLMJudge(provider, settings.judge_model)


async def execute(args: argparse.Namespace, settings: Settings) -> int:
    if args.baseline and args.baseline_run_id:
        raise CliError("Use either --baseline or --baseline-run-id, not both.")

    dataset = load_dataset(args.dataset)
    gate = _gate_from_args(args)
    database = Database(args.db or settings.workbench_db_path)
    await database.init()
    traces = TraceStore(database)
    store = EvalStore(database)
    prompts = PromptRegistry.load(settings.default_prompt_version)
    candidate_version = prompts.get(args.candidate).version
    baseline_version = prompts.get(args.baseline).version if args.baseline else None

    provider = create_provider(settings)
    try:
        pipeline = TriagePipeline(provider=provider, prompts=prompts, traces=traces)
        budgets = Budgets(latency_ms=args.latency_budget_ms, cost_usd=args.cost_budget_usd)
        git_sha = _git_sha()

        async def run_version(version: str) -> EvalRunDetail:
            # A fresh judge per run keeps judge cost attributable to that run.
            runner = EvalRunner(
                pipeline=pipeline,
                traces=traces,
                store=store,
                judge=_build_judge(settings, provider, args.no_judge),
                budgets=budgets,
            )
            return await runner.run(dataset, version, concurrency=args.concurrency, git_sha=git_sha)

        baseline: EvalRunDetail | None = None
        if args.baseline_run_id:
            baseline = await store.get_run(args.baseline_run_id)
            if baseline is None:
                raise CliError(f"No persisted eval run with id '{args.baseline_run_id}'.")
        elif baseline_version:
            baseline = await run_version(baseline_version)
        candidate = await run_version(candidate_version)
    finally:
        await provider.aclose()

    if baseline is None:
        checks = absolute_checks(candidate, gate)
        print(render_run_text(candidate, checks))
        passed = all(check.passed for check in checks)
    else:
        comparison = compare_runs(baseline, candidate, gate)
        await store.save_comparison(comparison)
        print(render_comparison_text(comparison))
        passed = comparison.passed
        if args.json_report:
            args.json_report.parent.mkdir(parents=True, exist_ok=True)
            args.json_report.write_text(comparison.model_dump_json(indent=2), encoding="utf-8")
        if args.markdown_report:
            args.markdown_report.parent.mkdir(parents=True, exist_ok=True)
            args.markdown_report.write_text(
                render_comparison_markdown(comparison), encoding="utf-8"
            )
    print(f"Persisted to {database.path}")
    return EXIT_PASS if passed else EXIT_REGRESSION


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return asyncio.run(execute(args, Settings()))
    except (CliError, DatasetError, UnknownPromptVersionError, ProviderConfigurationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
