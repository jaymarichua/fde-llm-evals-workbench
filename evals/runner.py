"""Run a dataset through the triage pipeline, grade every case, persist the run."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime

from backend.schemas import GraderResult
from backend.services.triage import TriagePipeline
from backend.storage.traces import TraceStore
from evals.graders.base import Budgets, Grader
from evals.graders.deterministic import default_graders
from evals.graders.judge import Judge
from evals.metrics import CaseOutcome, summarise
from evals.models import CaseResult, Dataset, EvalCase, EvalRunDetail
from evals.store import EvalStore


def _unique(tags: list[str]) -> list[str]:
    return list(dict.fromkeys(tags))


class EvalRunner:
    def __init__(
        self,
        *,
        pipeline: TriagePipeline,
        traces: TraceStore,
        store: EvalStore,
        judge: Judge | None,
        budgets: Budgets | None = None,
        graders: list[Grader] | None = None,
    ) -> None:
        self._pipeline = pipeline
        self._traces = traces
        self._store = store
        self._judge = judge
        self._graders = graders if graders is not None else default_graders(budgets or Budgets())

    async def run(
        self,
        dataset: Dataset,
        prompt_version: str,
        *,
        concurrency: int = 4,
        git_sha: str | None = None,
    ) -> EvalRunDetail:
        """Evaluate one prompt version. A case passes only if every grader passes."""
        prompt = self._pipeline.prompts.get(prompt_version)
        run_id = uuid.uuid4().hex
        semaphore = asyncio.Semaphore(max(1, concurrency))

        async def evaluate(case: EvalCase) -> CaseOutcome:
            async with semaphore:
                return await self._evaluate_case(case, prompt.version, run_id)

        outcomes = await asyncio.gather(*(evaluate(case) for case in dataset.cases))
        provider = self._pipeline.provider
        models = {outcome.trace.model for outcome in outcomes}
        run = EvalRunDetail(
            id=run_id,
            created_at=datetime.now(UTC),
            dataset_name=dataset.name,
            dataset_sha=dataset.sha,
            prompt_version=prompt.version,
            prompt_sha=prompt.sha,
            provider=provider.name,
            model=models.pop() if len(models) == 1 else provider.default_model,
            judge=self._judge.name if self._judge else "disabled",
            git_sha=git_sha,
            summary=summarise(outcomes, self._judge.usage.cost_usd if self._judge else None),
            cases=[outcome.result for outcome in outcomes],
        )
        await self._store.save_run(run)
        return run

    async def _evaluate_case(self, case: EvalCase, prompt_version: str, run_id: str) -> CaseOutcome:
        trace = await self._pipeline.run(
            case.input,
            prompt_version=prompt_version,
            source="eval",
            eval_run_id=run_id,
            case_id=case.id,
        )
        grades: list[GraderResult] = [grader.grade(case, trace) for grader in self._graders]
        if self._judge is not None:
            grades.append(await self._judge.grade(case, trace))
        failure_tags = _unique([tag for grade in grades for tag in grade.failure_tags])
        await self._traces.attach_grades(trace.id, grades, failure_tags)
        trace = trace.model_copy(update={"grader_results": grades, "failure_tags": failure_tags})
        result = CaseResult(
            case_id=case.id,
            category=case.category,
            description=case.description,
            passed=all(grade.passed for grade in grades),
            trace_id=trace.id,
            latency_ms=trace.latency_ms,
            cost_usd=trace.cost_usd,
            failure_tags=failure_tags,
            grader_results=grades,
        )
        return CaseOutcome(case=case, trace=trace, result=result)
