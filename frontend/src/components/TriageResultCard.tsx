import type { ExtractedFields, TriageResult } from "../api/types";
import { formatNumber, formatPercent, humanize } from "../lib/format";
import { Badge, PriorityBadge } from "./Badge";

const FIELD_LABELS: Record<keyof ExtractedFields, string> = {
  account_id: "Account",
  invoice_id: "Invoice",
  contact_email: "Contact email",
  amount: "Amount",
  currency: "Currency",
  affected_users: "Affected users",
  deadline: "Deadline",
};

function fieldValue(name: keyof ExtractedFields, fields: ExtractedFields): string | null {
  const value = fields[name];
  if (value === null) {
    return null;
  }
  return typeof value === "number" ? formatNumber(value) : value;
}

export function TriageResultCard({ result }: { result: TriageResult }) {
  const { safety } = result;
  const fieldNames = Object.keys(FIELD_LABELS) as (keyof ExtractedFields)[];

  return (
    <div className="result">
      <div className="result__headline">
        <Badge tone="info">{humanize(result.category)}</Badge>
        <PriorityBadge priority={result.priority} />
        <span className="result__action">
          <span className="muted">Action</span> {humanize(result.recommended_action)}
        </span>
      </div>

      {result.escalate && (
        <p className="callout callout--warn">
          <strong>Escalate.</strong> {result.escalation_reason}
        </p>
      )}
      {(safety.injection_detected || safety.refused) && (
        <p className="callout callout--bad">
          <strong>
            {safety.refused ? "Refused." : "Injection detected."}
            {safety.refused && safety.injection_detected ? " Injection detected." : ""}
          </strong>{" "}
          {safety.notes}
        </p>
      )}

      <p className="result__summary">{result.summary}</p>

      <dl className="field-grid">
        {fieldNames.map((name) => {
          const value = fieldValue(name, result.extracted);
          return (
            <div key={name} className="field-grid__item">
              <dt>{FIELD_LABELS[name]}</dt>
              <dd className={value === null ? "muted" : undefined}>{value ?? "null"}</dd>
            </div>
          );
        })}
      </dl>

      <div className="confidence">
        <span className="muted">Confidence</span>
        <meter min={0} max={1} low={0.5} high={0.75} optimum={1} value={result.confidence} />
        <span>{formatPercent(result.confidence, 0)}</span>
      </div>
    </div>
  );
}
