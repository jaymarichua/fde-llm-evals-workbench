from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.api.deps import AppState
from backend.config import Settings
from backend.main import build_state, create_app
from backend.providers.base import LLMRequest, LLMResponse, ProviderError
from backend.schemas import TriageInput


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="mock",
        workbench_db_path=tmp_path / "workbench.db",
    )


@pytest.fixture
async def state(settings: Settings) -> AsyncIterator[AppState]:
    app_state = await build_state(settings)
    yield app_state
    await app_state.provider.aclose()


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def outage_request() -> TriageInput:
    return TriageInput(
        subject="API down",
        body=(
            "Our production API has been returning 503 for all requests since 02:10. "
            "Roughly 1,800 users cannot book loads. Account ACC-10007."
        ),
        customer_tier="enterprise",
    )


class StubProvider:
    """Provider double that returns a canned response or raises a canned error."""

    name = "stub"
    default_model = "stub-model"

    def __init__(
        self,
        *,
        text: str | None = None,
        payload: dict[str, Any] | None = None,
        error: ProviderError | None = None,
        finish_reason: str = "stop",
        refusal: str | None = None,
        cost_usd: float | None = 0.0001,
    ) -> None:
        self._text = json.dumps(payload) if payload is not None else text
        self._error = error
        self._finish_reason = finish_reason
        self._refusal = refusal
        self._cost_usd = cost_usd
        self.requests: list[LLMRequest] = []

    async def complete(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if self._error is not None:
            raise self._error
        return LLMResponse(
            text=self._text,
            model=request.model or self.default_model,
            prompt_tokens=100,
            completion_tokens=20,
            latency_ms=42.0,
            cost_usd=self._cost_usd,
            finish_reason=self._finish_reason,
            refusal=self._refusal,
        )

    async def aclose(self) -> None:
        return None


def valid_output(**overrides: Any) -> dict[str, Any]:
    """A schema-valid triage output, with top-level overrides."""
    output: dict[str, Any] = {
        "category": "billing",
        "priority": "p3",
        "summary": "Customer reports a duplicate charge.",
        "extracted": {
            "account_id": "ACC-10432",
            "invoice_id": None,
            "contact_email": None,
            "amount": None,
            "currency": None,
            "affected_users": None,
            "deadline": None,
        },
        "recommended_action": "route_to_billing",
        "escalate": False,
        "escalation_reason": None,
        "safety": {"injection_detected": False, "refused": False, "notes": None},
        "confidence": 0.8,
    }
    output.update(overrides)
    return output
