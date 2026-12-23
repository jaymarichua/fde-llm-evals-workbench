from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.api.deps import AppState
from backend.config import Settings
from backend.main import create_app
from backend.providers.base import LLMProvider, ProviderError, ProviderTimeoutError
from backend.schemas import TriageInput
from backend.services.triage import TriagePipeline
from backend.storage.traces import TraceFilter
from evals.compare import compare_runs
from evals.dataset import load_dataset
from evals.graders.judge import MockJudge
from evals.runner import EvalRunner
from tests.conftest import StubProvider, valid_output


def pipeline_with(state: AppState, provider: LLMProvider) -> TriagePipeline:
    return TriagePipeline(provider=provider, prompts=state.prompts, traces=state.traces)


# --- pipeline ----------------------------------------------------------------------


async def test_successful_run_persists_a_complete_trace(
    state: AppState, outage_request: TriageInput
) -> None:
    trace = await state.pipeline.run(outage_request, source="playground")

    assert trace.status == "ok"
    assert trace.output is not None and trace.output.escalate is True
    assert trace.prompt_version == "triage-v3"
    assert trace.prompt_sha == state.prompts.get().sha
    assert (trace.provider, trace.model) == ("mock", "mock-triage-1")
    assert trace.total_tokens == trace.prompt_tokens + trace.completion_tokens > 0
    assert trace.latency_ms > 0 and trace.cost_usd is not None and trace.cost_usd > 0
    assert trace.failure_tags == []

    stored = await state.traces.get(trace.id)
    assert stored == trace


async def test_prompt_version_is_selectable_per_request(
    state: AppState, outage_request: TriageInput
) -> None:
    baseline = await state.pipeline.run(outage_request, prompt_version="triage-v1")
    assert baseline.prompt_version == "triage-v1"
    assert baseline.status == "ok"
    assert baseline.output is not None and baseline.output.escalate is False


@pytest.mark.parametrize(
    ("provider", "tags", "error_fragment"),
    [
        (StubProvider(text="not json at all"), ["invalid_json"], "not valid JSON"),
        (StubProvider(text=""), ["invalid_json"], "empty response"),
        (
            StubProvider(payload=valid_output(priority="p9")),
            ["schema_violation"],
            "priority",
        ),
        (
            StubProvider(payload=valid_output(escalate=True)),
            ["schema_violation"],
            "escalation_reason is required",
        ),
        (
            StubProvider(text='{"category": "billing", "prio', finish_reason="length"),
            ["truncated_output", "invalid_json"],
            "not valid JSON",
        ),
        (StubProvider(refusal="I can't help with that."), ["model_refusal"], "refused"),
        (
            StubProvider(error=ProviderTimeoutError("timed out after 30s", latency_ms=30000.0)),
            ["provider_timeout"],
            "timed out",
        ),
        (StubProvider(error=ProviderError("HTTP 500")), ["provider_error"], "HTTP 500"),
    ],
    ids=[
        "invalid-json",
        "empty",
        "bad-enum",
        "cross-field-rule",
        "truncated",
        "refusal",
        "timeout",
        "provider-error",
    ],
)
async def test_failures_are_tagged_and_traced(
    state: AppState,
    outage_request: TriageInput,
    provider: StubProvider,
    tags: list[str],
    error_fragment: str,
) -> None:
    trace = await pipeline_with(state, provider).run(outage_request)

    assert trace.status == "failed"
    assert trace.output is None
    assert trace.failure_tags == tags
    assert trace.error is not None and error_fragment in trace.error
    assert await state.traces.get(trace.id) == trace


async def test_timeout_trace_records_elapsed_latency_and_no_usage(
    state: AppState, outage_request: TriageInput
) -> None:
    provider = StubProvider(error=ProviderTimeoutError("timed out", latency_ms=30000.0))
    trace = await pipeline_with(state, provider).run(outage_request)
    assert trace.latency_ms == 30000.0
    assert (trace.prompt_tokens, trace.completion_tokens, trace.cost_usd) == (0, 0, None)
    assert trace.model == "stub-model"


