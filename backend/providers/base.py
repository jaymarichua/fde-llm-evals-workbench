"""Provider-neutral LLM interface.

The pipeline and the judge only ever see `LLMProvider`. Adding a provider means
implementing `complete` and registering it in `backend.providers.factory`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class LLMRequest:
    system: str
    user: str
    schema_name: str
    json_schema: dict[str, Any] = field(repr=False)
    model: str | None = None


@dataclass(frozen=True)
class LLMResponse:
    text: str | None
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    cost_usd: float | None
    finish_reason: str
    refusal: str | None = None

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class ProviderError(Exception):
    """A provider call failed. `failure_tag` feeds the trace failure taxonomy."""

    failure_tag = "provider_error"

    def __init__(self, message: str, *, latency_ms: float = 0.0) -> None:
        super().__init__(message)
        self.latency_ms = latency_ms


class ProviderTimeoutError(ProviderError):
    failure_tag = "provider_timeout"


class ProviderConfigurationError(RuntimeError):
    """The provider cannot be constructed from the current settings."""


@runtime_checkable
class LLMProvider(Protocol):
    name: str
    default_model: str

    async def complete(self, request: LLMRequest) -> LLMResponse: ...

    async def aclose(self) -> None: ...
