import { useState } from "react";
import { Link } from "react-router-dom";

import type { CaseTransition, EvalRunDetail, TransitionStatus } from "../../api/types";
import type { BadgeTone } from "../../components/Badge";
import { Badge, PassBadge } from "../../components/Badge";
import { FailureTags } from "../../components/FailureTags";
import { GraderResults } from "../../components/GraderResults";
import { Panel } from "../../components/Panel";
import { EmptyState } from "../../components/States";
import { humanize, shortId } from "../../lib/format";

type StatusFilter = "failing" | "all" | TransitionStatus;

const STATUS_LABELS: Record<TransitionStatus, string> = {
  regressed: "Regressed",
  still_failing: "Still failing",
  fixed: "Fixed",
  still_passing: "Still passing",
};

const STATUS_TONES: Record<TransitionStatus, BadgeTone> = {
  regressed: "bad",
  still_failing: "warn",
  fixed: "good",
  still_passing: "neutral",
};

function matchesStatus(filter: StatusFilter, status: TransitionStatus): boolean {
  switch (filter) {
    case "all":
      return true;
    case "failing":
      return status === "regressed" || status === "still_failing";
    case "regressed":
    case "still_failing":
    case "fixed":
    case "still_passing":
      return status === filter;
    default: {
      const exhaustive: never = filter;
      return exhaustive;
    }
  }
}

interface CaseExplorerProps {
  cases: CaseTransition[];
  counts: Record<TransitionStatus, number>;
  baseline: EvalRunDetail;
  candidate: EvalRunDetail;
  tagFilter: string | null;
  onClearTagFilter: () => void;
}

export function CaseExplorer({
  cases,
  counts,
  baseline,
  candidate,
  tagFilter,
  onClearTagFilter,
}: CaseExplorerProps) {
  const failingCount = counts.regressed + counts.still_failing;
  const [statusFilter, setStatusFilter] = useState<StatusFilter>(
    failingCount > 0 ? "failing" : "all",
  );
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const filters: { key: StatusFilter; label: string; count: number }[] = [
    { key: "failing", label: "Failing", count: failingCount },
    { key: "regressed", label: STATUS_LABELS.regressed, count: counts.regressed },
    { key: "still_failing", label: STATUS_LABELS.still_failing, count: counts.still_failing },
    { key: "fixed", label: STATUS_LABELS.fixed, count: counts.fixed },
    { key: "still_passing", label: STATUS_LABELS.still_passing, count: counts.still_passing },
    { key: "all", label: "All", count: cases.length },
  ];

  const visible = cases.filter(
    (item) =>
      matchesStatus(statusFilter, item.status) &&
      (tagFilter === null ||
        item.candidate_tags.includes(tagFilter) ||
        item.baseline_tags.includes(tagFilter)),
  );
  const selected = visible.find((item) => item.case_id === selectedId) ?? null;

  return (
    <Panel
      title="Cases"
      description="Select a case to see each grader's verdict and open its traces."
    >
      <div className="toolbar">
        <div className="segmented" role="group" aria-label="Filter cases by status">
          {filters.map((filter) => (
            <button
              key={filter.key}
              type="button"
              className={
                filter.key === statusFilter ? "segmented__item is-active" : "segmented__item"
              }
              aria-pressed={filter.key === statusFilter}
              onClick={() => {
                setStatusFilter(filter.key);
              }}
            >
              {filter.label} <span className="segmented__count">{filter.count}</span>
            </button>
          ))}
        </div>
        {tagFilter !== null && (
          <button type="button" className="chip chip--active" onClick={onClearTagFilter}>
            Tag: {tagFilter} <span aria-hidden="true">×</span>
            <span className="sr-only">Clear tag filter</span>
          </button>
        )}
      </div>

      {visible.length === 0 ? (
        <EmptyState title="No cases match these filters" />
      ) : (
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Case</th>
                <th scope="col">Category</th>
                <th scope="col">Change</th>
                <th scope="col">Baseline</th>
                <th scope="col">Candidate</th>
                <th scope="col">Candidate failure tags</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((item) => (
                <tr
                  key={item.case_id}
                  className={item.case_id === selectedId ? "is-selected" : undefined}
                >
                  <th scope="row">
                    <button
                      type="button"
                      className="link link--button"
                      aria-expanded={item.case_id === selectedId}
                      onClick={() => {
                        setSelectedId(item.case_id === selectedId ? null : item.case_id);
                      }}
                    >
                      {item.case_id}
                    </button>
                  </th>
                  <td>{humanize(item.category)}</td>
                  <td>
                    <Badge tone={STATUS_TONES[item.status]}>{STATUS_LABELS[item.status]}</Badge>
                  </td>
                  <td>
                    <PassBadge passed={item.baseline_passed} />
                  </td>
                  <td>
                    <PassBadge passed={item.candidate_passed} />
                  </td>
                  <td>
                    <FailureTags tags={item.candidate_tags} emptyLabel="-" />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {selected && <CaseDetail transition={selected} baseline={baseline} candidate={candidate} />}
    </Panel>
  );
}

interface CaseDetailProps {
  transition: CaseTransition;
  baseline: EvalRunDetail;
  candidate: EvalRunDetail;
}

function CaseDetail({ transition, baseline, candidate }: CaseDetailProps) {
  const sides = [
    { role: "Candidate", run: candidate, traceId: transition.candidate_trace_id },
    { role: "Baseline", run: baseline, traceId: transition.baseline_trace_id },
  ];
  return (
    <section className="case-detail" aria-label={`Case ${transition.case_id}`}>
      <header className="case-detail__header">
        <h3>{transition.case_id}</h3>
        <p>{transition.description}</p>
      </header>
      <div className="case-detail__sides">
        {sides.map(({ role, run, traceId }) => {
          const result = run.cases.find((item) => item.case_id === transition.case_id);
          return (
            <div key={role} className="case-detail__side">
              <div className="case-detail__side-header">
                <h4>
                  {role}: {run.prompt_version}
                </h4>
                {result && <PassBadge passed={result.passed} />}
                <Link className="link" to={`/traces/${traceId}`}>
                  Open trace {shortId(traceId)}
                </Link>
              </div>
              {result ? (
                <GraderResults results={result.grader_results} />
              ) : (
                <p className="muted">This run has no result for the case.</p>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