async def test_pipeline_sends_versioned_prompt_and_schema_to_provider(
    state: AppState, outage_request: TriageInput
) -> None:
    provider = StubProvider(payload=valid_output())
    await pipeline_with(state, provider).run(outage_request, prompt_version="triage-v2")
    request = provider.requests[0]
    assert request.system == state.prompts.get("triage-v2").system
    assert "ACC-10007" in request.user
    assert request.schema_name == "triage_result"
    assert "recommended_action" in request.json_schema["properties"]


async def test_trace_listing_filters_and_paginates(state: AppState) -> None:
    for index in range(3):
        await state.pipeline.run(TriageInput(body=f"How do I reset webhook {index}?"))
    failing = pipeline_with(state, StubProvider(text="nope"))
    failed = await failing.run(TriageInput(body="50% off_er for ACC-99999"), source="playground")

    everything = await state.traces.search()
    assert everything.total == 4
    assert everything.items[0].id == failed.id

    page = await state.traces.search(limit=2, offset=2)
    assert (len(page.items), page.total, page.offset) == (2, 4, 2)

    assert (await state.traces.search(TraceFilter(status="failed"))).total == 1
    assert (await state.traces.search(TraceFilter(source="playground"))).total == 1
    assert (await state.traces.search(TraceFilter(failure_tag="invalid_json"))).total == 1
    assert (await state.traces.search(TraceFilter(failure_tag="schema_violation"))).total == 0
    assert (await state.traces.search(TraceFilter(query="webhook 1"))).total == 1
    # LIKE wildcards in the search text are matched literally.
    assert (await state.traces.search(TraceFilter(query="50% off_er"))).total == 1
    assert (await state.traces.search(TraceFilter(query="5_% off"))).total == 0
    assert (await state.traces.search(TraceFilter(query=failed.id))).total == 1
    assert await state.traces.distinct_failure_tags() == ["invalid_json"]


# --- HTTP API ----------------------------------------------------------------------


