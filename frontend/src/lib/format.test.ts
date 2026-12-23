import { describe, expect, it } from "vitest";

import {
  deltaTone,
  formatInteger,
  formatMetricDelta,
  formatMetricValue,
  formatMs,
  formatNumber,
  formatPercent,
  formatPoints,
  formatUsd,
  humanize,
  shortId,
} from "./format";

describe("format", () => {
  it("formats ratios as percentages and deltas as points", () => {
    expect(formatPercent(0.9032)).toBe("90.3%");
    expect(formatPercent(1, 0)).toBe("100%");
    expect(formatPercent(null)).toBe("n/a");
    expect(formatPoints(0.2258)).toBe("+22.6 pts");
    expect(formatPoints(-0.387)).toBe("-38.7 pts");
    expect(formatPoints(0)).toBe("+0.0 pts");
    expect(formatPoints(null)).toBe("n/a");
  });

  it("formats latency, counts and amounts", () => {
    expect(formatMs(1312.4)).toBe("1,312 ms");
    expect(formatMs(undefined)).toBe("n/a");
    expect(formatInteger(1252)).toBe("1,252");
    expect(formatNumber(1240.5)).toBe("1,240.5");
    expect(formatNumber(1800)).toBe("1,800");
  });

  it("keeps sub-cent precision for request costs", () => {
    expect(formatUsd(0.0007184)).toBe("$0.000718");
    expect(formatUsd(0.0228)).toBe("$0.0228");
    expect(formatUsd(null)).toBe("n/a");
  });

  it("formats metric values and deltas by unit", () => {
    expect(formatMetricValue("ratio", 0.516)).toBe("51.6%");
    expect(formatMetricValue("ms", 1161)).toBe("1,161 ms");
    expect(formatMetricValue("usd", 0.000561)).toBe("$0.000561");
    expect(formatMetricValue("score", 0.8754)).toBe("0.875");
    expect(formatMetricValue("score", null)).toBe("n/a");

    expect(formatMetricDelta("ratio", -0.387)).toBe("-38.7 pts");
    expect(formatMetricDelta("ms", -151)).toBe("-151 ms");
    expect(formatMetricDelta("ms", 70)).toBe("+70 ms");
    expect(formatMetricDelta("usd", -0.000173)).toBe("-$0.000173");
    expect(formatMetricDelta("score", 0.109)).toBe("+0.109");
    expect(formatMetricDelta("usd", null)).toBe("n/a");
  });

  it("judges a delta by the direction that is better for the metric", () => {
    expect(deltaTone({ delta: 0.1, higher_is_better: true })).toBe("good");
    expect(deltaTone({ delta: -0.1, higher_is_better: true })).toBe("bad");
    expect(deltaTone({ delta: 70, higher_is_better: false })).toBe("bad");
    expect(deltaTone({ delta: -70, higher_is_better: false })).toBe("good");
    expect(deltaTone({ delta: 0, higher_is_better: true })).toBe("neutral");
    expect(deltaTone({ delta: null, higher_is_better: false })).toBe("neutral");
  });

  it("humanises identifiers and shortens ids", () => {
    expect(humanize("route_to_billing")).toBe("Route to billing");
    expect(humanize("p95_latency")).toBe("P95 latency");
    expect(shortId("0db260264d7d4c38b98855588c8d89e9")).toBe("0db26026");
  });
});
