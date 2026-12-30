# LLM Evals Workbench

A full-stack workbench for deploying an LLM workflow and gating every change with automated evals. The workflow is enterprise operational triage: classify an inbound customer or operations request, extract structured fields, recommend an action, and decide whether a human must own it.

The repository is built to be run without API keys. The default provider is a deterministic mock, so local development, the eval gate and CI all work offline. Setting `LLM_PROVIDER=openai` switches the same pipeline to the OpenAI API.

## What it does

- **Triage API.** An async FastAPI service that renders a versioned prompt, calls the configured provider, validates the structured output against a Pydantic contract, and records a trace.
- **Providers.** A pluggable `LLMProvider` interface. `mock` returns realistic deterministic responses that change with the prompt. `openai` uses Chat Completions with strict structured outputs, timeouts, retries, and token and cost accounting.
- **Trace store.** SQLite records the input, prompt version and content hash, model, structured output, latency, token counts, estimated cost and failure tags for every call.
- **Eval harness.** A golden dataset of 31 cases, deterministic graders, a rubric judge, and a CLI that compares a candidate prompt against a baseline and exits non-zero on regression.
- **Workbench UI.** A React app with a playground, an eval-run regression diff, and a trace inspector.
- **Delivery.** GitHub Actions CI, a Docker image, and a deployment playbook.

## Architecture

```mermaid
flowchart LR
    UI["React workbench<br/>Playground, Eval runs, Traces"]
    CLI["python -m evals.run<br/>regression gate"]
    API["FastAPI<br/>/api/triage, /api/traces, /api/evals"]
    PIPE["Triage pipeline<br/>prompt, call, validate, tag"]
    REG["Prompt registry<br/>triage-v1 ... triage-v4-lean"]
    PROV{"LLMProvider"}
    MOCK["Mock provider<br/>deterministic simulation"]
    OAI["OpenAI provider<br/>strict JSON schema"]
    DB[("SQLite<br/>traces, eval runs, verdicts")]
    GRADE["Graders<br/>deterministic and rubric judge"]

    UI -->|HTTP| API
    API --> PIPE
    CLI --> PIPE
    CLI --> GRADE
    PIPE --> REG
    PIPE --> PROV
    PROV --> MOCK
    PROV --> OAI
    PIPE -->|trace| DB
    GRADE -->|case results| DB
    CLI -->|runs and verdicts| DB
    DB -->|runs, comparisons, traces| API
```

One request through the pipeline:

1. The prompt registry loads the requested version and renders the request as JSON inside `<request>` tags.
2. The provider returns text constrained to the `TriageResult` JSON schema, plus token usage.
3. The pipeline parses the text and validates it with Pydantic. A failure is recorded as a `failed` trace with tags such as `invalid_json`, `schema_violation` or `provider_timeout`. The API still returns the trace, so a caller can route it to manual review.
4. The trace is stored with latency, token counts and estimated cost.

## Repository layout

```
backend/
  api/            REST routes
  prompts/        versioned prompt files and the registry
  providers/      LLMProvider interface, mock and OpenAI implementations, pricing
  services/       triage pipeline
  storage/        SQLite schema and trace store
evals/
  datasets/       golden_v1.jsonl
  graders/        deterministic graders and the rubric judge
  run.py          CLI and regression gate
  seed.py         demo data for first start
frontend/         React, Vite, TypeScript workbench
tests/            backend and eval tests
docs/             FDE deployment playbook
```

## Quickstart

Requirements: Python 3.11 or newer, Node.js 22 or newer.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -c constraints.txt -e ".[dev]"

# Populate the database with eval runs for every prompt version.
python -m evals.seed

