import { Link } from "react-router-dom";

import type { TraceRecord } from "../../api/types";
import { StatusBadge } from "../../components/Badge";
import { FailureTags } from "../../components/FailureTags";
import { JsonBlock } from "../../components/JsonBlock";
import { ErrorState, LoadingState } from "../../components/States";
import { TraceMetrics } from "../../components/TraceMetrics";
import { TriageResultCard } from "../../components/TriageResultCard";

export type RunState =
  | { version: string; status: "pending" }
  | { version: string; status: "done"; trace: TraceRecord }
  | { version: string; status: "error"; error: Error };

function CompletedRun({ trace }: { trace: TraceRecord }) {
  return (
    <>
      <TraceMetrics trace={trace} />
      {trace.output ? (
        <TriageResultCard result={trace.output} />
      ) : (
        <div className="callout callout--bad">
          <strong>No usable output.</strong> {trace.error}
          <div className="callout__tags">
            <FailureTags tags={trace.failure_tags} />
          </div>
        </div>
      )}
      <JsonBlock
        label={trace.output ? "Structured output (JSON)" : "Raw model output"}
        value={trace.output ?? trace.raw_output ?? ""}
      />
      <Link className="link" to={`/traces/${trace.id}`}>
        Open trace {trace.id.slice(0, 8)} in the inspector
      </Link>
    </>
  );
}

export function ResultColumn({ run }: { run: RunState }) {
  return (
    <article className="panel result-column" aria-label={`Result for ${run.version}`}>
      <header className="panel__header">
        <h2 className="panel__title">{run.version}</h2>
        {run.status === "done" && <StatusBadge status={run.trace.status} />}
      </header>
      {run.status === "pending" && <LoadingState label="Running" />}
      {run.status === "error" && <ErrorState error={run.error} />}
      {run.status === "done" && <CompletedRun trace={run.trace} />}
    </article>
  );
}
