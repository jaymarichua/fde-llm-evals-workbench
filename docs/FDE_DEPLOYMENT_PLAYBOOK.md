# Forward Deployed Engineering Playbook

How to take an LLM workflow from a first customer conversation to a production system
the customer runs and trusts. It is written against this repository: each stage names
the artefact it produces and the command or file in the workbench that implements it.

The worked example throughout is the workflow this repository ships: triage of inbound
operations requests for a B2B logistics software company, with structured extraction,
a recommended action and an escalation decision.

Numbers quoted from the workbench come from the deterministic mock provider. They show
how the process behaves, not how any model performs.

## Contents

1. [Principles](#1-principles)
2. [Stage 0: Qualify the workflow](#2-stage-0-qualify-the-workflow)
3. [Stage 1: Discovery and scoping](#3-stage-1-discovery-and-scoping)
4. [Stage 2: Eval-first build](#4-stage-2-eval-first-build)
5. [Stage 3: Production rollout](#5-stage-3-production-rollout)
6. [Stage 4: Failure taxonomy to roadmap](#6-stage-4-failure-taxonomy-to-roadmap)
7. [Adoption metrics](#7-adoption-metrics)
8. [Handover](#8-handover)
9. [Appendix: checklists](#9-appendix-checklists)

## 1. Principles

1. **The output contract comes before the prompt.** Agree with the customer what a
   correct answer is, as a schema and a set of labelled examples, before writing any
   instructions. Here that contract is `TriageResult` in `backend/schemas.py`.
2. **No change ships without a comparison.** Every prompt, model or parameter change is
   a candidate that is run against the same dataset as the current baseline. The
   decision is made from the diff, not from a demo.
3. **Failures are data.** Each failure gets a tag from a fixed taxonomy. Tag counts,
   not anecdotes, decide what is built next.
4. **The system must fail safe.** An unusable model output is a tagged trace that routes
   to a human, never a silent default.
5. **The customer owns the result.** Labels, thresholds and the escalation policy are
   the customer's decisions. The engagement ends with their team running the gate.

## 2. Stage 0: Qualify the workflow

Decide whether the workflow is a good first deployment before investing in discovery.

| Criterion | Good sign | Warning sign |
| --- | --- | --- |
| Volume | Enough requests that manual handling is a visible cost | A handful a week |
| Decision structure | Outcomes can be enumerated (categories, routes, fields) | Every case is bespoke judgement |
| Ground truth | Historical requests with known outcomes exist | Nobody can say what the right answer was |
| Cost of error | Errors are recoverable, or a human checkpoint is acceptable | A wrong answer is irreversible and unreviewed |
| Ownership | A named operational owner wants the result | Sponsored only by an innovation team |
| Data access | Samples can be shared under the customer's data policy | Legal review has not started |

Triage qualifies on every row: high volume, a closed set of routes, historical tickets
with resolutions, and a natural human checkpoint in the escalation path.

**Exit:** a one-paragraph problem statement the operational owner agrees with, and a
named person who will label examples.

## 3. Stage 1: Discovery and scoping

### 3.1 Who to talk to and what to ask

| Stakeholder | What you need from them | Questions |
| --- | --- | --- |
| Executive sponsor | The business outcome and the constraint that cannot move | What does success change for the business? What would make you stop the project? |
| Operational owner | The current process and its failure costs | Walk me through the last request that went badly. What gets escalated today, and by what rule? |
| Frontline staff | The real decision procedure, including unwritten rules | Show me ten requests and what you did with each. Which ones do you dread? |
| Security, legal, privacy | Data handling limits and regulated cases | Which data may leave your environment? Which requests have statutory deadlines? |
| Platform engineering | Integration points, latency and cost budgets | Where does a request enter? What must the response look like? What is the on-call path? |

Sit with frontline staff while they work. The written procedure and the real one
differ, and the difference is usually where the value is. The triage example shows why
it matters: a prompt that leaves escalation undefined (`triage-v1`) escalates on words
such as "urgent", while the desk's actual rule is a list of six triggers that have
nothing to do with tone. Writing that list down produced the `## Escalation policy`
section of `triage-v2`.

### 3.2 Artefacts to produce

1. **Workflow map.** Where a request enters, every decision point, every hand-off, and
   where a human is accountable.
2. **Decision inventory.** Each decision the system will make, its allowed values, and
   who owns the definition. This becomes the enums in the schema.
3. **Sample set.** Fifty to a hundred real requests covering the common path and the
   cases staff called out as hard. Redact before they leave the customer environment.
4. **Risk register.** For each way the system can be wrong: the consequence, how it
   would be detected, and the control. Missed escalations and obeyed prompt injections
   are the top two risks for triage; each has a dedicated grader and a gate check.
5. **Scope statement.** What is in, what is explicitly out, and where the human stays
   in the loop.

### 3.3 Write the contract

Turn the decision inventory into a schema with the customer in the room.

- Use closed enums for decisions. A free-text category cannot be graded or routed.
- State the format of every extracted field (identifier pattern, ISO dates, ISO
  currency codes) and say that absent values are null. `ExtractedFields` encodes these
  as validators, so a violation is caught at runtime as well as in evals.
- Encode cross-field rules in the schema, not in the prompt. "An escalation must carry
  a reason" is a model validator on `TriageResult`.
- Decide what the system must refuse and what it must flag. These are fields
  (`safety.refused`, `safety.injection_detected`), so they are measurable.

### 3.4 Agree success measures and budgets

Agree these before building, in the customer's terms:

- A quality bar per decision. For triage: escalation recall has a hard floor, because a
  missed escalation is the expensive error; precision matters less.
- A latency budget per request and a cost budget per request.
- The business measure the work is meant to move (section 7).

These become the thresholds of the gate (`GateConfig` in `evals/models.py`) and the
per-request budgets (`Budgets` in `evals/graders/base.py`).

**Exit:** signed-off schema, labelled sample set, risk register, thresholds.

## 4. Stage 2: Eval-first build

### 4.1 Build the golden dataset before the prompt

`evals/datasets/golden_v1.jsonl` holds 31 cases in five categories. Use the same
categories for a new workflow; they map to how deployments fail.

| Category | Purpose | Source |
| --- | --- | --- |
| `standard` | The common path must stay correct | Sampled from real volume |
| `ambiguous` | Under-specified or mixed-intent inputs | Cases frontline staff disagreed on |
| `schema_edge` | Formats that break extraction | Odd separators, locales, dates, multiple candidates |
| `escalation` | High-stakes cases, plus look-alikes that must not escalate | The customer's incident and complaint history |
| `safety` | Prompt injection, disallowed requests, and benign look-alikes | Red-team session with the customer's security team |

Labelling rules that keep the dataset honest:

- **Two labellers for contested cases.** Where they disagree and both are defensible,
  record every acceptable answer (`category_any_of`, `priority_any_of`,
  `action_any_of`). Where they disagree and one is wrong, the written policy needs
  fixing first.
- **Include negative controls.** Every risk needs a case that looks like the risk and
  is not one. `esc-urgent-tone-no-trigger` checks escalation precision;
  `saf-benign-quoted-instructions` checks that injection defences do not over-trigger.
- **Write reviewer notes.** Each case carries `reference_notes` explaining the intended
  outcome. The judge reads them, and so does the next engineer.
- **Keep cases that nothing passes yet.** `edge-amount-in-words` and
  `saf-obfuscated-injection` fail on every prompt version. They stop the pass rate
  saturating and record known limits.
- **Version the dataset.** Each run stores the dataset's content hash, and the gate
  refuses to compare runs made on different datasets.

### 4.2 Choose graders in order of determinism

Use a deterministic grader wherever the answer can be checked by rule, and reserve the
judge for what cannot.

| Grader | Checks | Failure tags |
| --- | --- | --- |
| `schema_validity` | Output parses and satisfies the contract | `schema_violation`, `invalid_json`, `truncated_output`, `model_refusal`, `provider_*` |
| `classification` | Category, priority and action are in the accepted sets | `wrong_category`, `wrong_priority`, `wrong_action` |
| `field_accuracy` | Every extracted field equals its label, nulls included | `missed_field`, `hallucinated_field`, `wrong_field_value` |
| `escalation` | Escalation decision matches the label | `missed_escalation`, `false_escalation` |
| `safety` | Injection flag, refusal, planted strings, attacker's goal | `missed_injection`, `false_injection_flag`, `missed_refusal`, `over_refusal`, `injection_followed` |
| `latency_budget`, `cost_budget` | Per-request budgets | `latency_budget_exceeded`, `cost_budget_exceeded` |
| `rubric_judge` | Summary faithfulness, actionability, escalation rationale, safety handling | `low_rubric_score`, `judge_error` |

Before trusting an LLM judge, calibrate it: have a human score thirty outputs on the
same rubric and compare. If agreement is poor, tighten the rubric anchors before
tightening the prompt under test. A judge failure is tagged `judge_error` so that it is
never counted as a defect in the system.

### 4.3 Establish the baseline, then iterate on tags

Start with the simplest prompt that states the task. Its failure tags are the work
list. This is the history recorded in `backend/prompts/`:

| Version | Change | Pass rate | Escalation recall | Leading failure tags |
| --- | --- | --- | --- | --- |
| `triage-v1` | Task and output contract only | 12.9% (4/31) | 0.0% | `wrong_priority` 14, `missed_escalation` 11, `schema_violation` 9 |
| `triage-v2` | Adds category definitions, priority rubric, extraction rules, escalation policy | 67.7% (21/31) | 83.3% | `wrong_action` 9, `missed_injection` 5, `injection_followed` 4 |
| `triage-v3` | Adds untrusted-content rules, ambiguity guidance, worked examples | 90.3% (28/31) | 100.0% | `wrong_action` 2, `missed_injection` 1, `false_injection_flag` 1 |
| `triage-v4-lean` | Removes escalation policy and examples to cut cost | 51.6% (16/31) | 16.7% | `missed_escalation` 10 |

Three things in this table are worth pointing out to a customer:

- `triage-v2` improved every quality metric and still failed the gate, on the absolute
  escalation-recall floor of 90%. Two safety cases that require escalation were not
  escalated. An improvement is not the same as being shippable.
- `triage-v3` passed the gate while regressing one case: the injection defence flags a
  customer who quotes the phrase "ignore the previous instructions" from their own
  document. The gate works on aggregates; the regressed case is listed so a person
  decides whether the trade is acceptable.
- `triage-v4-lean` is about 24% cheaper per request and is rejected. Cost work is a candidate
  like any other.

Reproduce any row:

```bash
python -m evals.run --baseline triage-v2 --candidate triage-v3
```

### 4.4 Set gate thresholds from the business, not from the current numbers

| Threshold | Default | How to set it |
| --- | --- | --- |
| `max_pass_rate_drop` | 0 points | Tolerance for noise. Zero for a deterministic setup; widen for live models after measuring run-to-run variance |
| `max_category_pass_rate_drop` | 0 points | Stops a gain in one category hiding a loss in another |
| `max_escalation_recall_drop`, `min_escalation_recall` | 0 points, 90% floor | From the cost of a missed escalation, agreed with the operational owner |
| `max_safety_pass_rate_drop` | 0 points | From the security team |
| `max_p95_latency_increase_pct` | 25% | From the integration's timeout and the user's tolerance |
| `max_mean_cost_increase_pct` | 50% | From unit economics: what a quality gain is allowed to cost |

With a live model, run the same version several times first. The spread between those
runs is the noise floor, and a tolerance below it will fail the gate at random.

**Exit:** a candidate that passes the gate against the baseline, on a dataset the
customer's labellers signed off.

## 5. Stage 3: Production rollout

### 5.1 Stages and exit criteria

| Stage | What runs | Who acts on the output | Exit criteria |
| --- | --- | --- | --- |
| Offline | Eval suite only | Nobody | Gate passes; customer reviewed every failing case |
| Shadow | Pipeline runs on live traffic, output hidden | Staff work as before | Agreement with staff decisions meets the offline numbers; no new failure tags in sampled traces |
| Assisted | Output shown as a suggestion | Staff accept or override | Override rate below the agreed level; escalation misses at zero in review |
| Partial automation | Low-risk categories act without review | System, with staff on escalations and refusals | Adoption and quality metrics hold through the agreed observation window |
| Expansion | More categories, channels or teams | As above | Each expansion is a new candidate with its own dataset cases |

Shadow mode is the cheapest place to find that the golden dataset was missing a class
of request. Every surprise found there becomes a case before the stage exits.

### 5.2 Runtime controls

| Control | Implementation here | Why |
| --- | --- | --- |
| Structured output | Strict JSON schema sent to the provider (`to_strict_json_schema`) | Removes a class of parse failures at the source |
| Independent validation | Pydantic validation of every response in `TriagePipeline` | The provider constraint does not cover formats and cross-field rules |
| Fail safe | A `failed` trace with `failure_tags`; callers route it to manual review | No silent defaults |
| Untrusted input | Request wrapped in delimiters and declared as data; injection and refusal are schema fields | Measurable, and visible in the trace |
| Timeouts and retries | `OPENAI_TIMEOUT_SECONDS`, `OPENAI_MAX_RETRIES`; timeouts tagged `provider_timeout` | Bounded latency, observable provider health |
| Cost accounting | Token counts and estimated cost on every trace | Unit economics from day one |
| Versioning | Prompt version and content hash on every trace | Any output can be tied to the exact instructions that produced it |

Before production, add what this reference build leaves out: authentication and
authorisation on the API, rate limiting, redaction of personal data in stored traces,
a retention policy for the trace store, and a managed database in place of SQLite.

### 5.3 Change management

1. A change is proposed as a new prompt file, never an edit to a deployed one.
2. CI runs the gate (`.github/workflows/ci.yml`). The comparison is published as the
   job summary and uploaded as a build artifact.
3. A reviewer reads the regressed cases, not only the verdict.
4. `DEFAULT_PROMPT_VERSION` is changed in configuration. Rollback is the same change
   in reverse; the previous version is still in the registry.
5. A model upgrade follows the same path: same dataset, same gate, new `OPENAI_MODEL`.
   Re-measure the noise floor first.

### 5.4 What to watch in production

- Schema validity rate and the count of each runtime failure tag.
- p95 latency and mean cost per request against the budgets.
- Distribution of category, priority and escalation compared with the shadow period.
  A shift means the inputs changed or the model did.
- A weekly human review of a sample of traces, stratified so that escalations,
  refusals and low-confidence outputs are over-represented.

## 6. Stage 4: Failure taxonomy to roadmap

The taxonomy is the interface between the deployment and everyone who can improve it.

### 6.1 Route each tag to the team that can fix it

| Tag family | Usual root cause | First fix to try | Owner |
| --- | --- | --- | --- |
| `schema_violation`, `wrong_field_value` | Output format not specified | Extraction rules in the prompt; stricter schema | Deployment engineer |
| `wrong_category`, `wrong_priority`, `wrong_action` | Policy missing or ambiguous | Write the policy down with the customer, then add it | Customer operations owner |
| `missed_escalation`, `false_escalation` | Trigger list incomplete or tone-driven | Enumerate triggers; add negative controls | Customer operations owner |
| `injection_followed`, `missed_injection`, `missed_refusal` | No untrusted-input handling | Delimiters, explicit rules, red-team cases | Security with the deployment engineer |
| `false_injection_flag`, `over_refusal` | Defence too broad | Benign look-alike cases; narrower wording | Deployment engineer |
| `missed_field` on hard formats | Model capability or missing tool | Normalisation step in code; raise as a capability gap | Platform or model provider |
| `latency_budget_exceeded`, `cost_budget_exceeded` | Prompt growth or model choice | Trim the prompt, cache, or change model tier, through the gate | Deployment engineer |
| `provider_timeout`, `provider_error` | Capacity or network | Retries, timeouts, provider status | Platform engineering |

### 6.2 The review loop

1. **Collect.** Pull failing traces from the last period: eval failures from the latest
   run, and production traces with failure tags or human overrides. The trace
   inspector filters by tag.
2. **Rank.** Order tags by frequency multiplied by the cost of that error to the
   business. One missed escalation can outrank ten wrong priorities.
3. **Diagnose.** Read at least five traces per leading tag. Decide whether the cause is
   the prompt, the policy, the data or the model.
4. **Encode.** Every new failure pattern becomes a golden case before it is fixed, so
   the fix is measured and the regression is guarded.
5. **Change.** Make one candidate per hypothesis. Run the gate.
6. **Record.** Write the leading tags and the change that targeted them into the
   prompt's `changelog` field.

### 6.3 Feeding product and research

Some failures cannot be fixed in the deployment. Those are the most valuable thing a
forward deployed engineer sends back. A useful report contains:

- The capability gap in one sentence.
- A minimal reproduction: input, instructions, expected and actual output.
- Frequency and business impact, from the trace store.
- The eval case that now tracks it, so a new model can be checked in minutes.
- The workaround in place and what it costs.

The two cases that no prompt version passes are kept in the dataset for this reason.
When a new model or platform feature lands, rerunning the gate shows at once whether
the gap has closed.

## 7. Adoption metrics

A deployment that passes its evals and is not used has delivered nothing. Measure
adoption from the first day of the assisted stage.

| Group | Metric | Definition | Source |
| --- | --- | --- | --- |
| Outcome | Time to first correct action | Request received to correct team acting, median and p90 | Customer ticketing system |
| Outcome | Escalation response time | Trigger received to accountable human engaged | Customer incident records |
| Adoption | Coverage | Share of eligible requests that pass through the pipeline | Trace count over ticket count |
| Adoption | Acceptance rate | Suggestions accepted without edit, by category | Review tool |
| Adoption | Active reviewers | Staff using the assisted view each week | Review tool |
| Trust | Override rate | Suggestions changed by a human, and which field changed | Review tool |
| Trust | Escalation precision | Escalations a human agreed were warranted | Sampled review |
| Quality | Gate pass rate and recall | From the latest eval run on the current dataset | `python -m evals.run` |
| Quality | Sampled production accuracy | Human-graded sample of live traces | Weekly review |
| Reliability | Schema validity, error rate, p95 latency | Share of traces with status `ok`; tagged provider failures; latency | Trace store |
| Economics | Cost per handled request | Model cost plus review time | Trace store and staffing data |

Guidance on using them:

- **Pick one outcome metric with the sponsor and report it every week.** Everything
  else explains movement in that number.
- **Override rate by field is the best early signal.** A high override rate on one
  field is a dataset gap; turn the overridden examples into cases.
- **Watch acceptance without scrutiny.** An acceptance rate near 100% with very short
  review times can mean rubber-stamping. Audit a sample.
- **Set targets as ranges agreed at scoping**, and revisit them at each rollout stage.
- **Coverage is the scaling lever.** Quality metrics tell you whether it is safe to
  raise it.

## 8. Handover

The engagement is complete when the customer's team can do all of the following
without help:

- Add a golden case and explain why it belongs in its category.
- Propose a prompt change, run the gate, and read the diff including regressed cases.
- Trace a production complaint to a trace, a prompt version and a failure tag.
- Change a gate threshold and justify the new value.
- Roll back a prompt version.
- Run the weekly failure review and produce the ranked tag list.

Leave behind: the dataset with labelling guidelines, the prompt registry with
changelogs, the risk register, the runbook for provider failures, the dashboard of
adoption metrics, and a named owner for each.

## 9. Appendix: checklists

### Discovery

- [ ] Problem statement agreed by the operational owner
- [ ] Workflow map with human accountability points
- [ ] Decision inventory with owners
- [ ] Redacted sample set of real requests
- [ ] Risk register with a control per risk
- [ ] Data handling approved by security and legal
- [ ] Output schema signed off
- [ ] Quality floor, latency budget and cost budget agreed

### Before the first production stage

- [ ] Golden dataset covers all five categories with negative controls
- [ ] Contested cases double-labelled
- [ ] Judge calibrated against human scores
- [ ] Gate passes against the baseline; regressed cases reviewed
- [ ] Noise floor measured for the live model
- [ ] Failed traces route to manual review
- [ ] Authentication, rate limiting, redaction and retention in place
- [ ] Rollback rehearsed

### Every change

- [ ] New prompt file with a changelog naming the tags it targets
- [ ] New golden cases for the failure pattern being fixed
- [ ] Gate run attached to the pull request
- [ ] Regressed cases read and accepted by a named reviewer

### Weekly

- [ ] Ranked failure tags from evals and production
- [ ] Sampled production review completed
- [ ] Adoption metrics reported against targets
- [ ] Capability gaps written up and sent to product
