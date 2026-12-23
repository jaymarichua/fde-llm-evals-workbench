"""Populate an empty workbench with demo data.

    python -m evals.seed

Runs every prompt version over the golden dataset, records the gate verdict for each
consecutive pair and adds a few playground traces, so the UI has something to show on
first start. It does nothing if eval runs already exist, and it refuses to run against
a paid provider.
"""

from __future__ import annotations

import asyncio
import itertools
import sys

from backend.config import Settings
from backend.main import build_state
from backend.schemas import TriageInput
from evals.compare import compare_runs
from evals.dataset import load_dataset
from evals.graders.judge import MockJudge
from evals.models import EvalRunDetail
from evals.runner import EvalRunner

_PLAYGROUND_SAMPLES = [
    TriageInput(
        subject="Webhook retries",
        body="How do I configure webhook retries for failed deliveries? Account ACC-44021.",
        channel="chat",
        customer_tier="business",
    ),
    TriageInput(
        subject="Depot offline",
        body=(
            "Scanning has been down for everyone at our Botany depot since 6am. "
            "Roughly 140 staff cannot dispatch. Account ACC-30990."
        ),
        channel="phone_transcript",
        customer_tier="enterprise",
    ),
]


async def seed() -> int:
    settings = Settings()
    if settings.llm_provider != "mock":
        print("Seeding only runs with LLM_PROVIDER=mock; skipped.", file=sys.stderr)
        return 0
    state = await build_state(settings)
    if await state.evals.list_runs(limit=1):
        print("Eval runs already exist; nothing to seed.")
        return 0

    dataset = load_dataset()
    runs: list[EvalRunDetail] = []
    versions = sorted(state.prompts.versions(), key=lambda v: state.prompts.get(v).created)
    for version in versions:
        runner = EvalRunner(
            pipeline=state.pipeline, traces=state.traces, store=state.evals, judge=MockJudge()
        )
        runs.append(await runner.run(dataset, version))
    for baseline, candidate in itertools.pairwise(runs):
        comparison = compare_runs(baseline, candidate)
        await state.evals.save_comparison(comparison)
        verdict = "pass" if comparison.passed else "fail"
        print(f"{baseline.prompt_version} -> {candidate.prompt_version}: gate {verdict}")
    for sample in _PLAYGROUND_SAMPLES:
        await state.pipeline.run(sample, source="playground")
    print(f"Seeded {len(runs)} eval runs into {state.database.path}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(seed()))
