"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api.deps import AppState
from backend.api.routes import router
from backend.config import Settings, get_settings
from backend.prompts import PromptRegistry, UnknownPromptVersionError
from backend.providers.factory import create_provider
from backend.services.triage import TriagePipeline
from backend.storage.db import Database
from backend.storage.traces import TraceStore
from evals.store import EvalStore

logger = logging.getLogger("workbench")


async def build_state(settings: Settings) -> AppState:
    database = Database(settings.workbench_db_path)
    await database.init()
    prompts = PromptRegistry.load(settings.default_prompt_version)
    provider = create_provider(settings)
    traces = TraceStore(database)
    return AppState(
        settings=settings,
        database=database,
        provider=provider,
        prompts=prompts,
        traces=traces,
        evals=EvalStore(database),
        pipeline=TriagePipeline(provider=provider, prompts=prompts, traces=traces),
    )


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built single-page app, falling back to index.html for client routes."""
    index = dist / "index.html"
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(dist.resolve()):
            return FileResponse(candidate)
        return FileResponse(index)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level.upper())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        state = await build_state(settings)
        app.state.workbench = state
        logger.info(
            "Workbench ready: provider=%s model=%s prompt=%s db=%s",
            state.provider.name,
            state.provider.default_model,
            state.prompts.default_version,
            state.database.path,
        )
        try:
            yield
        finally:
            await state.provider.aclose()

    app = FastAPI(
        title="LLM Evals Workbench",
        summary="Operational triage and structured extraction with traces and eval runs.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(UnknownPromptVersionError)
    async def unknown_prompt(_: Request, exc: UnknownPromptVersionError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=status.HTTP_404_NOT_FOUND)

    app.include_router(router)

    dist = settings.frontend_dist
    if dist is not None and (dist / "index.html").is_file():
        _mount_frontend(app, dist)
    return app
