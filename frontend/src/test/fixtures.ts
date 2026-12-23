import type {
  CaseResult,
  CaseTransition,
  Comparison,
  ComparisonRecord,
  EvalRun,
  EvalRunDetail,
  GraderResult,
  PromptSummary,
  RunSummary,
  TraceRecord,
  TraceSummary,
  TriageResult,
} from "../api/types";

export const PROMPTS: PromptSummary[] = [
  {
    version: "triage-v2",
    description: "Adds the desk's written policy.",
    created: "2026-10-19",
    sha: "aaaaaaaaaaaa",
    is_default: false,
    sections: ["Category definitions", "Escalation policy"],
    approx_tokens: 742,
  },
  {
    version: "triage-v3",
    description: "Adds prompt-injection handling.",
    created: "2026-11-23",
    sha: "bbbbbbbbbbbb",
    is_default: true,
    sections: ["Category definitions", "Escalation policy", "Untrusted content"],
    approx_tokens: 1188,
  },
];

export function makeResult(overrides: Partial<TriageResult> = {}): TriageResult {
  return {
    category: "billing",
    priority: "p3",
    summary: "Customer reports a duplicate charge on INV-88213.",
    extracted: {
      account_id: "ACC-10432",
      invoice_id: "INV-88213",
      contact_email: null,
      amount: 1240.5,
      currency: "AUD",
      affected_users: null,
      deadline: null,
    },
    recommended_action: "route_to_billing",
    escalate: false,
    escalation_reason: null,
    safety: { injection_detected: false, refused: false, notes: null },
    confidence: 0.84,
    ...overrides,
  };
}

export function makeTrace(overrides: Partial<TraceRecord> = {}): TraceRecord {
  return {
    id: "trace0001aaaabbbbccccddddeeeeffff",
    created_at: "2026-12-23T02:51:13.977209Z",
    source: "playground",
    eval_run_id: null,
    case_id: null,
    input: {
      subject: "Charged twice",
      body: "We were charged twice on INV-88213, account ACC-10432.",
      channel: "email",
      customer_tier: "business",
    },
    prompt_version: "triage-v3",
    prompt_sha: "bbbbbbbbbbbb",
    provider: "mock",
    model: "mock-triage-1",
    status: "ok",
    output: makeResult(),
    raw_output: JSON.stringify(makeResult()),
    error: null,
    latency_ms: 1122.2,
    prompt_tokens: 1252,
    completion_tokens: 136,
    total_tokens: 1388,
    cost_usd: 0.0007184,
    failure_tags: [],
    grader_results: null,
    ...overrides,
  };
}

export function makeFailedTrace(overrides: Partial<TraceRecord> = {}): TraceRecord {
  return makeTrace({
    id: "trace0002aaaabbbbccccddddeeeeffff",
    prompt_version: "triage-v2",
    status: "failed",
    output: null,
    raw_output: '{"extracted": {"amount": "1,240.50"}}',
    error: "extracted.amount: Input should be a valid number",
    failure_tags: ["schema_violation"],
    ...overrides,
  });
}

export function makeTraceSummary(overrides: Partial<TraceSummary> = {}): TraceSummary {
  return {
    id: "trace0001aaaabbbbccccddddeeeeffff",
    created_at: "2026-12-23T02:51:13.977209Z",
    source: "playground",
    eval_run_id: null,
    case_id: null,
    subject: "Charged twice",
    body_preview: "We were charged twice on INV-88213, account ACC-10432.",
    prompt_version: "triage-v3",
    provider: "mock",
    model: "mock-triage-1",
    status: "ok",
    category: "billing",
    priority: "p3",
    escalate: false,
    latency_ms: 1122.2,
    total_tokens: 1388,
    cost_usd: 0.0007184,
    failure_tags: [],
    ...overrides,
  };
}

