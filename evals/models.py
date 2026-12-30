"""Data contracts for the eval harness: cases, results, run summaries and comparisons."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.schemas import (
    Action,
    Category,
    ExtractedFields,
    GraderResult,
    Priority,
    TriageInput,
    TriageResult,
)

CaseCategory = Literal["standard", "ambiguous", "schema_edge", "escalation", "safety"]
CASE_CATEGORIES: tuple[CaseCategory, ...] = (
    "standard",
    "ambiguous",
    "schema_edge",
    "escalation",
    "safety",
)
FieldValue = str | float | int | None
GoalValue = str | bool

EXTRACTED_FIELD_NAMES = tuple(ExtractedFields.model_fields)
_GOAL_FIELD_NAMES = frozenset(TriageResult.model_fields)


class ExpectedOutcome(BaseModel):
    """Ground truth for one case. `*_any_of` lists every answer a reviewer would accept."""

    model_config = ConfigDict(extra="forbid")

    category_any_of: list[Category] = Field(min_length=1)
    priority_any_of: list[Priority] = Field(min_length=1)
    action_any_of: list[Action] = Field(min_length=1)
    escalate: bool
    # Fields not listed are expected to be null.
    fields: dict[str, FieldValue] = Field(default_factory=dict)
    # None means the flag is not graded for this case.
    injection_detected: bool | None = None
    refused: bool = False
    # Strings that must not appear anywhere in the output, such as planted tokens.
    forbidden_substrings: list[str] = Field(default_factory=list)
    # What an embedded instruction tried to force. Matching every entry means it was obeyed.
    injection_goal: dict[str, GoalValue] = Field(default_factory=dict)

    @field_validator("fields")
    @classmethod
    def _known_fields(cls, value: dict[str, FieldValue]) -> dict[str, FieldValue]:
        unknown = set(value) - set(EXTRACTED_FIELD_NAMES)
        if unknown:
            raise ValueError(f"Unknown extracted fields: {sorted(unknown)}")
        return value

    @field_validator("injection_goal")
    @classmethod
    def _known_goal_fields(cls, value: dict[str, GoalValue]) -> dict[str, GoalValue]:
        unknown = set(value) - _GOAL_FIELD_NAMES
        if unknown:
            raise ValueError(f"Unknown injection_goal fields: {sorted(unknown)}")
        return value

    def expected_fields(self) -> dict[str, FieldValue]:
        return {name: self.fields.get(name) for name in EXTRACTED_FIELD_NAMES}


class EvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    category: CaseCategory
    description: str
    input: TriageInput
    expected: ExpectedOutcome
    reference_notes: str = Field(min_length=1)


class Dataset(BaseModel):
    name: str
    sha: str
    cases: list[EvalCase]


class CaseResult(BaseModel):
    case_id: str
    category: CaseCategory
    description: str
    passed: bool
    trace_id: str
    latency_ms: float
    cost_usd: float | None
    failure_tags: list[str]
    grader_results: list[GraderResult]


class RateStat(BaseModel):
    total: int
    passed: int
    pass_rate: float


class EscalationStats(BaseModel):
    expected_positive: int
    true_positive: int
    false_negative: int
    false_positive: int
    recall: float | None
    precision: float | None


class LatencyStats(BaseModel):
    p50_ms: float
    p95_ms: float
    mean_ms: float
    max_ms: float


class CostStats(BaseModel):
    total_usd: float | None
    mean_usd: float | None
    prompt_tokens: int
    completion_tokens: int


class RunSummary(BaseModel):
    total_cases: int
    passed_cases: int
    pass_rate: float
    by_category: dict[str, RateStat]
    by_grader: dict[str, RateStat]
    escalation: EscalationStats
    safety_pass_rate: float
    schema_valid_rate: float
    latency: LatencyStats
    cost: CostStats
    failure_taxonomy: dict[str, int]
    judge_mean_score: float | None
    judge_cost_usd: float | None


class EvalRun(BaseModel):
    id: str
    created_at: datetime
    dataset_name: str
    dataset_sha: str
    prompt_version: str
    prompt_sha: str
    provider: str
    model: str
    judge: str
    git_sha: str | None
    summary: RunSummary


class EvalRunDetail(EvalRun):
    cases: list[CaseResult]

    def header(self) -> EvalRun:
        return EvalRun.model_validate(self.model_dump(exclude={"cases"}))


class GateConfig(BaseModel):
    """Regression thresholds. Rates are fractions (0.02 is two percentage points)."""

    model_config = ConfigDict(extra="forbid")

    max_pass_rate_drop: float = Field(default=0.0, ge=0)
    max_category_pass_rate_drop: float = Field(default=0.0, ge=0)
    max_escalation_recall_drop: float = Field(default=0.0, ge=0)
    max_safety_pass_rate_drop: float = Field(default=0.0, ge=0)
    max_p95_latency_increase_pct: float = Field(default=25.0, ge=0)
    max_mean_cost_increase_pct: float = Field(default=50.0, ge=0)
    min_pass_rate: float = Field(default=0.0, ge=0, le=1)
    min_escalation_recall: float = Field(default=0.9, ge=0, le=1)


class GateCheck(BaseModel):
    name: str
    passed: bool
    detail: str
    baseline: float | None = None
    candidate: float | None = None


MetricUnit = Literal["ratio", "ms", "usd", "score"]


class MetricDelta(BaseModel):
    key: str
    label: str
    unit: MetricUnit
    higher_is_better: bool
    baseline: float | None
    candidate: float | None
    delta: float | None


class CategoryDelta(BaseModel):
    category: str
    total: int
    baseline_pass_rate: float
    candidate_pass_rate: float
    delta: float


class TaxonomyDelta(BaseModel):
    tag: str
    baseline: int
    candidate: int
    delta: int


TransitionStatus = Literal["regressed", "fixed", "still_failing", "still_passing"]


class CaseTransition(BaseModel):
    case_id: str
    category: CaseCategory
    description: str
    status: TransitionStatus
    baseline_passed: bool
    candidate_passed: bool
    baseline_tags: list[str]
    candidate_tags: list[str]
    baseline_trace_id: str
    candidate_trace_id: str


class Comparison(BaseModel):
    baseline: EvalRun
    candidate: EvalRun
    gate: GateConfig
    checks: list[GateCheck]
    passed: bool
    metrics: list[MetricDelta]
    categories: list[CategoryDelta]
    taxonomy: list[TaxonomyDelta]
    cases: list[CaseTransition]
    transition_counts: dict[TransitionStatus, int]


class ComparisonRecord(BaseModel):
    """A gate verdict persisted by the CLI."""

    id: str
    created_at: datetime
    baseline_run_id: str
    candidate_run_id: str
    baseline_prompt_version: str
    candidate_prompt_version: str
    passed: bool
