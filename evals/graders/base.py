"""Grader interface and shared configuration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from backend.schemas import GraderResult, TraceRecord
from evals.models import EvalCase


@dataclass(frozen=True)
class Budgets:
    """Per-request budgets enforced by the latency and cost graders."""

    latency_ms: float = 2500.0
    cost_usd: float = 0.002


class Grader(Protocol):
    """A deterministic check of one trace against one case."""

    name: str

    def grade(self, case: EvalCase, trace: TraceRecord) -> GraderResult: ...


def no_output(grader: str) -> GraderResult:
    """Result for graders that need a valid output when the pipeline produced none.

    The root cause is already tagged by the schema grader, so no tag is added here.
    """
    return GraderResult(
        grader=grader,
        passed=False,
        score=0.0,
        detail="Not gradable: the pipeline produced no valid output.",
    )
