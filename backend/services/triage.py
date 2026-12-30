"""The triage pipeline: render prompt, call the provider, validate, tag failures, trace."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

from pydantic import ValidationError

from backend.prompts import PromptRegistry
from backend.providers.base import LLMProvider, LLMRequest, ProviderError
from backend.schemas import (
    TRIAGE_SCHEMA_NAME,
    TraceRecord,
    TraceSource,
    TriageInput,
    TriageResult,
)
from backend.storage.traces import TraceStore

_TRIAGE_JSON_SCHEMA = TriageResult.model_json_schema()
_MAX_REPORTED_ERRORS = 5


def _describe_validation_error(exc: ValidationError) -> str:
    problems = [
        f"{'.'.join(str(part) for part in error['loc']) or '<root>'}: {error['msg']}"
        for error in exc.errors()[:_MAX_REPORTED_ERRORS]
    ]
    remaining = exc.error_count() - len(problems)
    suffix = f" (+{remaining} more)" if remaining > 0 else ""
    return "; ".join(problems) + suffix


class TriagePipeline:
    """Runs one request end to end. Every call produces exactly one persisted trace."""

    def __init__(
        self, *, provider: LLMProvider, prompts: PromptRegistry, traces: TraceStore
    ) -> None:
        self.provider = provider
        self.prompts = prompts
        self._traces = traces

    async def run(
        self,
        request: TriageInput,
        *,
        prompt_version: str | None = None,
        source: TraceSource = "api",
        eval_run_id: str | None = None,
        case_id: str | None = None,
    ) -> TraceRecord:
        prompt = self.prompts.get(prompt_version)
        llm_request = LLMRequest(
            system=prompt.system,
            user=prompt.render_user(request),
            schema_name=TRIAGE_SCHEMA_NAME,
            json_schema=_TRIAGE_JSON_SCHEMA,
        )

        output: TriageResult | None = None
        raw_output: str | None = None
        error: str | None = None
        failure_tags: list[str] = []
        model = self.provider.default_model
        latency_ms = 0.0
        prompt_tokens = completion_tokens = 0
        cost_usd: float | None = None

        try:
            response = await self.provider.complete(llm_request)
        except ProviderError as exc:
            failure_tags.append(exc.failure_tag)
            error = str(exc)
            latency_ms = exc.latency_ms
        else:
            model = response.model
            latency_ms = response.latency_ms
            prompt_tokens = response.prompt_tokens
            completion_tokens = response.completion_tokens
            cost_usd = response.cost_usd
            raw_output = response.text
            if response.refusal:
                failure_tags.append("model_refusal")
                error = f"Model refused: {response.refusal}"
            else:
                if response.finish_reason == "length":
                    failure_tags.append("truncated_output")
                output, parse_tag, error = self._parse(raw_output)
                if parse_tag:
                    failure_tags.append(parse_tag)

        trace = TraceRecord(
            id=uuid.uuid4().hex,
            created_at=datetime.now(UTC),
            source=source,
            eval_run_id=eval_run_id,
            case_id=case_id,
            input=request,
            prompt_version=prompt.version,
            prompt_sha=prompt.sha,
            provider=self.provider.name,
            model=model,
            status="ok" if output is not None else "failed",
            output=output,
            raw_output=raw_output,
            error=error,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            cost_usd=cost_usd,
            failure_tags=failure_tags,
        )
        await self._traces.insert(trace)
        return trace

    @staticmethod
    def _parse(raw_output: str | None) -> tuple[TriageResult | None, str | None, str | None]:
        """Return (validated output, failure tag, error message)."""
        if not raw_output:
            return None, "invalid_json", "Model returned an empty response"
        try:
            payload = json.loads(raw_output)
        except json.JSONDecodeError as exc:
            return None, "invalid_json", f"Response is not valid JSON: {exc.msg}"
        try:
            return TriageResult.model_validate(payload), None, None
        except ValidationError as exc:
            return None, "schema_violation", _describe_validation_error(exc)
