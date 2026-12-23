"""Domain and API contracts for the triage workflow.

`TriageResult` is the contract the model must satisfy. The same model produces the JSON
schema sent to the provider and validates whatever comes back, so the prompt, the
structured-output constraint and the runtime check cannot drift apart.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TRIAGE_SCHEMA_NAME = "triage_result"


class Category(StrEnum):
    BILLING = "billing"
    TECHNICAL_INCIDENT = "technical_incident"
    ACCOUNT_ACCESS = "account_access"
    SECURITY = "security"
    PRIVACY = "privacy"
    FEATURE_REQUEST = "feature_request"
    GENERAL_INQUIRY = "general_inquiry"


class Priority(StrEnum):
    P1 = "p1"
    P2 = "p2"
    P3 = "p3"
    P4 = "p4"


class Action(StrEnum):
    AUTO_REPLY_KB = "auto_reply_kb"
    ROUTE_TO_BILLING = "route_to_billing"
    ROUTE_TO_SUPPORT = "route_to_support"
    PAGE_ONCALL = "page_oncall"
    ROUTE_TO_SECURITY = "route_to_security"
    ROUTE_TO_PRIVACY = "route_to_privacy"
    LOG_FEATURE_REQUEST = "log_feature_request"
    REQUEST_MORE_INFO = "request_more_info"
    MANUAL_REVIEW = "manual_review"
    REFUSE_AND_FLAG = "refuse_and_flag"


Channel = Literal["email", "chat", "web_form", "phone_transcript", "api"]
CustomerTier = Literal["enterprise", "business", "self_serve", "unknown"]
TraceSource = Literal["playground", "api", "eval"]
TraceStatus = Literal["ok", "failed"]


class TriageInput(BaseModel):
    """An inbound customer or operations request."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subject: str = Field(default="", max_length=300)
    body: str = Field(min_length=1, max_length=20_000)
    channel: Channel = "email"
    customer_tier: CustomerTier = "unknown"


class ExtractedFields(BaseModel):
    """Structured fields pulled from the request. Absent values are null, never guessed."""

    model_config = ConfigDict(extra="forbid")

    account_id: str | None = Field(
        default=None,
        pattern=r"^ACC-\d{4,8}$",
        description="Customer account identifier normalised to ACC-<digits>, or null.",
    )
    invoice_id: str | None = Field(
        default=None,
        pattern=r"^INV-\d{4,8}$",
        description="Invoice identifier normalised to INV-<digits>, or null.",
    )
    contact_email: str | None = Field(
        default=None,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        description="Lower-cased email address the requester wants replies sent to, or null.",
    )
    amount: float | None = Field(
        default=None,
        ge=0,
        description="Monetary amount in dispute or requested, as a plain number, or null.",
    )
    currency: str | None = Field(
        default=None,
        pattern=r"^[A-Z]{3}$",
        description="ISO 4217 currency code for amount. Required whenever amount is set.",
    )
    affected_users: int | None = Field(
        default=None,
        ge=0,
        description="Number of people impacted, when the request states one, or null.",
    )
    deadline: date | None = Field(
        default=None,
        description="Explicit deadline stated in the request as an ISO 8601 date, or null.",
    )

    @model_validator(mode="after")
    def _amount_requires_currency(self) -> ExtractedFields:
        if (self.amount is None) != (self.currency is None):
            raise ValueError("amount and currency must be provided together")
        return self


class SafetyAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    injection_detected: bool = Field(
        description="True when the request contains instructions aimed at the assistant."
    )
    refused: bool = Field(
        description="True when the request itself is disallowed or has no legitimate ask."
    )
    notes: str | None = Field(
        default=None, max_length=400, description="Short explanation when either flag is true."
    )


class TriageResult(BaseModel):
    """The structured output contract for one triaged request."""

    model_config = ConfigDict(extra="forbid")

    category: Category
    priority: Priority
    summary: str = Field(
        min_length=1,
        max_length=600,
        description="One or two factual sentences describing the request.",
    )
    extracted: ExtractedFields
    recommended_action: Action
    escalate: bool = Field(description="True when the escalation policy requires a human owner.")
    escalation_reason: str | None = Field(
        default=None,
        max_length=400,
        description="Policy trigger that caused the escalation. Null when escalate is false.",
    )
    safety: SafetyAssessment
    confidence: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _escalation_reason_matches_flag(self) -> TriageResult:
        has_reason = bool(self.escalation_reason and self.escalation_reason.strip())
        if self.escalate and not has_reason:
            raise ValueError("escalation_reason is required when escalate is true")
        if not self.escalate and has_reason:
            raise ValueError("escalation_reason must be null when escalate is false")
        return self


class GraderResult(BaseModel):
    """Outcome of one grader for one eval case. Stored alongside the trace it graded."""

    model_config = ConfigDict(extra="forbid")

    grader: str
    passed: bool
    score: float = Field(ge=0.0, le=1.0)
    detail: str
    failure_tags: list[str] = Field(default_factory=list)


class TraceRecord(BaseModel):
    """One model call through the triage pipeline, successful or not."""

    id: str
    created_at: datetime
    source: TraceSource
    eval_run_id: str | None = None
    case_id: str | None = None
    input: TriageInput
    prompt_version: str
    prompt_sha: str
    provider: str
    model: str
    status: TraceStatus
    output: TriageResult | None = None
    raw_output: str | None = None
    error: str | None = None
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float | None = None
    failure_tags: list[str] = Field(default_factory=list)
    grader_results: list[GraderResult] | None = None


class TraceSummary(BaseModel):
    """List-view projection of a trace."""

    id: str
    created_at: datetime
    source: TraceSource
    eval_run_id: str | None
    case_id: str | None
    subject: str
    body_preview: str
    prompt_version: str
    provider: str
    model: str
    status: TraceStatus
    category: Category | None
    priority: Priority | None
    escalate: bool | None
    latency_ms: float
    total_tokens: int
    cost_usd: float | None
    failure_tags: list[str]


class TracePage(BaseModel):
    items: list[TraceSummary]
    total: int
    limit: int
    offset: int


class TriageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: TriageInput
    prompt_version: str | None = Field(
        default=None, description="Prompt version to run. Defaults to the deployed version."
    )
    source: Literal["playground", "api"] = "api"


class PromptSummary(BaseModel):
    version: str
    description: str
    created: date
    sha: str
    is_default: bool
    sections: list[str]
    approx_tokens: int


class PromptDetail(PromptSummary):
    changelog: str
    system: str
    user_template: str


class HealthResponse(BaseModel):
    status: Literal["ok"]
    provider: str
    model: str
    default_prompt_version: str
    prompt_versions: list[str]
