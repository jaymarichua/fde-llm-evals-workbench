import { useCallback } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import type { TraceRecord } from "../../api/types";
import { Badge, StatusBadge } from "../../components/Badge";
import { FailureTags } from "../../components/FailureTags";
import { GraderResults } from "../../components/GraderResults";
import { JsonBlock } from "../../components/JsonBlock";
import { ErrorState, LoadingState } from "../../components/States";
import { TraceMetrics } from "../../components/TraceMetrics";
import { TriageResultCard } from "../../components/TriageResultCard";
import { useAsync } from "../../hooks/useAsync";
import { formatDateTime, humanize } from "../../lib/format";

export function TraceDetail({ traceId }: { traceId: string }) {
  const load = useCallback((signal: AbortSignal) => api.getTrace(traceId, signal), [traceId]);
  const trace = useAsync(load);

  if (trace.error) {
    return <ErrorState error={trace.error} onRetry={trace.reload} />;
  }
  if (!trace.data) {
    return <LoadingState label="Loading trace" />;
  }
  return <TraceView trace={trace.data} />;
}

function TraceView({ trace }: { trace: TraceRecord }) {
  const { input } = trace;
  return (
    <article className="trace-detail" aria-label={`Trace ${trace.id}`}>
      <header className="trace-detail__header">
        <div>
          <h2 className="mono">{trace.id}</h2>
          <p className="muted">{formatDateTime(trace.created_at)}</p>
        </div>
        <div className="trace-detail__badges">
          <Badge>{humanize(trace.source)}</Badge>
          <StatusBadge status={trace.status} />
        </div>
      </header>

      {trace.eval_run_id && (
        <p className="trace-detail__context">
          Eval case <strong>{trace.case_id}</strong>.{" "}
          <Link className="link" to={`/traces?eval_run_id=${trace.eval_run_id}`}>
            Show all traces from this eval run
          </Link>
        </p>
      )}

      <TraceMetrics trace={trace} />

      <section className="trace-detail__section">
        <h3>Input</h3>
        <dl className="kv">
          <div>
            <dt>Subject</dt>
            <dd className={input.subject ? undefined : "muted"}>{input.subject || "(none)"}</dd>
          </div>
          <div>
            <dt>Channel</dt>
            <dd>{humanize(input.channel)}</dd>
          </div>
          <div>
            <dt>Customer tier</dt>
            <dd>{humanize(input.customer_tier)}</dd>
          </div>
        </dl>
        <p className="request-body">{input.body}</p>
      </section>

      <section className="trace-detail__section">
        <h3>Output</h3>
        {trace.output ? (
          <TriageResultCard result={trace.output} />
        ) : (
          <p className="callout callout--bad">
            <strong>No usable output.</strong> {trace.error}
          </p>
        )}
      </section>

      <section className="trace-detail__section">
        <h3>Failure tags</h3>
        <FailureTags tags={trace.failure_tags} />
      </section>

      {trace.grader_results && (
        <section className="trace-detail__section">
          <h3>Grader details</h3>
          <GraderResults results={trace.grader_results} />
        </section>
      )}

      <section className="trace-detail__section">
        {trace.output && <JsonBlock label="Structured output (JSON)" value={trace.output} />}
        {trace.raw_output !== null && (
          <JsonBlock label="Raw model output" value={trace.raw_output} />
        )}
        <JsonBlock label="Input (JSON)" value={trace.input} />
      </section>
    </article>
  );
}
