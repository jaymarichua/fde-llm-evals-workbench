"""OpenAI provider: Chat Completions with strict structured outputs."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

import openai
from openai import AsyncOpenAI

from backend.providers.base import (
    LLMRequest,
    LLMResponse,
    ProviderConfigurationError,
    ProviderError,
    ProviderTimeoutError,
)
from backend.providers.pricing import ModelPricing, estimate_cost

if TYPE_CHECKING:
    import httpx2

# Keywords that strict structured outputs may reject. They are removed from the schema
# sent to the API and enforced afterwards by Pydantic validation in the pipeline.
_UNSUPPORTED_KEYWORDS = frozenset(
    {
        "default",
        "exclusiveMaximum",
        "exclusiveMinimum",
        "format",
        "maxItems",
        "maxLength",
        "maximum",
        "minItems",
        "minLength",
        "minimum",
        "multipleOf",
        "pattern",
        "title",
    }
)


def to_strict_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Rewrite a Pydantic JSON schema into the subset strict structured outputs accept.

    Every object gets `additionalProperties: false` and lists all of its properties as
    required; optional fields stay expressible because they are typed as nullable.
    """

    def visit(node: Any, *, is_property_map: bool = False) -> Any:
        if isinstance(node, list):
            return [visit(item) for item in node]
        if not isinstance(node, dict):
            return node
        if is_property_map:
            return {name: visit(subschema) for name, subschema in node.items()}
        cleaned = {
            key: visit(value, is_property_map=key in ("properties", "$defs"))
            for key, value in node.items()
            if key not in _UNSUPPORTED_KEYWORDS
        }
        if cleaned.get("type") == "object" and "properties" in cleaned:
            cleaned["additionalProperties"] = False
            cleaned["required"] = list(cleaned["properties"])
        return cleaned

    strict = visit(schema)
    assert isinstance(strict, dict)
    return strict


class OpenAIProvider:
    name = "openai"

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        base_url: str | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        temperature: float | None = 0.0,
        max_output_tokens: int = 800,
        pricing_override: ModelPricing | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ProviderConfigurationError(
                "LLM_PROVIDER=openai requires OPENAI_API_KEY. "
                "Set it, or use LLM_PROVIDER=mock to run without credentials."
            )
        self.default_model = model
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens
        self._pricing_override = pricing_override
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout_seconds,
            max_retries=max_retries,
            http_client=http_client,
        )

    async def complete(self, request: LLMRequest) -> LLMResponse:
        model = request.model or self.default_model
        started = time.perf_counter()
        try:
            completion = await self._client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": request.system},
                    {"role": "user", "content": request.user},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": request.schema_name,
                        "schema": to_strict_json_schema(request.json_schema),
                        "strict": True,
                    },
                },
                max_completion_tokens=self._max_output_tokens,
                temperature=self._temperature if self._temperature is not None else openai.omit,
            )
        except openai.APITimeoutError as exc:
            raise ProviderTimeoutError(
                f"OpenAI request timed out: {exc}", latency_ms=_elapsed_ms(started)
            ) from exc
        except openai.APIError as exc:
            raise ProviderError(
                f"OpenAI request failed: {exc}", latency_ms=_elapsed_ms(started)
            ) from exc
        latency_ms = _elapsed_ms(started)

        if not completion.choices:
            raise ProviderError("OpenAI returned no choices", latency_ms=latency_ms)
        choice = completion.choices[0]
        usage = completion.usage
        prompt_tokens = usage.prompt_tokens if usage else 0
        completion_tokens = usage.completion_tokens if usage else 0
        return LLMResponse(
            text=choice.message.content,
            model=completion.model or model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            # Priced by the requested model name: the API echoes dated snapshot names.
            cost_usd=estimate_cost(model, prompt_tokens, completion_tokens, self._pricing_override),
            finish_reason=choice.finish_reason or "unknown",
            refusal=choice.message.refusal,
        )

    async def aclose(self) -> None:
        await self._client.close()


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)