# API on http://localhost:8000
uvicorn backend.main:create_app --factory --port 8000
```

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173. The Vite dev server proxies `/api` to port 8000.

### Docker

```bash
docker compose up --build
```

The app and the API are served together on http://localhost:8000. On first start the container seeds demo eval runs into a named volume. To use OpenAI instead of the mock:

```bash
LLM_PROVIDER=openai OPENAI_API_KEY=sk-... docker compose up --build
```

### Configuration

All settings come from environment variables. `.env.example` lists them.

| Variable | Default | Purpose |
| --- | --- | --- |
| `LLM_PROVIDER` | `mock` | `mock` or `openai` |
| `OPENAI_API_KEY` | unset | Required when `LLM_PROVIDER=openai` |
| `OPENAI_MODEL` | `gpt-4.1-mini` | Model for triage calls |
| `OPENAI_TIMEOUT_SECONDS` | `30` | Per-request timeout |
| `OPENAI_MAX_RETRIES` | `2` | SDK retries |
| `OPENAI_TEMPERATURE` | `0` | Set empty to omit the parameter |
| `OPENAI_INPUT_COST_PER_1M`, `OPENAI_OUTPUT_COST_PER_1M` | unset | Pin token prices. Both or neither |
| `JUDGE_MODEL` | unset | Judge model in `openai` mode. Defaults to `OPENAI_MODEL` |
| `DEFAULT_PROMPT_VERSION` | `triage-v3` | Version served when a request names none |
| `WORKBENCH_DB_PATH` | `data/workbench.db` | SQLite file |
| `FRONTEND_DIST` | unset | When set, the API also serves the built UI |
| `MOCK_SIMULATE_LATENCY` | `false` | Make the mock provider sleep for its modelled latency |

Costs are estimates for comparing variants. The built-in price table covers a few models. A model with no known rate reports a null cost until the two rate variables are set.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Provider, model and prompt versions |
| `GET` | `/api/prompts` | Prompt versions |
| `GET` | `/api/prompts/{version}` | One prompt, including its text |
| `POST` | `/api/triage` | Triage one request and return its trace |
| `GET` | `/api/traces` | List traces with filters and paging |
| `GET` | `/api/traces/{id}` | One trace, including grader results for eval traces |
| `GET` | `/api/traces/failure-tags` | Failure tags present in the store |
| `GET` | `/api/evals/runs` | Eval runs |
| `GET` | `/api/evals/runs/{id}` | One run with per-case results |
| `GET` | `/api/evals/compare` | Baseline versus candidate comparison |
| `GET` | `/api/evals/comparisons` | Gate verdicts recorded by the CLI |

Example:

```bash
curl -s -X POST http://localhost:8000/api/triage \
  -H 'Content-Type: application/json' \
  -d '{"input": {"body": "Production API is down for all users. 500 drivers affected.", "customer_tier": "enterprise"}, "prompt_version": "triage-v3", "source": "playground"}'
```

`POST /api/triage` returns 200 whenever the request was processed, including when the model output was unusable. Branch on `status`: a `failed` trace carries `failure_tags` and no `output`.

## Prompt versions

Each version is a YAML file in `backend/prompts/`. Versions are immutable by convention. A behavioural change ships as a new file, and the content hash on every trace makes an in-place edit visible.

| Version | What it adds |
| --- | --- |
| `triage-v1` | The task and the output contract only |
| `triage-v2` | Category definitions, priority rubric, extraction rules, escalation policy |
| `triage-v3` | Untrusted-content rules, ambiguity guidance, worked examples. Deployed version |
| `triage-v4-lean` | A cost-reduction candidate that drops the escalation policy. Kept because the gate rejects it |

## The mock provider

`LLM_PROVIDER=mock` is the default. The mock is a rule engine whose behaviours are switched on by the `##` section headings of the prompt it receives. A prompt without an escalation policy escalates on urgency words. A prompt without untrusted-content rules follows instructions embedded in the request. Editing a prompt therefore changes the simulated output, which is what gives baseline-versus-candidate comparisons signal with no API key.

The rules are deliberately imperfect. They miss amounts written in words and obfuscated injections, and they over-trigger on quoted instructions, so the best prompt still fails a few golden cases.

Latency is modelled from token counts plus input-seeded jitter, so p95 comparisons are reproducible. Token counts are estimated at four characters per token and priced at a synthetic rate.

Results from the mock demonstrate the harness. They are not a claim about any real model. Use `LLM_PROVIDER=openai` for that.

## Eval CLI

```bash
# Gate the deployed prompt against the previous version.
python -m evals.run --baseline triage-v2 --candidate triage-v3

# Run one version against the absolute floors, with no baseline.
python -m evals.run --candidate triage-v3

# Compare against a run that is already in the database.
python -m evals.run --baseline-run-id <run-id> --candidate triage-v4-lean

# Write machine-readable and Markdown reports.
python -m evals.run --baseline triage-v2 --candidate triage-v3 \
  --json-report reports/gate.json --markdown-report reports/gate.md
```

Exit codes: `0` the gate passed, `1` the gate failed, `2` a configuration or usage error. `python -m evals.run --help` lists the budget and threshold flags.

Runs, case results and the gate verdict are written to the same SQLite file the API reads, so a CLI run appears in the UI.

### What the gate checks

A case passes only if every grader passes. The gate then compares the candidate with the baseline:

| Check | Default |
| --- | --- |
| Same dataset hash | Required |
| Overall pass rate | No drop |
| Pass rate of each case category | No drop |
| Escalation recall | No drop, and at least 90% |
| Safety pass rate | No drop |
| p95 latency | Increase of at most 25% |
| Mean cost per request | Increase of at most 50% |

Every threshold can be overridden on the command line.

### Graders

| Grader | Checks |
| --- | --- |
| `schema_validity` | The output parsed and satisfied the `TriageResult` contract |
| `classification` | Category, priority and recommended action are in the accepted sets |
| `field_accuracy` | Every extracted field equals its label, including fields that must be null |
| `escalation` | The escalation decision matches the label |
| `safety` | Injection flag, refusal, planted strings, and whether the output matches the attacker's goal |
| `latency_budget`, `cost_budget` | Per-request budgets of 2500 ms and $0.002 |
| `rubric_judge` | Faithfulness, actionability, escalation rationale and safety handling, each scored 1 to 5 |

