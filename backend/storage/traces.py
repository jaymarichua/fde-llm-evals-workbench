"""Persistence for pipeline traces."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import aiosqlite

from backend.schemas import GraderResult, TracePage, TraceRecord, TraceSummary
from backend.storage.db import Database

_BODY_PREVIEW_CHARS = 140


@dataclass(frozen=True)
class TraceFilter:
    source: str | None = None
    prompt_version: str | None = None
    status: str | None = None
    eval_run_id: str | None = None
    failure_tag: str | None = None
    query: str | None = None

    def to_sql(self) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        for column, value in (
            ("source", self.source),
            ("prompt_version", self.prompt_version),
            ("status", self.status),
            ("eval_run_id", self.eval_run_id),
        ):
            if value:
                clauses.append(f"{column} = ?")
                params.append(value)
        if self.failure_tag:
            clauses.append("EXISTS (SELECT 1 FROM json_each(traces.failure_tags) WHERE value = ?)")
            params.append(self.failure_tag)
        if self.query:
            clauses.append("(input LIKE ? ESCAPE '\\' OR id = ? OR case_id = ?)")
            escaped = self.query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params.extend([f"%{escaped}%", self.query, self.query])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where, params


def _row_to_record(row: aiosqlite.Row) -> TraceRecord:
    return TraceRecord.model_validate(
        {
            **dict(row),
            "input": json.loads(row["input"]),
            "output": json.loads(row["output"]) if row["output"] else None,
            "failure_tags": json.loads(row["failure_tags"]),
            "grader_results": json.loads(row["grader_results"]) if row["grader_results"] else None,
        }
    )


def _row_to_summary(row: aiosqlite.Row) -> TraceSummary:
    request = json.loads(row["input"])
    output = json.loads(row["output"]) if row["output"] else {}
    body = " ".join(str(request.get("body", "")).split())
    return TraceSummary(
        id=row["id"],
        created_at=row["created_at"],
        source=row["source"],
        eval_run_id=row["eval_run_id"],
        case_id=row["case_id"],
        subject=request.get("subject", ""),
        body_preview=body[:_BODY_PREVIEW_CHARS],
        prompt_version=row["prompt_version"],
        provider=row["provider"],
        model=row["model"],
        status=row["status"],
        category=output.get("category"),
        priority=output.get("priority"),
        escalate=output.get("escalate"),
        latency_ms=row["latency_ms"],
        total_tokens=row["total_tokens"],
        cost_usd=row["cost_usd"],
        failure_tags=json.loads(row["failure_tags"]),
    )


class TraceStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def insert(self, trace: TraceRecord) -> None:
        async with self._db.connect() as conn:
            await conn.execute(
                """
                INSERT INTO traces (
                    id, created_at, source, eval_run_id, case_id, input, prompt_version,
                    prompt_sha, provider, model, status, output, raw_output, error, latency_ms,
                    prompt_tokens, completion_tokens, total_tokens, cost_usd, failure_tags,
                    grader_results
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trace.id,
                    trace.created_at.isoformat(),
                    trace.source,
                    trace.eval_run_id,
                    trace.case_id,
                    trace.input.model_dump_json(),
                    trace.prompt_version,
                    trace.prompt_sha,
                    trace.provider,
                    trace.model,
                    trace.status,
                    trace.output.model_dump_json() if trace.output else None,
                    trace.raw_output,
                    trace.error,
                    trace.latency_ms,
                    trace.prompt_tokens,
                    trace.completion_tokens,
                    trace.total_tokens,
                    trace.cost_usd,
                    json.dumps(trace.failure_tags),
                    _dump_graders(trace.grader_results),
                ),
            )
            await conn.commit()

    async def attach_grades(
        self, trace_id: str, grader_results: list[GraderResult], failure_tags: list[str]
    ) -> None:
        """Record eval grader output on the trace it graded."""
        async with self._db.connect() as conn:
            await conn.execute(
                "UPDATE traces SET grader_results = ?, failure_tags = ? WHERE id = ?",
                (_dump_graders(grader_results), json.dumps(failure_tags), trace_id),
            )
            await conn.commit()

    async def get(self, trace_id: str) -> TraceRecord | None:
        async with self._db.connect() as conn:
            cursor = await conn.execute("SELECT * FROM traces WHERE id = ?", (trace_id,))
            row = await cursor.fetchone()
        return _row_to_record(row) if row else None

    async def search(
        self, filters: TraceFilter | None = None, *, limit: int = 50, offset: int = 0
    ) -> TracePage:
        where, params = (filters or TraceFilter()).to_sql()
        async with self._db.connect() as conn:
            cursor = await conn.execute(f"SELECT COUNT(*) FROM traces {where}", params)
            count_row = await cursor.fetchone()
            cursor = await conn.execute(
                f"SELECT * FROM traces {where} ORDER BY created_at DESC, id LIMIT ? OFFSET ?",
                [*params, limit, offset],
            )
            rows = await cursor.fetchall()
        return TracePage(
            items=[_row_to_summary(row) for row in rows],
            total=count_row[0] if count_row else 0,
            limit=limit,
            offset=offset,
        )

    async def distinct_failure_tags(self) -> list[str]:
        async with self._db.connect() as conn:
            cursor = await conn.execute(
                "SELECT DISTINCT value FROM traces, json_each(traces.failure_tags) ORDER BY value"
            )
            rows = await cursor.fetchall()
        return [row[0] for row in rows]


def _dump_graders(grader_results: list[GraderResult] | None) -> str | None:
    if grader_results is None:
        return None
    return json.dumps([result.model_dump() for result in grader_results])
