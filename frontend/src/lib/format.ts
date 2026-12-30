import type { MetricDelta, MetricUnit } from "../api/types";

const NOT_AVAILABLE = "n/a";

const integerFormat = new Intl.NumberFormat("en-AU", { maximumFractionDigits: 0 });
const decimalFormat = new Intl.NumberFormat("en-AU", { maximumFractionDigits: 2 });
const dateTimeFormat = new Intl.DateTimeFormat("en-AU", {
  day: "2-digit",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

export function formatPercent(value: number | null | undefined, digits = 1): string {
  return value == null ? NOT_AVAILABLE : `${(value * 100).toFixed(digits)}%`;
}

export function formatPoints(delta: number | null | undefined): string {
  if (delta == null) {
    return NOT_AVAILABLE;
  }
  const points = delta * 100;
  return `${points >= 0 ? "+" : ""}${points.toFixed(1)} pts`;
}

export function formatMs(value: number | null | undefined): string {
  return value == null ? NOT_AVAILABLE : `${integerFormat.format(Math.round(value))} ms`;
}

/** Request costs are fractions of a cent, so small values keep six decimal places. */
export function formatUsd(value: number | null | undefined): string {
  if (value == null) {
    return NOT_AVAILABLE;
  }
  return Math.abs(value) < 0.01 ? `$${value.toFixed(6)}` : `$${value.toFixed(4)}`;
}

export function formatInteger(value: number | null | undefined): string {
  return value == null ? NOT_AVAILABLE : integerFormat.format(value);
}

/** Groups thousands and keeps up to two decimals, so 1240.5 reads as 1,240.5. */
export function formatNumber(value: number): string {
  return decimalFormat.format(value);
}

export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : dateTimeFormat.format(date);
}

export function formatMetricValue(unit: MetricUnit, value: number | null): string {
  if (value === null) {
    return NOT_AVAILABLE;
  }
  switch (unit) {
    case "ratio":
      return formatPercent(value);
    case "ms":
      return formatMs(value);
    case "usd":
      return formatUsd(value);
    case "score":
      return value.toFixed(3);
    default: {
      const exhaustive: never = unit;
      return exhaustive;
    }
  }
}

export function formatMetricDelta(unit: MetricUnit, delta: number | null): string {
  if (delta === null) {
    return NOT_AVAILABLE;
  }
  const sign = delta >= 0 ? "+" : "-";
  const magnitude = Math.abs(delta);
  switch (unit) {
    case "ratio":
      return formatPoints(delta);
    case "ms":
      return `${sign}${integerFormat.format(Math.round(magnitude))} ms`;
    case "usd":
      return `${sign}$${magnitude.toFixed(6)}`;
    case "score":
      return `${sign}${magnitude.toFixed(3)}`;
    default: {
      const exhaustive: never = unit;
      return exhaustive;
    }
  }
}

export type Tone = "good" | "bad" | "neutral";

/** Whether a change is an improvement, given which direction is better for the metric. */
export function deltaTone(metric: Pick<MetricDelta, "delta" | "higher_is_better">): Tone {
  if (metric.delta === null || Math.abs(metric.delta) < 1e-9) {
    return "neutral";
  }
  return metric.delta > 0 === metric.higher_is_better ? "good" : "bad";
}

/** "route_to_billing" becomes "Route to billing". */
export function humanize(identifier: string): string {
  const text = identifier.replaceAll("_", " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function shortId(id: string): string {
  return id.slice(0, 8);
}
