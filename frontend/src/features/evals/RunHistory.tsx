import type { EvalRun } from "../../api/types";
import { Badge } from "../../components/Badge";
import { Panel } from "../../components/Panel";
import { formatDateTime, formatMs, formatPercent, formatUsd, shortId } from "../../lib/format";

interface RunHistoryProps {
  runs: EvalRun[];
  baselineId: string | null;
  candidateId: string | null;
  onSelect: (baselineId: string, candidateId: string) => void;
}

export function RunHistory({ runs, baselineId, candidateId, onSelect }: RunHistoryProps) {
  return (
    <Panel title="Run history" description="Every persisted eval run, newest first.">
      <div className="table-scroll">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Run</th>
              <th scope="col">Prompt</th>
              <th scope="col">Model</th>
              <th scope="col" className="numeric">
                Pass rate
              </th>
              <th scope="col" className="numeric">
                Escalation recall
              </th>
              <th scope="col" className="numeric">
                p95 latency
              </th>
              <th scope="col" className="numeric">
                Mean cost
              </th>
              <th scope="col">Compare as</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => {
              const isBaseline = run.id === baselineId;
              const isCandidate = run.id === candidateId;
              return (
                <tr key={run.id}>
                  <th scope="row">
                    <span className="mono">{shortId(run.id)}</span>
                    <span className="muted"> · {formatDateTime(run.created_at)}</span>
                  </th>
                  <td>
                    {run.prompt_version} {isBaseline && <Badge>Baseline</Badge>}{" "}
                    {isCandidate && <Badge tone="info">Candidate</Badge>}
                  </td>
                  <td>
                    {run.provider}/{run.model}
                  </td>
                  <td className="numeric">
                    {formatPercent(run.summary.pass_rate)}{" "}
                    <span className="muted">
                      ({run.summary.passed_cases}/{run.summary.total_cases})
                    </span>
                  </td>
                  <td className="numeric">{formatPercent(run.summary.escalation.recall)}</td>
                  <td className="numeric">{formatMs(run.summary.latency.p95_ms)}</td>
                  <td className="numeric">{formatUsd(run.summary.cost.mean_usd)}</td>
                  <td>
                    <div className="button-row">
                      <button
                        type="button"
                        className="button button--ghost"
                        disabled={isBaseline}
                        aria-label={`Use run ${shortId(run.id)} as baseline`}
                        onClick={() => {
                          onSelect(run.id, candidateId ?? run.id);
                        }}
                      >
                        Baseline
                      </button>
                      <button
                        type="button"
                        className="button button--ghost"
                        disabled={isCandidate}
                        aria-label={`Use run ${shortId(run.id)} as candidate`}
                        onClick={() => {
                          onSelect(baselineId ?? run.id, run.id);
                        }}
                      >
                        Candidate
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
