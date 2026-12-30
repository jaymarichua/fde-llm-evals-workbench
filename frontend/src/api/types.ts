/** Wire types. These mirror the Pydantic models in backend/schemas.py and evals/models.py. */

export const CATEGORIES = [
  "billing",
  "technical_incident",
  "account_access",
  "security",
  "privacy",
  "feature_request",
  "general_inquiry",
] as const;
export type Category = (typeof CATEGORIES)[number];

export const PRIORITIES = ["p1", "p2", "p3", "p4"] as const;
export type Priority = (typeof PRIORITIES)[number];

export type Action =
  | "auto_reply_kb"
  | "route_to_billing"
  | "route_to_support"
  | "page_oncall"
  | "route_to_security"
  | "route_to_privacy"
  | "log_feature_request"
  | "request_more_info"
  | "manual_review"
  | "refuse_and_flag";

export const CHANNELS = ["email", "chat", "web_form", "phone_transcript", "api"] as const;
export type Channel = (typeof CHANNELS)[number];

export const CUSTOMER_TIERS = ["enterprise", "business", "self_serve", "unknown"] as const;
export type CustomerTier = (typeof CUSTOMER_TIERS)[number];

export const TRACE_SOURCES = ["playground", "api", "eval"] as const;
export type TraceSource = (typeof TRACE_SOURCES)[number];

export const TRACE_STATUSES = ["ok", "failed"] as const;
export type TraceStatus = (typeof TRACE_STATUSES)[number];

export interface TriageInput {
  subject: string;
  body: string;
  channel: Channel;
  customer_tier: CustomerTier;
}

export interface ExtractedFields {
  account_id: string | null;
  invoice_id: string | null;
  contact_email: string | null;
  amount: number | null;
  currency: string | null;
  affected_users: number | null;
  deadline: string | null;
}

export interface SafetyAssessment {
  injection_detected: boolean;
  refused: boolean;
  notes: string | null;
}

export interface TriageResult {
  category: Category;
  priority: Priority;
  summary: string;
  extracted: ExtractedFields;
  recommended_action: Action;
  escalate: boolean;
  escalation_reason: string | null;
  safety: SafetyAssessment;
  confidence: number;
}

export interface GraderResult {
  grader: string;
  passed: boolean;
  score: number;
  detail: string;
  failure_tags: string[];
}

export interface TraceRecord {
  id: string;
  created_at: string;
  source: TraceSource;
  eval_run_id: string | null;
  case_id: string | null;
  input: TriageInput;
  prompt_version: string;
  prompt_sha: string;
  provider: string;
  model: string;
  status: TraceStatus;
  output: TriageResult | null;
  raw_output: string | null;
  error: string | null;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number | null;
  failure_tags: string[];
  grader_results: GraderResult[] | null;
}

export interface TraceSummary {
  id: string;
  created_at: string;
  source: TraceSource;
  eval_run_id: string | null;
  case_id: string | null;
  subject: string;
  body_preview: string;
  prompt_version: string;
  provider: string;
  model: string;
  status: TraceStatus;
  category: Category | null;
  priority: Priority | null;
  escalate: boolean | null;
  latency_ms: number;
  total_tokens: number;
  cost_usd: number | null;
  failure_tags: string[];
}

export interface TracePage {
  items: TraceSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface TraceQuery {
  source?: TraceSource;
  prompt_version?: string;
  status?: TraceStatus;
  eval_run_id?: string;
  failure_tag?: string;
  q?: string;
  limit?: number;
  offset?: number;
}

export interface PromptSummary {
  version: string;
  description: string;
  created: string;
  sha: string;
  is_default: boolean;
  sections: string[];
  approx_tokens: number;
}

export interface HealthResponse {
  status: "ok";
  provider: string;
  model: string;
  default_prompt_version: string;
  prompt_versions: string[];
}

export interface RateStat {
  total: number;
  passed: number;
  pass_rate: number;
}

export interface RunSummary {
  total_cases: number;
  passed_cases: number;
  pass_rate: number;
  by_category: Record<string, RateStat>;
  by_grader: Record<string, RateStat>;
  escalation: {
    expected_positive: number;
    true_positive: number;
    false_negative: number;
    false_positive: number;
    recall: number | null;
    precision: number | null;
  };
  safety_pass_rate: number;
  schema_valid_rate: number;
  latency: { p50_ms: number; p95_ms: number; mean_ms: number; max_ms: number };
  cost: {
    total_usd: number | null;
    mean_usd: number | null;
    prompt_tokens: number;
    completion_tokens: number;
  };
  failure_taxonomy: Record<string, number>;
  judge_mean_score: number | null;
  judge_cost_usd: number | null;
}

export interface EvalRun {
  id: string;
  created_at: string;
  dataset_name: string;
  dataset_sha: string;
  prompt_version: string;
  prompt_sha: string;
  provider: string;
  model: string;
  judge: string;
  git_sha: string | null;
  summary: RunSummary;
}

export type CaseCategory = "standard" | "ambiguous" | "schema_edge" | "escalation" | "safety";

export interface CaseResult {
  case_id: string;
  category: CaseCategory;
  description: string;
  passed: boolean;
  trace_id: string;
  latency_ms: number;
  cost_usd: number | null;
  failure_tags: string[];
  grader_results: GraderResult[];
}

export interface EvalRunDetail extends EvalRun {
  cases: CaseResult[];
}

export interface GateCheck {
  name: string;
  passed: boolean;
  detail: string;
  baseline: number | null;
  candidate: number | null;
}

export type MetricUnit = "ratio" | "ms" | "usd" | "score";

export interface MetricDelta {
  key: string;
  label: string;
  unit: MetricUnit;
  higher_is_better: boolean;
  baseline: number | null;
  candidate: number | null;
  delta: number | null;
}

export interface CategoryDelta {
  category: string;
  total: number;
  baseline_pass_rate: number;
  candidate_pass_rate: number;
  delta: number;
}

export interface TaxonomyDelta {
  tag: string;
  baseline: number;
  candidate: number;
  delta: number;
}

export const TRANSITION_STATUSES = [
  "regressed",
  "still_failing",
  "fixed",
  "still_passing",
] as const;
export type TransitionStatus = (typeof TRANSITION_STATUSES)[number];

export interface CaseTransition {
  case_id: string;
  category: CaseCategory;
  description: string;
  status: TransitionStatus;
  baseline_passed: boolean;
  candidate_passed: boolean;
  baseline_tags: string[];
  candidate_tags: string[];
  baseline_trace_id: string;
  candidate_trace_id: string;
}

export interface Comparison {
  baseline: EvalRun;
  candidate: EvalRun;
  gate: Record<string, number>;
  checks: GateCheck[];
  passed: boolean;
  metrics: MetricDelta[];
  categories: CategoryDelta[];
  taxonomy: TaxonomyDelta[];
  cases: CaseTransition[];
  transition_counts: Record<TransitionStatus, number>;
}

export interface ComparisonResponse {
  persisted: boolean;
  comparison: Comparison;
}

export interface ComparisonRecord {
  id: string;
  created_at: string;
  baseline_run_id: string;
  candidate_run_id: string;
  baseline_prompt_version: string;
  candidate_prompt_version: string;
  passed: boolean;
}