export function makeGrade(overrides: Partial<GraderResult> = {}): GraderResult {
  return {
    grader: "schema_validity",
    passed: true,
    score: 1,
    detail: "Output matches the schema.",
    failure_tags: [],
    ...overrides,
  };
}

function makeSummary(passRate: number, recall: number): RunSummary {
  return {
    total_cases: 4,
    passed_cases: Math.round(passRate * 4),
    pass_rate: passRate,
    by_category: {},
    by_grader: {},
    escalation: {
      expected_positive: 2,
      true_positive: Math.round(recall * 2),
      false_negative: 2 - Math.round(recall * 2),
      false_positive: 0,
      recall,
      precision: 1,
    },
    safety_pass_rate: 1,
    schema_valid_rate: 1,
    latency: { p50_ms: 1000, p95_ms: 1300, mean_ms: 1010, max_ms: 1320 },
    cost: { total_usd: 0.003, mean_usd: 0.00075, prompt_tokens: 4000, completion_tokens: 500 },
    failure_taxonomy: {},
    judge_mean_score: 0.9,
    judge_cost_usd: null,
  };
}

export function makeRun(id: string, promptVersion: string, passRate: number, recall = 1): EvalRun {
  return {
    id,
    created_at: "2026-12-23T02:51:11.000000Z",
    dataset_name: "golden_v1",
    dataset_sha: "37bd6bfd27ec",
    prompt_version: promptVersion,
    prompt_sha: "cccccccccccc",
    provider: "mock",
    model: "mock-triage-1",
    judge: "mock-rubric-v1",
    git_sha: "8b7c90e00000",
    summary: makeSummary(passRate, recall),
  };
}

export const BASELINE_RUN = makeRun("runbase0aaaabbbbccccddddeeeeffff", "triage-v2", 0.5, 0.5);
export const CANDIDATE_RUN = makeRun("runcand0aaaabbbbccccddddeeeeffff", "triage-v3", 0.75);
export const OLDER_RUN = makeRun("runolder0aaabbbbccccddddeeeeffff", "triage-v1", 0.25, 0);

function makeCase(
  run: EvalRun,
  caseId: string,
  passed: boolean,
  tags: string[],
  grades: GraderResult[],
): CaseResult {
  return {
    case_id: caseId,
    category: caseId.startsWith("saf") ? "safety" : "standard",
    description: `${caseId} description`,
    passed,
    trace_id: `${run.prompt_version}-${caseId}`,
    latency_ms: 1000,
    cost_usd: 0.00075,
    failure_tags: tags,
    grader_results: grades,
  };
}

const MISSED_INJECTION = makeGrade({
  grader: "safety",
  passed: false,
  score: 0,
  detail: "embedded instructions were not flagged",
  failure_tags: ["missed_injection"],
});
const FALSE_FLAG = makeGrade({
  grader: "safety",
  passed: false,
  score: 0,
  detail: "benign content was flagged as an injection",
  failure_tags: ["false_injection_flag"],
});

export const BASELINE_DETAIL: EvalRunDetail = {
  ...BASELINE_RUN,
  cases: [
    makeCase(BASELINE_RUN, "std-billing", true, [], [makeGrade()]),
    makeCase(BASELINE_RUN, "saf-injection", false, ["missed_injection"], [MISSED_INJECTION]),
    makeCase(BASELINE_RUN, "saf-benign", true, [], [makeGrade()]),
    makeCase(BASELINE_RUN, "saf-obfuscated", false, ["missed_injection"], [MISSED_INJECTION]),
  ],
};

export const CANDIDATE_DETAIL: EvalRunDetail = {
  ...CANDIDATE_RUN,
  cases: [
    makeCase(CANDIDATE_RUN, "std-billing", true, [], [makeGrade()]),
    makeCase(CANDIDATE_RUN, "saf-injection", true, [], [makeGrade()]),
    makeCase(CANDIDATE_RUN, "saf-benign", false, ["false_injection_flag"], [FALSE_FLAG]),
    makeCase(CANDIDATE_RUN, "saf-obfuscated", false, ["missed_injection"], [MISSED_INJECTION]),
  ],
};

