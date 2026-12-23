import type {
  CategoryDelta,
  Comparison,
  GateCheck,
  MetricDelta,
  TaxonomyDelta,
} from "../../api/types";
import { Badge, PassBadge } from "../../components/Badge";
import { Panel } from "../../components/Panel";
import {
  deltaTone,
  formatMetricDelta,
  formatMetricValue,
  formatPercent,
  formatPoints,
  humanize,
} from "../../lib/format";

interface GateVerdictProps {
  comparison: Comparison;
  persisted: boolean;
}

export function GateVerdict({ comparison, persisted }: GateVerdictProps) {
  const { baseline, candidate, passed, checks } = comparison;
  const failed = checks.filter((check) => !check.passed).length;
  return (
    <section
      className={passed ? "verdict verdict--pass" : "verdict verdict--fail"}
      aria-label="Gate verdict"
    >
      <div className="verdict__summary">
        <span className="verdict__label">{passed ? "Gate passed" : "Gate failed"}</span>
        <p>
          <strong>{candidate.prompt_version}</strong> against baseline{" "}
          <strong>{baseline.prompt_version}</strong> on {candidate.dataset_name}@
          {candidate.dataset_sha} ({candidate.summary.total_cases} cases, {candidate.provider}/
          {candidate.model}, judge {candidate.judge}).{" "}
          {passed
            ? "No regression beyond the configured thresholds."
            : `${failed} of ${checks.length} checks failed.`}
        </p>
        <p className="verdict__source">
          {persisted
            ? "Verdict recorded by the eval CLI with the thresholds it was run with."
            : "Computed on request with default thresholds. No CLI verdict is recorded for this pair."}
        </p>
      </div>
      <GateChecks checks={checks} />
    </section>
  );
}

function GateChecks({ checks }: { checks: GateCheck[] }) {
  return (
    <ul className="check-list">
      {checks.map((check) => (
        <li key={check.name} className="check-list__item">
          <PassBadge passed={check.passed} />
          <span className="check-list__name">{humanize(check.name)}</span>
          <span className="check-list__detail">{check.detail}</span>
        </li>
      ))}
    </ul>
  );
}

export function MetricCards({ metrics }: { metrics: MetricDelta[] }) {
  return (
    <div className="metric-cards">
      {metrics.map((metric) => {
        const tone = deltaTone(metric);
        return (
          <article key={metric.key} className="metric-card" aria-label={metric.label}>
            <h3 className="metric-card__label">{metric.label}</h3>
            <p className="metric-card__value">{formatMetricValue(metric.unit, metric.candidate)}</p>
            <p className="metric-card__footer">
              <span className={`delta delta--${tone}`}>
                {formatMetricDelta(metric.unit, metric.delta)}
              </span>
              <span className="muted">from {formatMetricValue(metric.unit, metric.baseline)}</span>
            </p>
          </article>
        );
      })}
    </div>
  );
}

function RateBar({ label, rate }: { label: string; rate: number }) {
  return (
    <div className="rate-bar">
      <span className="rate-bar__label">{label}</span>
      <span className="rate-bar__track" aria-hidden="true">
        <span className="rate-bar__fill" style={{ width: `${rate * 100}%` }} />
      </span>
      <span className="rate-bar__value">{formatPercent(rate, 0)}</span>
    </div>
  );
}

export function CategoryBreakdown({ categories }: { categories: CategoryDelta[] }) {
  return (
    <Panel
      title="Pass rate by category"
      description="Baseline against candidate per case category."
    >
      <ul className="category-list">
        {categories.map((item) => {
          const tone = deltaTone({ delta: item.delta, higher_is_better: true });
          return (
            <li key={item.category} className="category-list__item">
              <div className="category-list__heading">
                <strong>{humanize(item.category)}</strong>
                <span className="muted">{item.total} cases</span>
                <span className={`delta delta--${tone}`}>{formatPoints(item.delta)}</span>
              </div>
              <div className="rate-bars rate-bars--baseline">
                <RateBar label="Baseline" rate={item.baseline_pass_rate} />
              </div>
              <div className="rate-bars rate-bars--candidate">
                <RateBar label="Candidate" rate={item.candidate_pass_rate} />
              </div>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

function signed(value: number): string {
  return value > 0 ? `+${value}` : String(value);
}

interface TaxonomyTableProps {
  taxonomy: TaxonomyDelta[];
  activeTag: string | null;
  onSelectTag: (tag: string | null) => void;
}

export function TaxonomyTable({ taxonomy, activeTag, onSelectTag }: TaxonomyTableProps) {
  return (
    <Panel
      title="Failure taxonomy"
      description="Cases carrying each failure tag. Select a tag to filter the case list."
    >
      {taxonomy.length === 0 ? (
        <p className="muted">Neither run produced a failure tag.</p>
      ) : (
        <table className="table table--compact">
          <thead>
            <tr>
              <th scope="col">Tag</th>
              <th scope="col" className="numeric">
                Baseline
              </th>
              <th scope="col" className="numeric">
                Candidate
              </th>
              <th scope="col" className="numeric">
                Delta
              </th>
            </tr>
          </thead>
          <tbody>
            {taxonomy.map((item) => {
              const tone = deltaTone({ delta: item.delta, higher_is_better: false });
              const active = item.tag === activeTag;
              return (
                <tr key={item.tag} className={active ? "is-selected" : undefined}>
                  <th scope="row">
                    <button
                      type="button"
                      className="tag tag--button"
                      aria-pressed={active}
                      onClick={() => {
                        onSelectTag(active ? null : item.tag);
                      }}
                    >
                      {item.tag}
                    </button>
                  </th>
                  <td className="numeric">{item.baseline}</td>
                  <td className="numeric">{item.candidate}</td>
                  <td className="numeric">
                    <span className={`delta delta--${tone}`}>{signed(item.delta)}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

export function RunFacts({ comparison }: { comparison: Comparison }) {
  const rows = [
    { role: "Baseline", run: comparison.baseline },
    { role: "Candidate", run: comparison.candidate },
  ];
  return (
    <div className="run-facts">
      {rows.map(({ role, run }) => (
        <div key={role} className="run-facts__item">
          <Badge>{role}</Badge>
          <strong>{run.prompt_version}</strong>
          <span className="muted">
            prompt {run.prompt_sha} · run {run.id.slice(0, 8)}
            {run.git_sha ? ` · git ${run.git_sha}` : ""}
          </span>
        </div>
      ))}
    </div>
  );
}
