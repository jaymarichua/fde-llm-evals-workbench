"""Application state shared by the routers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, cast

from fastapi import Depends, Request

from backend.config import Settings
from backend.prompts import PromptRegistry
from backend.providers.base import LLMProvider
from backend.services.triage import TriagePipeline
from backend.storage.db import Database
from backend.storage.traces import TraceStore
from evals.store import EvalStore


@dataclass(frozen=True)
class AppState:
    settings: Settings
    database: Database
    provider: LLMProvider
    prompts: PromptRegistry
    traces: TraceStore
    evals: EvalStore
    pipeline: TriagePipeline


def get_state(request: Request) -> AppState:
    return cast(AppState, request.app.state.workbench)


StateDep = Annotated[AppState, Depends(get_state)]