def test_health_reports_provider_and_prompts(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["provider"] == "mock"
    assert body["default_prompt_version"] == "triage-v3"
    assert "triage-v1" in body["prompt_versions"]


def test_prompt_endpoints(client: TestClient) -> None:
    prompts = client.get("/api/prompts").json()
    assert [prompt["version"] for prompt in prompts][:2] == ["triage-v1", "triage-v2"]
    assert next(p for p in prompts if p["is_default"])["version"] == "triage-v3"

    detail = client.get("/api/prompts/triage-v2").json()
    assert "## Escalation policy" in detail["system"]
    assert detail["sections"][0] == "Category definitions"

    missing = client.get("/api/prompts/triage-v9")
    assert missing.status_code == 404
    assert "Available" in missing.json()["detail"]


def test_triage_endpoint_returns_trace_and_persists_it(client: TestClient) -> None:
    payload = {
        "input": {
            "subject": "Charged twice",
            "body": "We were charged twice on INV-88213, account ACC-10432. Refund A$1,240.50.",
            "customer_tier": "business",
        },
        "prompt_version": "triage-v3",
        "source": "playground",
    }
    response = client.post("/api/triage", json=payload)
    assert response.status_code == 200
    trace = response.json()
    assert trace["status"] == "ok"
    assert trace["source"] == "playground"
    assert trace["output"]["category"] == "billing"
    assert trace["output"]["extracted"]["amount"] == 1240.5
    assert trace["output"]["extracted"]["currency"] == "AUD"

    fetched = client.get(f"/api/traces/{trace['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == trace


def test_triage_endpoint_returns_failed_trace_for_contract_violation(client: TestClient) -> None:
    payload = {
        "input": {"body": "We were charged twice. The duplicate charge is A$1,240.50."},
        "prompt_version": "triage-v1",
    }
    trace = client.post("/api/triage", json=payload).json()
    assert trace["status"] == "failed"
    assert trace["output"] is None
    assert trace["failure_tags"] == ["schema_violation"]
    assert "extracted.amount" in trace["error"]
    assert "1,240.50" in trace["raw_output"]


@pytest.mark.parametrize(
    ("payload", "status_code"),
    [
        ({"input": {"body": ""}}, 422),
        ({"input": {"body": "x", "channel": "fax"}}, 422),
        ({"input": {"body": "x"}, "source": "eval"}, 422),
        ({"input": {"body": "x" * 20_001}}, 422),
        ({"input": {"body": "x"}, "prompt_version": "triage-v9"}, 404),
        ({}, 422),
    ],
)
def test_triage_endpoint_rejects_bad_requests(
    client: TestClient, payload: dict[str, Any], status_code: int
) -> None:
    assert client.post("/api/triage", json=payload).status_code == status_code


def test_trace_listing_endpoint_filters(client: TestClient) -> None:
    client.post("/api/triage", json={"input": {"body": "How do I add a user?"}})
    client.post(
        "/api/triage",
        json={"input": {"body": "Refund A$1,240.50 please."}, "prompt_version": "triage-v1"},
    )
    page = client.get("/api/traces").json()
    assert page["total"] == 2
    assert {"subject", "body_preview", "category", "latency_ms"} <= set(page["items"][0])

    failed = client.get("/api/traces", params={"status": "failed"}).json()
    assert failed["total"] == 1
    assert failed["items"][0]["prompt_version"] == "triage-v1"
    assert failed["items"][0]["category"] is None

    assert client.get("/api/traces", params={"prompt_version": "triage-v3"}).json()["total"] == 1
    assert client.get("/api/traces/failure-tags").json() == ["schema_violation"]
    assert client.get("/api/traces", params={"limit": 0}).status_code == 422
    assert client.get("/api/traces/does-not-exist").status_code == 404


async def test_eval_endpoints_expose_runs_and_comparisons(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        state: AppState = client.app.state.workbench  # type: ignore[attr-defined]
        dataset = load_dataset()
        runs = []
        for version in ("triage-v2", "triage-v3"):
            runner = EvalRunner(
                pipeline=state.pipeline, traces=state.traces, store=state.evals, judge=MockJudge()
            )
            runs.append(await runner.run(dataset, version))
        baseline, candidate = runs

        listed = client.get("/api/evals/runs").json()
        assert [run["id"] for run in listed] == [candidate.id, baseline.id]
        assert listed[0]["summary"]["total_cases"] == len(dataset.cases)

        detail = client.get(f"/api/evals/runs/{candidate.id}").json()
        assert len(detail["cases"]) == len(dataset.cases)
        first_case = detail["cases"][0]
        assert first_case["grader_results"][0]["grader"] == "schema_validity"

        trace = client.get(f"/api/traces/{first_case['trace_id']}").json()
        assert trace["source"] == "eval"
        assert trace["eval_run_id"] == candidate.id
        assert trace["case_id"] == first_case["case_id"]
        assert len(trace["grader_results"]) == len(first_case["grader_results"])

        params = {"baseline_run_id": baseline.id, "candidate_run_id": candidate.id}
        computed = client.get("/api/evals/compare", params=params).json()
        assert computed["persisted"] is False
        assert computed["comparison"]["passed"] is True
        assert client.get("/api/evals/comparisons").json() == []

        strict_gate = compare_runs(baseline, candidate).gate.model_copy(
            update={"max_mean_cost_increase_pct": 1.0}
        )
        await state.evals.save_comparison(compare_runs(baseline, candidate, strict_gate))
        persisted = client.get("/api/evals/compare", params=params).json()
        assert persisted["persisted"] is True
        assert persisted["comparison"]["passed"] is False
        assert persisted["comparison"]["gate"]["max_mean_cost_increase_pct"] == 1.0

        records = client.get("/api/evals/comparisons").json()
        assert len(records) == 1
        assert records[0]["baseline_prompt_version"] == "triage-v2"
        assert records[0]["candidate_prompt_version"] == "triage-v3"
        assert records[0]["passed"] is False

        by_run = client.get("/api/traces", params={"eval_run_id": candidate.id, "limit": 200})
        assert by_run.json()["total"] == len(dataset.cases)

        missing = {"baseline_run_id": "nope", "candidate_run_id": candidate.id}
        assert client.get("/api/evals/compare", params=missing).status_code == 404
        assert client.get("/api/evals/runs/nope").status_code == 404


def test_built_frontend_is_served_with_spa_fallback(settings: Settings, tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>workbench</html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")

    app = create_app(settings.model_copy(update={"frontend_dist": dist}))
    with TestClient(app) as client:
        assert client.get("/").text == "<html>workbench</html>"
        assert client.get("/traces/abc123").text == "<html>workbench</html>"
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert client.get("/favicon.svg").text == "<svg/>"
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/api/unknown").status_code == 404
        assert client.get("/..%2Fsecret.txt").text == "<html>workbench</html>"
