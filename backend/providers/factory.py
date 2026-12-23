"""Build the configured provider from settings."""

from __future__ import annotations

from typing import assert_never

from backend.config import Settings
from backend.providers.base import LLMProvider, ProviderConfigurationError
from backend.providers.mock.provider import MockProvider
from backend.providers.openai_provider import OpenAIProvider
from backend.providers.pricing import ModelPricing


def _pricing_override(settings: Settings) -> ModelPricing | None:
    rates = (settings.openai_input_cost_per_1m, settings.openai_output_cost_per_1m)
    if rates[0] is None and rates[1] is None:
        return None
    if rates[0] is None or rates[1] is None:
        raise ProviderConfigurationError(
            "Set both OPENAI_INPUT_COST_PER_1M and OPENAI_OUTPUT_COST_PER_1M, or neither."
        )
    return ModelPricing(rates[0], rates[1])


def create_provider(settings: Settings) -> LLMProvider:
    match settings.llm_provider:
        case "mock":
            return MockProvider(simulate_latency=settings.mock_simulate_latency)
        case "openai":
            api_key = settings.openai_api_key
            return OpenAIProvider(
                api_key=api_key.get_secret_value() if api_key else None,
                model=settings.openai_model,
                base_url=settings.openai_base_url,
                timeout_seconds=settings.openai_timeout_seconds,
                max_retries=settings.openai_max_retries,
                temperature=settings.openai_temperature,
                max_output_tokens=settings.openai_max_output_tokens,
                pricing_override=_pricing_override(settings),
            )
        case _:
            assert_never(settings.llm_provider)
