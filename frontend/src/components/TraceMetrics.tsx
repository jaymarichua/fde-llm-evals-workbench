import type { TraceRecord } from "../api/types";
import { formatInteger, formatMs, formatUsd } from "../lib/format";

type MetricsSource = Pick<
  TraceRecord,
  | "latency_ms"
  | "prompt_tokens"
  | "completion_tokens"
  | "cost_usd"
  | "model"
  | "provider"
  | "prompt_version"
  | "prompt_sha"
>;

export function TraceMetrics({ trace }: { trace: MetricsSource }) {
  const metrics: [label: string, value: string][] = [
    ["Latency", formatMs(trace.latency_ms)],
    ["Prompt tokens", formatInteger(trace.prompt_tokens)],
    ["Completion tokens", formatInteger(trace.completion_tokens)],
    ["Estimated cost", formatUsd(trace.cost_usd)],
    ["Model", `${trace.provider} / ${trace.model}`],
    ["Prompt", `${trace.prompt_version} (${trace.prompt_sha})`],
  ];
  return (
    <dl className="metric-strip">
      {metrics.map(([label, value]) => (
        <div key={label} className="metric-strip__item">
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
