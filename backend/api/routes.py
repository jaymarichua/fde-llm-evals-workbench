"""REST API. Handlers stay thin: validation in schemas, behaviour in services and stores."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from backend.api.deps import AppState, StateDep
from backend.schemas import (
    HealthResponse,
    PromptDetail,
    PromptSummary,
    TracePage,
    TraceRecord,
    TraceSource,
    TraceStatus,
    TriageRequest,
)
from backend.storage.traces import TraceFilter
from evals.compare import compare_runs
from evals.models import Comparison, ComparisonRecord, EvalRun, EvalRunDetail

router = APIRouter(prefix="/api")


class ComparisonResponse(BaseModel):
    # True when this is the verdict recorded by the eval CLI, with the thresholds it used.
    # False when computed on request with the default thresholds.
    persisted: bool
    comparison: Comparison


@router.get("/health", response_model=HealthResponse, tags=["meta"])
async def health(state: StateDep) -> HealthResponse:
    return HealthResponse(
        status="ok",
        provider=state.provider.name,
        model=state.provider.default_model,
        default_prompt_version=state.prompts.default_version,
        prompt_versions=state.prompts.versions(),
    )


@router.get("/prompts", response_model=list[PromptSummary], tags=["prompts"])
async def list_prompts(state: StateDep) -> list[PromptSummary]:
    return state.prompts.summaries()


@router.get("/prompts/{version}", response_model=PromptDetail, tags=["prompts"])
async def get_prompt(version: str, state: StateDep) -> PromptDetail:
    return state.prompts.detail(state.prompts.get(version))


@router.post("/triage", response_model=TraceRecord, tags=["triage"])
async def triage(payload: TriageRequest, state: StateDep) -> TraceRecord:
    """Triage one request and return its trace.

    The call returns 200 whenever the request was processed, including when the model
    output was unusable. Callers branch on `status`: a `failed` trace carries
    `failure_tags` and must be routed to manual review.
    """
    return await state.pipeline.run(
        payload.input, prompt_version=payload.prompt_version, source=payload.source
    )


@router.get("/traces", response_model=TracePage, tags=["traces"])
async def list_traces(
    state: StateDep,
    source: TraceSource | None = None,
    prompt_version: str | None = None,
    trace_status: Annotated[TraceStatus | None, Query(alias="status")] = None,
    eval_run_id: str | None = None,
    failure_tag: str | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TracePage:
    filters = TraceFilter(
        source=source,
        prompt_version=prompt_version,
        status=trace_status,
        eval_run_id=eval_run_id,
        failure_tag=failure_tag,
        query=q,
    )
    return await state.traces.search(filters, limit=limit, offset=offset)


@router.get("/traces/failure-tags", response_model=list[str], tags=["traces"])
async def list_failure_tags(state: StateDep) -> list[str]:
    return await state.traces.distinct_failure_tags()


@router.get("/traces/{trace_id}", response_model=TraceRecord, tags=["traces"])
async def get_trace(trace_id: str, state: StateDep) -> TraceRecord:
    trace = await state.traces.get(trace_id)
    if trace is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Trace '{trace_id}' not found")
    return trace


@router.get("/evals/runs", response_model=list[EvalRun], tags=["evals"])
async def list_eval_runs(
    state: StateDep, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[EvalRun]:
    return await state.evals.list_runs(limit)


@router.get("/evals/runs/{run_id}", response_model=EvalRunDetail, tags=["evals"])
async def get_eval_run(run_id: str, state: StateDep) -> EvalRunDetail:
    return await _require_run(state, run_id, "Eval run")


@router.get("/evals/comparisons", response_model=list[ComparisonRecord], tags=["evals"])
async def list_comparisons(
    state: StateDep, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[ComparisonRecord]:
    return await state.evals.list_comparisons(limit)


@router.get("/evals/compare", response_model=ComparisonResponse, tags=["evals"])
async def compare(
    state: StateDep, baseline_run_id: str, candidate_run_id: str
) -> ComparisonResponse:
    """Compare two runs. Returns the CLI's recorded verdict for the pair when one exists."""
    persisted = await state.evals.find_comparison(baseline_run_id, candidate_run_id)
    if persisted is not None:
        return ComparisonResponse(persisted=True, comparison=persisted)
    baseline = await _require_run(state, baseline_run_id, "Baseline run")
    candidate = await _require_run(state, candidate_run_id, "Candidate run")
    return ComparisonResponse(persisted=False, comparison=compare_runs(baseline, candidate))


async def _require_run(
    state: AppState, run_id: str, label: Literal["Eval run", "Baseline run", "Candidate run"]
) -> EvalRunDetail:
    run = await state.evals.get_run(run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} '{run_id}' not found")
    return run
