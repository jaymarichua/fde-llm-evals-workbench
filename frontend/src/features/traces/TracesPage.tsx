import { useCallback } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import type { TraceSummary } from "../../api/types";
import { TRACE_SOURCES, TRACE_STATUSES } from "../../api/types";
import { Badge, PriorityBadge, StatusBadge } from "../../components/Badge";
import { FailureTags } from "../../components/FailureTags";
import { Panel } from "../../components/Panel";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { useAsync } from "../../hooks/useAsync";
import { formatDateTime, formatMs, formatUsd, humanize } from "../../lib/format";
import { TraceDetail } from "./TraceDetail";
import type { TraceFilterValues } from "./TraceFilters";
import { TraceFilters } from "./TraceFilters";

const PAGE_SIZE = 25;
const FILTER_KEYS = [
  "source",
  "prompt_version",
  "status",
  "failure_tag",
  "q",
  "eval_run_id",
] as const;

function readFilters(params: URLSearchParams): TraceFilterValues {
  const text = (key: string) => params.get(key) ?? undefined;
  return {
    source: TRACE_SOURCES.find((item) => item === params.get("source")),
    status: TRACE_STATUSES.find((item) => item === params.get("status")),
    prompt_version: text("prompt_version"),
    failure_tag: text("failure_tag"),
    q: text("q"),
    eval_run_id: text("eval_run_id"),
  };
}

function writeFilters(values: TraceFilterValues): URLSearchParams {
  const params = new URLSearchParams();
  for (const key of FILTER_KEYS) {
    const value = values[key];
    if (value) {
      params.set(key, value);
    }
  }
  return params;
}

async function loadFilterOptions(signal: AbortSignal) {
  const [prompts, failureTags] = await Promise.all([
    api.listPrompts(signal),
    api.listFailureTags(signal),
  ]);
  return { promptVersions: prompts.map((prompt) => prompt.version), failureTags };
}

function traceTitle(trace: TraceSummary): string {
  return trace.case_id ?? (trace.subject || trace.body_preview);
}

export function TracesPage() {
  const { traceId } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();

  const queryString = params.toString();
  const page = Math.max(0, Number(params.get("page") ?? "0") || 0);

  const options = useAsync(loadFilterOptions);
  const loadTraces = useCallback(
    (signal: AbortSignal) =>
      api.listTraces(
        {
          ...readFilters(new URLSearchParams(queryString)),
          limit: PAGE_SIZE,
          offset: page * PAGE_SIZE,
        },
        signal,
      ),
    [queryString, page],
  );
  const traces = useAsync(loadTraces);
  const listing = traces.data ?? traces.previous;

  function go(nextParams: URLSearchParams, nextTraceId: string | undefined) {
    const search = nextParams.toString();
    void navigate({
      pathname: nextTraceId ? `/traces/${nextTraceId}` : "/traces",
      search: search ? `?${search}` : "",
    });
  }

  function changeFilters(values: TraceFilterValues) {
    go(writeFilters(values), traceId);
  }

  function changePage(nextPage: number) {
    const next = new URLSearchParams(params);
    if (nextPage > 0) {
      next.set("page", String(nextPage));
    } else {
      next.delete("page");
    }
    go(next, traceId);
  }

  const total = listing?.total ?? 0;
  const firstRow = total === 0 ? 0 : page * PAGE_SIZE + 1;
  const lastRow = Math.min(total, (page + 1) * PAGE_SIZE);

  return (
    <div className="page">
      <header className="page__header">
        <h1>Trace inspector</h1>
        <p>
          Every pipeline call is recorded with its input, prompt version, model, structured output,
          latency, token counts, estimated cost and failure tags. Eval traces also carry each
          grader's verdict.
        </p>
      </header>

      <Panel>
        <TraceFilters
          // Remount when the URL's search text changes so the input reflects it.
          key={params.get("q") ?? ""}
          values={readFilters(params)}
          promptVersions={options.data?.promptVersions ?? []}
          failureTags={options.data?.failureTags ?? []}
          onChange={changeFilters}
        />
      </Panel>

      <div className="traces">
        <Panel className="traces__list" title="Traces">
          {traces.error && <ErrorState error={traces.error} onRetry={traces.reload} />}
          {!listing && traces.loading && <LoadingState label="Loading traces" />}
          {listing?.items.length === 0 && (
            <EmptyState title="No traces match">
              Run a request in the playground or run the eval CLI to record traces.
            </EmptyState>
          )}
          {listing && listing.items.length > 0 && (
            <>
              <ul className="trace-list" aria-busy={traces.loading}>
                {listing.items.map((trace) => (
                  <li key={trace.id}>
                    <button
                      type="button"
                      className={trace.id === traceId ? "trace-row trace-row--active" : "trace-row"}
                      aria-current={trace.id === traceId ? "true" : undefined}
                      onClick={() => {
                        go(params, trace.id);
                      }}
                    >
                      <span className="trace-row__top">
                        <span className="trace-row__title">{traceTitle(trace)}</span>
                        <StatusBadge status={trace.status} />
                      </span>
                      <span className="trace-row__meta">
                        <Badge>{humanize(trace.source)}</Badge>
                        <span>{trace.prompt_version}</span>
                        {trace.category && <span>{humanize(trace.category)}</span>}
                        {trace.priority && <PriorityBadge priority={trace.priority} />}
                        {trace.escalate && <Badge tone="warn">Escalated</Badge>}
                      </span>
                      <span className="trace-row__meta muted">
                        <span>{formatDateTime(trace.created_at)}</span>
                        <span>{formatMs(trace.latency_ms)}</span>
                        <span>{formatUsd(trace.cost_usd)}</span>
                      </span>
                      {trace.failure_tags.length > 0 && <FailureTags tags={trace.failure_tags} />}
                    </button>
                  </li>
                ))}
              </ul>
              <nav className="pagination" aria-label="Trace pages">
                <span className="muted">
                  {firstRow}-{lastRow} of {total}
                </span>
                <div className="button-row">
                  <button
                    type="button"
                    className="button button--ghost"
                    disabled={page === 0}
                    onClick={() => {
                      changePage(page - 1);
                    }}
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    className="button button--ghost"
                    disabled={lastRow >= total}
                    onClick={() => {
                      changePage(page + 1);
                    }}
                  >
                    Next
                  </button>
                </div>
              </nav>
            </>
          )}
        </Panel>

        <Panel className="traces__detail">
          {traceId ? (
            <TraceDetail key={traceId} traceId={traceId} />
          ) : (
            <EmptyState title="Select a trace">
              Choose a trace from the list to inspect its input, output, metrics and grader details.
            </EmptyState>
          )}
        </Panel>
      </div>
    </div>
  );
}
