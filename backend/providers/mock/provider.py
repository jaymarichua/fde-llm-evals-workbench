"""Offline provider. Deterministic output, token counts, latency and cost."""

from __future__ import annotations

import asyncio
import hashlib

from backend.prompts import approx_token_count
from backend.providers.base import LLMRequest, LLMResponse, ProviderError
from backend.providers.mock.triage_sim import simulate_triage
from backend.providers.pricing import MOCK_MODEL, estimate_cost
from backend.schemas import TRIAGE_SCHEMA_NAME

_BASE_LATENCY_MS = 220.0
_MS_PER_PROMPT_TOKEN = 0.08
_MS_PER_COMPLETION_TOKEN = 5.5
_JITTER_RANGE_MS = 61


def modelled_latency_ms(request: LLMRequest, prompt_tokens: int, completion_tokens: int) -> float:
    """Latency as a function of token counts plus input-seeded jitter.

    Wall-clock time of the simulator is microseconds and noisy, which would make latency
    regressions unobservable. Modelling it keeps p95 comparisons reproducible run to run.
    """
    digest = hashlib.sha256(f"{request.system}\x00{request.user}".encode()).digest()
    jitter = int.from_bytes(digest[:4], "big") % _JITTER_RANGE_MS
    latency = (
        _BASE_LATENCY_MS
        + _MS_PER_PROMPT_TOKEN * prompt_tokens
        + _MS_PER_COMPLETION_TOKEN * completion_tokens
        + jitter
    )
    return round(latency, 1)


class MockProvider:
    name = "mock"
    default_model = MOCK_MODEL

    def __init__(self, *, simulate_latency: bool = False) -> None:
        self._simulate_latency = simulate_latency

    async def complete(self, request: LLMRequest) -> LLMResponse:
        if request.schema_name != TRIAGE_SCHEMA_NAME:
            raise ProviderError(
                f"The mock provider has no simulation for schema '{request.schema_name}'"
            )
        try:
            text = simulate_triage(request.system, request.user)
        except ValueError as exc:
            raise ProviderError(str(exc)) from exc

        prompt_tokens = approx_token_count(request.system) + approx_token_count(request.user)
        completion_tokens = approx_token_count(text)
        latency_ms = modelled_latency_ms(request, prompt_tokens, completion_tokens)
        if self._simulate_latency:
            await asyncio.sleep(latency_ms / 1000)
        return LLMResponse(
            text=text,
            model=self.default_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            cost_usd=estimate_cost(self.default_model, prompt_tokens, completion_tokens),
            finish_reason="stop",
        )

    async def aclose(self) -> None:
        return None