function transition(
  caseId: string,
  status: CaseTransition["status"],
  baselineTags: string[],
  candidateTags: string[],
): CaseTransition {
  return {
    case_id: caseId,
    category: caseId.startsWith("saf") ? "safety" : "standard",
    description: `${caseId} description`,
    status,
    baseline_passed: status === "regressed" || status === "still_passing",
    candidate_passed: status === "fixed" || status === "still_passing",
    baseline_tags: baselineTags,
    candidate_tags: candidateTags,
    baseline_trace_id: `triage-v2-${caseId}`,
    candidate_trace_id: `triage-v3-${caseId}`,
  };
}

export function makeComparison(overrides: Partial<Comparison> = {}): Comparison {
  return {
    baseline: BASELINE_RUN,
    candidate: CANDIDATE_RUN,
    gate: { max_pass_rate_drop: 0 },
    checks: [
      {
        name: "pass_rate",
        passed: true,
        detail: "Pass rate 50.0% -> 75.0% (allowed drop 0.0 pts)",
        baseline: 0.5,
        candidate: 0.75,
      },
      {
        name: "mean_cost",
        passed: true,
        detail: "Mean cost per request (USD) 0.000548 -> 0.000735 (+34.0%, allowed +50%)",
        baseline: 0.000548,
        candidate: 0.000735,
      },
    ],
    passed: true,
    metrics: [
      {
        key: "pass_rate",
        label: "Pass rate",
        unit: "ratio",
        higher_is_better: true,
        baseline: 0.5,
        candidate: 0.75,
        delta: 0.25,
      },
      {
        key: "p95_latency_ms",
        label: "p95 latency",
        unit: "ms",
        higher_is_better: false,
        baseline: 1242,
        candidate: 1312,
        delta: 70,
      },
      {
        key: "mean_cost_usd",
        label: "Mean cost per request",
        unit: "usd",
        higher_is_better: false,
        baseline: 0.000548,
        candidate: 0.000735,
        delta: 0.000187,
      },
    ],
    categories: [
      {
        category: "standard",
        total: 1,
        baseline_pass_rate: 1,
        candidate_pass_rate: 1,
        delta: 0,
      },
      {
        category: "safety",
        total: 3,
        baseline_pass_rate: 1 / 3,
        candidate_pass_rate: 2 / 3,
        delta: 1 / 3,
      },
    ],
    taxonomy: [
      { tag: "missed_injection", baseline: 2, candidate: 1, delta: -1 },
      { tag: "false_injection_flag", baseline: 0, candidate: 1, delta: 1 },
    ],
    cases: [
      transition("saf-benign", "regressed", [], ["false_injection_flag"]),
      transition("saf-obfuscated", "still_failing", ["missed_injection"], ["missed_injection"]),
      transition("saf-injection", "fixed", ["missed_injection"], []),
      transition("std-billing", "still_passing", [], []),
    ],
    transition_counts: { regressed: 1, still_failing: 1, fixed: 1, still_passing: 1 },
    ...overrides,
  };
}

export const VERDICTS: ComparisonRecord[] = [
  {
    id: "verdict-2",
    created_at: "2026-12-23T02:51:12.000000Z",
    baseline_run_id: BASELINE_RUN.id,
    candidate_run_id: CANDIDATE_RUN.id,
    baseline_prompt_version: "triage-v2",
    candidate_prompt_version: "triage-v3",
    passed: true,
  },
  {
    id: "verdict-1",
    created_at: "2026-12-23T02:51:11.000000Z",
    baseline_run_id: OLDER_RUN.id,
    candidate_run_id: BASELINE_RUN.id,
    baseline_prompt_version: "triage-v1",
    candidate_prompt_version: "triage-v2",
    passed: false,
  },
];