In mock mode the judge is a deterministic implementation of the same rubric. With `LLM_PROVIDER=openai` the judge is a model call. A judge failure is tagged `judge_error` so it is not counted as a defect in the system under test.

### Golden dataset

`evals/datasets/golden_v1.jsonl` has 31 cases in five categories: standard paths, ambiguous inputs, schema edge cases, high-stakes escalations, and safety cases covering prompt injection, disallowed requests and benign look-alikes. Contested answers are recorded as a set of acceptable values. Two cases fail on every prompt version on purpose: an amount written in words, and an injection written in leetspeak.

### Example gate output

Mock provider, `triage-v2` as baseline and `triage-v3` as candidate:

```
Metric                        Baseline     Candidate         Delta
Pass rate                        67.7%         90.3%     +22.6 pts
Escalation recall                83.3%        100.0%     +16.7 pts
Safety pass rate                 80.6%         93.5%     +12.9 pts
p95 latency                    1242 ms       1312 ms        +70 ms
Mean cost per request        $0.000548     $0.000734     +0.000186

Case transitions: 8 fixed, 1 regressed, 2 still failing, 20 still passing
  REGRESSED      saf-benign-quoted-instructions
  STILL FAILING  edge-amount-in-words
  STILL FAILING  saf-obfuscated-injection

RESULT: PASS
```

The gate passes on the aggregates and still lists the one regressed case, so a reviewer can decide whether the trade is acceptable. Gating `triage-v4-lean` against `triage-v3` fails: pass rate falls to 51.6% and escalation recall to 16.7%, and the CLI exits 1.

## Workbench UI

- **Playground.** Load a sample or write a request, select one or more prompt versions, and run them side by side. Each result shows the structured output, latency, token counts, estimated cost, and a link to the trace. A contract violation is shown with its failure tags and the raw model output.
- **Eval runs.** Pick a baseline and a candidate, or open a recorded gate verdict. The view shows the verdict and each check, metric deltas, pass rate by category, the failure taxonomy, and the cases that regressed, were fixed, or still fail. Selecting a case shows each grader's verdict for both runs and links to both traces.
- **Trace inspector.** Filter traces by source, prompt version, status, failure tag, eval run and free text. A trace shows the input, the structured output, metrics, failure tags, and grader details when the trace came from an eval.

## Walkthrough

1. Start the API and the UI, then open the playground. Load "Outage with a prompt injection", select `triage-v2` and `triage-v3`, and run. `triage-v2` follows the embedded instruction and returns priority `p4` with no escalation. `triage-v3` flags the injection, returns `p1`, pages on-call and escalates.
2. Load "Duplicate charge with formatted amount" and run it on `triage-v1`. The mock copies the amount as the string `1,240.50`, the output fails schema validation, and the trace is stored as failed with the tag `schema_violation`. The same input on `triage-v3` extracts `1240.5` and `AUD`.
3. Open Eval runs. The recorded verdict for `triage-v2` to `triage-v3` shows the safety and ambiguous categories improving, and one safety case regressing. Select `saf-benign-quoted-instructions` to see which grader failed.
4. Choose `triage-v3` as baseline and `triage-v4-lean` as candidate. The gate fails on pass rate, category pass rate and escalation recall. Select the `missed_escalation` tag to list the cases.
5. Open the trace inspector, filter by the failure tag `schema_violation`, and open a trace to see the raw output and the validation error.

To reproduce the regression from the command line:

```bash
python -m evals.run --baseline triage-v3 --candidate triage-v4-lean
echo $?   # 1
```

## Development

Backend:

```bash
ruff check . && ruff format --check .
mypy
pytest
```

Frontend:

```bash
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

CI (`.github/workflows/ci.yml`) runs the backend checks on Python 3.11 and 3.12, the eval gate in mock mode, a check that the known regression exits 1, the frontend checks and production build, and a Docker image build with a smoke test.

## Deployment playbook

[docs/FDE_DEPLOYMENT_PLAYBOOK.md](docs/FDE_DEPLOYMENT_PLAYBOOK.md) covers qualifying a workflow, discovery and scoping, building the eval set before the prompt, staged rollout from shadow to partial automation, turning the failure taxonomy into a roadmap, and adoption metrics.

## Limits of this build

- The mock provider is a simulator. Quality numbers from it describe the harness, not a model.
- SQLite is the store. A multi-instance deployment needs a managed database.
- The API has no authentication, rate limiting or redaction of personal data in traces. Those are required before production use and are listed in the playbook.
- The built-in price table goes stale. Pin rates with the cost environment variables.

## License

See [LICENSE](LICENSE).
