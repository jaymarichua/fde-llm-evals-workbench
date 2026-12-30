import type { ComparisonRecord, EvalRun } from "../../api/types";
import { formatDateTime, formatPercent, shortId } from "../../lib/format";

interface RunPickerProps {
  runs: EvalRun[];
  verdicts: ComparisonRecord[];
  baselineId: string | null;
  candidateId: string | null;
  onSelect: (baselineId: string, candidateId: string) => void;
}

function runLabel(run: EvalRun): string {
  return `${run.prompt_version} · ${formatPercent(run.summary.pass_rate)} · ${formatDateTime(
    run.created_at,
  )} · ${shortId(run.id)}`;
}

export function RunPicker({ runs, verdicts, baselineId, candidateId, onSelect }: RunPickerProps) {
  const fallback = runs[0]?.id ?? "";

  return (
    <div className="run-picker">
      <label className="field">
        <span className="field__label">Baseline run</span>
        <select
          value={baselineId ?? ""}
          onChange={(event) => {
            onSelect(event.target.value, candidateId ?? fallback);
          }}
        >
          {runs.map((run) => (
            <option key={run.id} value={run.id}>
              {runLabel(run)}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        <span className="field__label">Candidate run</span>
        <select
          value={candidateId ?? ""}
          onChange={(event) => {
            onSelect(baselineId ?? fallback, event.target.value);
          }}
        >
          {runs.map((run) => (
            <option key={run.id} value={run.id}>
              {runLabel(run)}
            </option>
          ))}
        </select>
      </label>

      {verdicts.length > 0 && (
        <div className="field run-picker__verdicts">
          <span className="field__label">Recorded gate verdicts</span>
          <ul className="verdict-list">
            {verdicts.map((verdict) => {
              const active =
                verdict.baseline_run_id === baselineId && verdict.candidate_run_id === candidateId;
              return (
                <li key={verdict.id}>
                  <button
                    type="button"
                    className={active ? "chip chip--active" : "chip"}
                    aria-pressed={active}
                    onClick={() => {
                      onSelect(verdict.baseline_run_id, verdict.candidate_run_id);
                    }}
                  >
                    <span
                      className={verdict.passed ? "dot dot--good" : "dot dot--bad"}
                      aria-hidden="true"
                    />
                    {verdict.baseline_prompt_version} → {verdict.candidate_prompt_version}
                    <span className="chip__meta">{verdict.passed ? "pass" : "fail"}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
