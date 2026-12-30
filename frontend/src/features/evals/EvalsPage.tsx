import { useCallback, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "../../api/client";
import type { ComparisonRecord, EvalRun } from "../../api/types";
import { Panel } from "../../components/Panel";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { useAsync } from "../../hooks/useAsync";
import { CaseExplorer } from "./CaseExplorer";
import {
  CategoryBreakdown,
  GateVerdict,
  MetricCards,
  RunFacts,
  TaxonomyTable,
} from "./ComparisonView";
import { RunHistory } from "./RunHistory";
import { RunPicker } from "./RunPicker";

interface Selection {
  baselineId: string | null;
  candidateId: string | null;
}

/** Without an explicit choice, show the latest recorded verdict, else the two newest runs. */
function defaultSelection(runs: EvalRun[], verdicts: ComparisonRecord[]): Selection {
  const latestVerdict = verdicts[0];
  if (latestVerdict) {
    return {
      baselineId: latestVerdict.baseline_run_id,
      candidateId: latestVerdict.candidate_run_id,
    };
  }
  const [newest, previous] = runs;
  return { baselineId: (previous ?? newest)?.id ?? null, candidateId: newest?.id ?? null };
}

async function loadOverview(signal: AbortSignal) {
  const [runs, verdicts] = await Promise.all([api.listRuns(signal), api.listComparisons(signal)]);
  return { runs, verdicts };
}

export function EvalsPage() {
  const overview = useAsync(loadOverview);
  const [params, setParams] = useSearchParams();
  const [tagFilter, setTagFilter] = useState<string | null>(null);

  const fallback = overview.data
    ? defaultSelection(overview.data.runs, overview.data.verdicts)
    : { baselineId: null, candidateId: null };
  const baselineId = params.get("baseline") ?? fallback.baselineId;
  const candidateId = params.get("candidate") ?? fallback.candidateId;

  const loadComparison = useCallback(
    async (signal: AbortSignal) => {
      if (!baselineId || !candidateId) {
        return null;
      }
      const [response, baseline, candidate] = await Promise.all([
        api.compare(baselineId, candidateId, signal),
        api.getRun(baselineId, signal),
        api.getRun(candidateId, signal),
      ]);
      return { ...response, baseline, candidate };
    },
    [baselineId, candidateId],
  );
  const detail = useAsync(loadComparison);

  function select(nextBaseline: string, nextCandidate: string) {
    setTagFilter(null);
    setParams({ baseline: nextBaseline, candidate: nextCandidate });
  }

  return (
    <div className="page">
      <header className="page__header">
        <h1>Eval runs and regression diff</h1>
        <p>
          Compare a candidate prompt version against a baseline on the golden dataset: the gate
          verdict, metric deltas, per-category pass rates, the failure taxonomy and every case that
          changed.
        </p>
      </header>

      {overview.loading && <LoadingState label="Loading eval runs" />}
      {overview.error && <ErrorState error={overview.error} onRetry={overview.reload} />}

      {overview.data?.runs.length === 0 && (
        <Panel>
          <EmptyState title="No eval runs yet">
            Run the gate from the repository root, then reload:
            <pre className="code">
              python -m evals.run --baseline triage-v2 --candidate triage-v3
            </pre>
          </EmptyState>
        </Panel>
      )}

      {overview.data && overview.data.runs.length > 0 && (
        <>
          <Panel>
            <RunPicker
              runs={overview.data.runs}
              verdicts={overview.data.verdicts}
              baselineId={baselineId}
              candidateId={candidateId}
              onSelect={select}
            />
          </Panel>

          {detail.loading && <LoadingState label="Comparing runs" />}
          {detail.error && <ErrorState error={detail.error} onRetry={detail.reload} />}
          {detail.data && (
            <>
              <GateVerdict comparison={detail.data.comparison} persisted={detail.data.persisted} />
              <RunFacts comparison={detail.data.comparison} />
              <MetricCards metrics={detail.data.comparison.metrics} />
              <div className="two-column">
                <CategoryBreakdown categories={detail.data.comparison.categories} />
                <TaxonomyTable
                  taxonomy={detail.data.comparison.taxonomy}
                  activeTag={tagFilter}
                  onSelectTag={setTagFilter}
                />
              </div>
              <CaseExplorer
                // Filters and selection belong to one pair of runs; reset them on change.
                key={`${detail.data.baseline.id}:${detail.data.candidate.id}`}
                cases={detail.data.comparison.cases}
                counts={detail.data.comparison.transition_counts}
                baseline={detail.data.baseline}
                candidate={detail.data.candidate}
                tagFilter={tagFilter}
                onClearTagFilter={() => {
                  setTagFilter(null);
                }}
              />
            </>
          )}

          <RunHistory
            runs={overview.data.runs}
            baselineId={baselineId}
            candidateId={candidateId}
            onSelect={select}
          />
        </>
      )}
    </div>
  );
}
