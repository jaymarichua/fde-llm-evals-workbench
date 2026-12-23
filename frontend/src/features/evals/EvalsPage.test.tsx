import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../../api/client";
import type { EvalRunDetail } from "../../api/types";
import {
  BASELINE_DETAIL,
  BASELINE_RUN,
  CANDIDATE_DETAIL,
  CANDIDATE_RUN,
  OLDER_RUN,
  VERDICTS,
  makeComparison,
} from "../../test/fixtures";
import { renderWithRouter } from "../../test/render";
import { EvalsPage } from "./EvalsPage";

const RUN_DETAILS: Record<string, EvalRunDetail> = {
  [BASELINE_RUN.id]: BASELINE_DETAIL,
  [CANDIDATE_RUN.id]: CANDIDATE_DETAIL,
  [OLDER_RUN.id]: { ...OLDER_RUN, cases: [] },
};

function mockApi() {
  vi.spyOn(api, "listRuns").mockResolvedValue([CANDIDATE_RUN, BASELINE_RUN, OLDER_RUN]);
  vi.spyOn(api, "listComparisons").mockResolvedValue(VERDICTS);
  vi.spyOn(api, "getRun").mockImplementation((id) => {
    const run = RUN_DETAILS[id];
    return run ? Promise.resolve(run) : Promise.reject(new Error(`unknown run ${id}`));
  });
  return vi
    .spyOn(api, "compare")
    .mockResolvedValue({ persisted: true, comparison: makeComparison() });
}

async function renderEvals(route = "/evals") {
  renderWithRouter(<EvalsPage />, route);
  await screen.findByRole("region", { name: "Gate verdict" });
  return userEvent.setup();
}

function caseRows() {
  const table = screen.getByRole("columnheader", { name: "Change" }).closest("table");
  return within(table as HTMLTableElement)
    .getAllByRole("row")
    .slice(1)
    .map((row) => within(row).getAllByRole("rowheader")[0]?.textContent);
}

