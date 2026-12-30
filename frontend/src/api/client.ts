import type {
  ComparisonRecord,
  ComparisonResponse,
  EvalRun,
  EvalRunDetail,
  HealthResponse,
  PromptSummary,
  TracePage,
  TraceQuery,
  TraceRecord,
  TriageInput,
} from "./types";

const API_BASE = "/api";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

type QueryValue = string | number | undefined;

export function buildQuery(params: Record<string, QueryValue>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") {
      search.set(key, String(value));
    }
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

function describeError(body: unknown, fallback: string): string {
  if (typeof body !== "object" || body === null || !("detail" in body)) {
    return fallback;
  }
  const detail = body.detail;
  if (typeof detail === "string") {
    return detail;
  }
  // FastAPI validation errors: [{ loc: [...], msg: "..." }, ...]
  if (Array.isArray(detail)) {
    const messages = detail.flatMap((item: unknown) => {
      if (typeof item !== "object" || item === null || !("msg" in item)) {
        return [];
      }
      const loc = "loc" in item && Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
      return [loc ? `${loc}: ${String(item.msg)}` : String(item.msg)];
    });
    if (messages.length > 0) {
      return messages.join("; ");
    }
  }
  return fallback;
}

function isAbortError(error: unknown): boolean {
  return (
    typeof error === "object" && error !== null && "name" in error && error.name === "AbortError"
  );
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    const headers = new Headers(init?.headers);
    headers.set("Accept", "application/json");
    response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch (error) {
    if (isAbortError(error)) {
      throw error;
    }
    throw new ApiError(0, "Cannot reach the API. Is the backend running?");
  }
  if (!response.ok) {
    const fallback = `Request failed with status ${response.status}`;
    const body: unknown = await response.json().catch(() => null);
    throw new ApiError(response.status, describeError(body, fallback));
  }
  return (await response.json()) as T;
}

export interface TriageParams {
  input: TriageInput;
  promptVersion: string;
}

export const api = {
  health: (signal?: AbortSignal) => request<HealthResponse>("/health", { signal }),

  listPrompts: (signal?: AbortSignal) => request<PromptSummary[]>("/prompts", { signal }),

  triage: ({ input, promptVersion }: TriageParams) =>
    request<TraceRecord>("/triage", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ input, prompt_version: promptVersion, source: "playground" }),
    }),

  listTraces: (query: TraceQuery, signal?: AbortSignal) =>
    request<TracePage>(`/traces${buildQuery({ ...query })}`, { signal }),

  getTrace: (id: string, signal?: AbortSignal) =>
    request<TraceRecord>(`/traces/${encodeURIComponent(id)}`, { signal }),

  listFailureTags: (signal?: AbortSignal) => request<string[]>("/traces/failure-tags", { signal }),

  listRuns: (signal?: AbortSignal) => request<EvalRun[]>("/evals/runs", { signal }),

  getRun: (id: string, signal?: AbortSignal) =>
    request<EvalRunDetail>(`/evals/runs/${encodeURIComponent(id)}`, { signal }),

  listComparisons: (signal?: AbortSignal) =>
    request<ComparisonRecord[]>("/evals/comparisons", { signal }),

  compare: (baselineRunId: string, candidateRunId: string, signal?: AbortSignal) =>
    request<ComparisonResponse>(
      `/evals/compare${buildQuery({
        baseline_run_id: baselineRunId,
        candidate_run_id: candidateRunId,
      })}`,
      { signal },
    ),
};
