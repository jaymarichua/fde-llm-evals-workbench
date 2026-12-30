"""Token cost estimation.

Costs are estimates for comparing prompt and model variants, not billing records. The
built-in table holds list prices for a few models at the time of writing and will go
stale; set OPENAI_INPUT_COST_PER_1M and OPENAI_OUTPUT_COST_PER_1M to pin the rates for
whichever model is deployed. A model with no known rate reports a null cost instead of
a made-up number.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MOCK_MODEL = "mock-triage-1"
_DATED_SNAPSHOT_RE = re.compile(r"-\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class ModelPricing:
    input_per_1m: float
    output_per_1m: float

    def cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        total = prompt_tokens * self.input_per_1m + completion_tokens * self.output_per_1m
        return round(total / 1_000_000, 8)


# USD per million tokens. The mock rate is synthetic: it exists so that cost budgets and
# cost regressions are exercised without an API key.
PRICE_TABLE: dict[str, ModelPricing] = {
    MOCK_MODEL: ModelPricing(0.40, 1.60),
    "gpt-4.1": ModelPricing(2.00, 8.00),
    "gpt-4.1-mini": ModelPricing(0.40, 1.60),
    "gpt-4.1-nano": ModelPricing(0.10, 0.40),
    "gpt-4o": ModelPricing(2.50, 10.00),
    "gpt-4o-mini": ModelPricing(0.15, 0.60),
}


def resolve_pricing(model: str, override: ModelPricing | None = None) -> ModelPricing | None:
    """Find rates for a model. A dated snapshot resolves to the rates of its base model."""
    if override is not None:
        return override
    return PRICE_TABLE.get(_DATED_SNAPSHOT_RE.sub("", model))


def estimate_cost(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    override: ModelPricing | None = None,
) -> float | None:
    pricing = resolve_pricing(model, override)
    if pricing is None:
        return None
    return pricing.cost(prompt_tokens, completion_tokens)