describe("EvalsPage", () => {
  let compare: ReturnType<typeof mockApi>;

  beforeEach(() => {
    compare = mockApi();
  });

  it("opens on the latest recorded gate verdict", async () => {
    await renderEvals();

    expect(compare).toHaveBeenCalledWith(BASELINE_RUN.id, CANDIDATE_RUN.id, expect.anything());
    const verdict = screen.getByRole("region", { name: "Gate verdict" });
    expect(within(verdict).getByText("Gate passed")).toBeInTheDocument();
    expect(within(verdict).getByText(/recorded by the eval CLI/)).toBeInTheDocument();
    expect(within(verdict).getByText(/Pass rate 50.0% -> 75.0%/)).toBeInTheDocument();
    expect(screen.getByLabelText("Baseline run")).toHaveValue(BASELINE_RUN.id);
    expect(screen.getByLabelText("Candidate run")).toHaveValue(CANDIDATE_RUN.id);
  });

  it("shows metric deltas coloured by whether the change is an improvement", async () => {
    await renderEvals();

    const passRate = screen.getByRole("article", { name: "Pass rate" });
    expect(within(passRate).getByText("75.0%")).toBeInTheDocument();
    expect(within(passRate).getByText("+25.0 pts")).toHaveClass("delta--good");
    expect(within(passRate).getByText("from 50.0%")).toBeInTheDocument();

    const latency = screen.getByRole("article", { name: "p95 latency" });
    expect(within(latency).getByText("1,312 ms")).toBeInTheDocument();
    expect(within(latency).getByText("+70 ms")).toHaveClass("delta--bad");

    const cost = screen.getByRole("article", { name: "Mean cost per request" });
    expect(within(cost).getByText("+$0.000187")).toHaveClass("delta--bad");
  });

  it("shows category pass rates and the failure taxonomy", async () => {
    await renderEvals();

    const safety = screen.getByText("Safety", { selector: "strong" }).closest("li");
    expect(within(safety as HTMLElement).getByText("+33.3 pts")).toBeInTheDocument();
    expect(within(safety as HTMLElement).getByText("33%")).toBeInTheDocument();
    expect(within(safety as HTMLElement).getByText("67%")).toBeInTheDocument();

    const row = screen.getByRole("button", { name: "missed_injection" }).closest("tr");
    expect(
      within(row as HTMLElement)
        .getAllByRole("cell")
        .map((cell) => cell.textContent),
    ).toEqual(["2", "1", "-1"]);
    expect(within(row as HTMLElement).getByText("-1")).toHaveClass("delta--good");
  });

  it("lists failing cases first and filters by status", async () => {
    const user = await renderEvals();

    expect(caseRows()).toEqual(["saf-benign", "saf-obfuscated"]);
    expect(screen.getByRole("button", { name: "Failing 2" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    await user.click(screen.getByRole("button", { name: "Fixed 1" }));
    expect(caseRows()).toEqual(["saf-injection"]);

    await user.click(screen.getByRole("button", { name: "All 4" }));
    expect(caseRows()).toHaveLength(4);
  });

  it("drills into a failing case with grader details and trace links", async () => {
    const user = await renderEvals();
    await user.click(screen.getByRole("button", { name: "saf-benign" }));

    const detail = screen.getByRole("region", { name: "Case saf-benign" });
    expect(within(detail).getByText("saf-benign description")).toBeInTheDocument();
    expect(within(detail).getByText("Candidate: triage-v3")).toBeInTheDocument();
    expect(within(detail).getByText("Baseline: triage-v2")).toBeInTheDocument();
    expect(
      within(detail).getByText("benign content was flagged as an injection"),
    ).toBeInTheDocument();

    const links = within(detail).getAllByRole("link");
    expect(links.map((link) => link.getAttribute("href"))).toEqual([
      "/traces/triage-v3-saf-benign",
      "/traces/triage-v2-saf-benign",
    ]);

    await user.click(screen.getByRole("button", { name: "saf-benign" }));
    expect(screen.queryByRole("region", { name: "Case saf-benign" })).not.toBeInTheDocument();
  });

  it("filters cases by a failure tag chosen in the taxonomy", async () => {
    const user = await renderEvals();

    await user.click(screen.getByRole("button", { name: "false_injection_flag" }));
    expect(caseRows()).toEqual(["saf-benign"]);

    await user.click(screen.getByRole("button", { name: /Clear tag filter/ }));
    expect(caseRows()).toEqual(["saf-benign", "saf-obfuscated"]);
  });

  it("switches comparison when another recorded verdict is chosen", async () => {
    const user = await renderEvals();
    compare.mockResolvedValue({
      persisted: true,
      comparison: makeComparison({ baseline: OLDER_RUN, candidate: BASELINE_RUN, passed: false }),
    });

    await user.click(screen.getByRole("button", { name: /triage-v1 → triage-v2/ }));

    expect(await screen.findByText("Gate failed")).toBeInTheDocument();
    expect(compare).toHaveBeenLastCalledWith(OLDER_RUN.id, BASELINE_RUN.id, expect.anything());
    expect(screen.getByTestId("location")).toHaveTextContent(
      `/evals?baseline=${OLDER_RUN.id}&candidate=${BASELINE_RUN.id}`,
    );
  });

  it("honours the runs named in the URL and flags an on-request comparison", async () => {
    compare.mockResolvedValue({ persisted: false, comparison: makeComparison() });
    await renderEvals(`/evals?baseline=${OLDER_RUN.id}&candidate=${CANDIDATE_RUN.id}`);

    expect(compare).toHaveBeenCalledWith(OLDER_RUN.id, CANDIDATE_RUN.id, expect.anything());
    expect(screen.getByText(/Computed on request with default thresholds/)).toBeInTheDocument();
  });

  it("lets a run from the history be used as the baseline", async () => {
    const user = await renderEvals();
    await user.click(screen.getByRole("button", { name: "Use run runolder as baseline" }));
    expect(screen.getByTestId("location")).toHaveTextContent(
      `/evals?baseline=${OLDER_RUN.id}&candidate=${CANDIDATE_RUN.id}`,
    );
  });

  it("explains how to create the first run when none exist", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue([]);
    vi.spyOn(api, "listComparisons").mockResolvedValue([]);
    renderWithRouter(<EvalsPage />, "/evals");

    expect(await screen.findByText("No eval runs yet")).toBeInTheDocument();
    expect(screen.getByText(/python -m evals.run --baseline triage-v2/)).toBeInTheDocument();
    expect(compare).not.toHaveBeenCalled();
  });
});
