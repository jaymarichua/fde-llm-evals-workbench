"""Persistence for eval runs and gate verdicts, in the same SQLite file as the traces."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import aiosqlite

from backend.storage.db import Database
from evals.models import (
    CaseResult,
    Comparison,
    ComparisonRecord,
    EvalRun,
    EvalRunDetail,
    RunSummary,
)


def _row_to_run(row: aiosqlite.Row) -> EvalRun:
    return EvalRun(
        id=row["id"],
        created_at=row["created_at"],
        dataset_name=row["dataset_name"],
        dataset_sha=row["dataset_sha"],
        prompt_version=row["prompt_version"],
        prompt_sha=row["prompt_sha"],
        provider=row["provider"],
        model=row["model"],
        judge=row["judge"],
        git_sha=row["git_sha"],
        summary=RunSummary.model_validate_json(row["summary"]),
    )


def _row_to_case(row: aiosqlite.Row) -> CaseResult:
    return CaseResult(
        case_id=row["case_id"],
        category=row["category"],
        description=row["description"],
        passed=bool(row["passed"]),
        trace_id=row["trace_id"],
        latency_ms=row["latency_ms"],
        cost_usd=row["cost_usd"],
        failure_tags=json.loads(row["failure_tags"]),
        grader_results=json.loads(row["grader_results"]),
    )


class EvalStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def save_run(self, run: EvalRunDetail) -> None:
        async with self._db.connect() as conn:
            await conn.execute(
                """
                INSERT INTO eval_runs (
                    id, created_at, dataset_name, dataset_sha, prompt_version, prompt_sha,
                    provider, model, judge, git_sha, total_cases, passed_cases, pass_rate, summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.id,
                    run.created_at.isoformat(),
                    run.dataset_name,
                    run.dataset_sha,
                    run.prompt_version,
                    run.prompt_sha,
                    run.provider,
                    run.model,
                    run.judge,
                    run.git_sha,
                    run.summary.total_cases,
                    run.summary.passed_cases,
                    run.summary.pass_rate,
                    run.summary.model_dump_json(),
                ),
            )
            await conn.executemany(
                """
                INSERT INTO eval_case_results (
                    run_id, case_id, category, description, passed, trace_id, latency_ms,
                    cost_usd, failure_tags, grader_results
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        run.id,
                        case.case_id,
                        case.category,
                        case.description,
                        int(case.passed),
                        case.trace_id,
                        case.latency_ms,
                        case.cost_usd,
                        json.dumps(case.failure_tags),
                        json.dumps([grade.model_dump() for grade in case.grader_results]),
                    )
                    for case in run.cases
                ],
            )
            await conn.commit()

    async def list_runs(self, limit: int = 50) -> list[EvalRun]:
        async with self._db.connect() as conn:
            cursor = await conn.execute(
                "SELECT * FROM eval_runs ORDER BY created_at DESC, id LIMIT ?", (limit,)
            )
            rows = await cursor.fetchall()
        return [_row_to_run(row) for row in rows]

    async def get_run(self, run_id: str) -> EvalRunDetail | None:
        async with self._db.connect() as conn:
            cursor = await conn.execute("SELECT * FROM eval_runs WHERE id = ?", (run_id,))
            row = await cursor.fetchone()
            if row is None:
                return None
            cursor = await conn.execute(
                "SELECT * FROM eval_case_results WHERE run_id = ? ORDER BY rowid", (run_id,)
            )
            case_rows = await cursor.fetchall()
        run = _row_to_run(row)
        return EvalRunDetail(**run.model_dump(), cases=[_row_to_case(r) for r in case_rows])

    async def save_comparison(self, comparison: Comparison) -> ComparisonRecord:
        record = ComparisonRecord(
            id=uuid.uuid4().hex,
            created_at=datetime.now(UTC),
            baseline_run_id=comparison.baseline.id,
            candidate_run_id=comparison.candidate.id,
            baseline_prompt_version=comparison.baseline.prompt_version,
            candidate_prompt_version=comparison.candidate.prompt_version,
            passed=comparison.passed,
        )
        async with self._db.connect() as conn:
            await conn.execute(
                """
                INSERT INTO eval_comparisons (
                    id, created_at, baseline_run_id, candidate_run_id, passed, comparison
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.created_at.isoformat(),
                    record.baseline_run_id,
                    record.candidate_run_id,
                    int(record.passed),
                    comparison.model_dump_json(),
                ),
            )
            await conn.commit()
        return record

    async def list_comparisons(self, limit: int = 50) -> list[ComparisonRecord]:
        async with self._db.connect() as conn:
            cursor = await conn.execute(
                """
                SELECT c.id, c.created_at, c.baseline_run_id, c.candidate_run_id, c.passed,
                       b.prompt_version AS baseline_prompt_version,
                       k.prompt_version AS candidate_prompt_version
                FROM eval_comparisons AS c
                JOIN eval_runs AS b ON b.id = c.baseline_run_id
                JOIN eval_runs AS k ON k.id = c.candidate_run_id
                ORDER BY c.created_at DESC, c.id
                LIMIT ?
                """,
                (limit,),
            )
            rows = await cursor.fetchall()
        return [ComparisonRecord(**{**dict(row), "passed": bool(row["passed"])}) for row in rows]

    async def find_comparison(
        self, baseline_run_id: str, candidate_run_id: str
    ) -> Comparison | None:
        """Return the most recent persisted verdict for this pair of runs, if any."""
        async with self._db.connect() as conn:
            cursor = await conn.execute(
                """
                SELECT comparison FROM eval_comparisons
                WHERE baseline_run_id = ? AND candidate_run_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (baseline_run_id, candidate_run_id),
            )
            row = await cursor.fetchone()
        return Comparison.model_validate_json(row["comparison"]) if row else None
