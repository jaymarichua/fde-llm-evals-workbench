import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import type { MockInstance } from "vitest";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, api } from "../../api/client";
import type { TracePage } from "../../api/types";
import { PROMPTS, makeGrade, makeTrace, makeTraceSummary } from "../../test/fixtures";
import { renderWithRouter } from "../../test/render";
import { TracesPage } from "./TracesPage";

const EVAL_TRACE_ID = "trace0003aaaabbbbccccddddeeeeffff";

const PAGE: TracePage = {
  items: [
    makeTraceSummary(),
    makeTraceSummary({
      id: EVAL_TRACE_ID,
      source: "eval",
      eval_run_id: "run-1",
      case_id: "esc-production-outage",
      prompt_version: "triage-v4-lean",
      category: "technical_incident",
      priority: "p1",
      failure_tags: ["missed_escalation"],
    }),
  ],
  total: 60,
  limit: 25,
  offset: 0,
};

const EVAL_TRACE = makeTrace({
  id: EVAL_TRACE_ID,
  source: "eval",
  eval_run_id: "run-1",
  case_id: "esc-production-outage",
  prompt_version: "triage-v4-lean",
  failure_tags: ["missed_escalation"],
  grader_results: [
    makeGrade(),
    makeGrade({
      grader: "escalation",
      passed: false,
      score: 0,
      detail: "A required escalation was missed.",
      failure_tags: ["missed_escalation"],
    }),
  ],
});

function renderTraces(route = "/traces") {
  renderWithRouter(
    <Routes>
      <Route path="/traces" element={<TracesPage />} />
      <Route path="/traces/:traceId" element={<TracesPage />} />
    </Routes>,
    route,
  );
  return userEvent.setup();
}

describe("TracesPage", () => {
  let listTraces: MockInstance<typeof api.listTraces>;

  beforeEach(() => {
    listTraces = vi.spyOn(api, "listTraces").mockResolvedValue(PAGE);
    vi.spyOn(api, "listPrompts").mockResolvedValue(PROMPTS);
    vi.spyOn(api, "listFailureTags").mockResolvedValue(["missed_escalation", "schema_violation"]);
    vi.spyOn(api, "getTrace").mockResolvedValue(EVAL_TRACE);
  });

  it("lists traces with their key facts", async () => {
    renderTraces();

    const row = await screen.findByRole("button", { name: /esc-production-outage/ });
    expect(within(row).getByText("Eval")).toBeInTheDocument();
    expect(within(row).getByText("triage-v4-lean")).toBeInTheDocument();
    expect(within(row).getByText("P1")).toBeInTheDocument();
    expect(within(row).getByText("missed_escalation")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Charged twice/ })).toBeInTheDocument();
    expect(screen.getByText("1-25 of 60")).toBeInTheDocument();
    expect(screen.getByText("Select a trace")).toBeInTheDocument();
    expect(listTraces).toHaveBeenCalledWith({ limit: 25, offset: 0 }, expect.anything());
  });

  it("opens a trace with input, output, metrics and grader details", async () => {
    const user = renderTraces();
    await user.click(await screen.findByRole("button", { name: /esc-production-outage/ }));

    const detail = await screen.findByRole("article", { name: `Trace ${EVAL_TRACE_ID}` });
    expect(api.getTrace).toHaveBeenCalledWith(EVAL_TRACE_ID, expect.anything());
    expect(screen.getByTestId("location")).toHaveTextContent(`/traces/${EVAL_TRACE_ID}`);

    expect(
      within(detail).getByText(/We were charged twice on INV-88213/, { selector: "p" }),
    ).toBeInTheDocument();
    expect(within(detail).getByText("1,122 ms")).toBeInTheDocument();
    expect(within(detail).getByText("triage-v4-lean (bbbbbbbbbbbb)")).toBeInTheDocument();
    expect(within(detail).getByText("Route to billing")).toBeInTheDocument();
    expect(within(detail).getByText("A required escalation was missed.")).toBeInTheDocument();
    expect(within(detail).getByText("Raw model output")).toBeInTheDocument();
    expect(
      within(detail).getByRole("link", { name: "Show all traces from this eval run" }),
    ).toHaveAttribute("href", "/traces?eval_run_id=run-1");
  });

  it("loads the trace named in the URL", async () => {
    renderTraces(`/traces/${EVAL_TRACE_ID}`);
    expect(
      await screen.findByRole("article", { name: `Trace ${EVAL_TRACE_ID}` }),
    ).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /esc-production-outage/ })).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("applies filters through the URL and resets paging", async () => {
    const user = renderTraces("/traces?page=2");
    await screen.findByRole("button", { name: /Charged twice/ });
    expect(listTraces).toHaveBeenLastCalledWith({ limit: 25, offset: 50 }, expect.anything());

    await user.selectOptions(screen.getByLabelText("Failure tag"), "missed_escalation");
    await waitFor(() => {
      expect(listTraces).toHaveBeenLastCalledWith(
        { failure_tag: "missed_escalation", limit: 25, offset: 0 },
        expect.anything(),
      );
    });

    await user.selectOptions(screen.getByLabelText("Status"), "failed");
    await user.type(screen.getByRole("searchbox"), "ACC-10432{Enter}");
    await waitFor(() => {
      expect(listTraces).toHaveBeenLastCalledWith(
        {
          failure_tag: "missed_escalation",
          status: "failed",
          q: "ACC-10432",
          limit: 25,
          offset: 0,
        },
        expect.anything(),
      );
    });
    expect(screen.getByTestId("location")).toHaveTextContent(
      "/traces?status=failed&failure_tag=missed_escalation&q=ACC-10432",
    );

    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    await waitFor(() => {
      expect(listTraces).toHaveBeenLastCalledWith({ limit: 25, offset: 0 }, expect.anything());
    });
    expect(screen.getByRole("searchbox")).toHaveValue("");
  });

  it("pages through results", async () => {
    const user = renderTraces();
    await screen.findByRole("button", { name: /Charged twice/ });
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => {
      expect(listTraces).toHaveBeenLastCalledWith({ limit: 25, offset: 25 }, expect.anything());
    });
    expect(screen.getByTestId("location")).toHaveTextContent("/traces?page=1");
    expect(screen.getByText("26-50 of 60")).toBeInTheDocument();
  });

  it("shows the eval run filter from a deep link and lets it be cleared", async () => {
    const user = renderTraces("/traces?eval_run_id=run-1");
    await screen.findByRole("button", { name: /Charged twice/ });
    expect(listTraces).toHaveBeenLastCalledWith(
      { eval_run_id: "run-1", limit: 25, offset: 0 },
      expect.anything(),
    );

    await user.click(screen.getByRole("button", { name: /Clear eval run filter/ }));
    await waitFor(() => {
      expect(listTraces).toHaveBeenLastCalledWith({ limit: 25, offset: 0 }, expect.anything());
    });
  });

  it("shows empty and error states", async () => {
    listTraces.mockResolvedValueOnce({ items: [], total: 0, limit: 25, offset: 0 });
    const { unmount } = renderWithRouter(<TracesPage />, "/traces");
    expect(await screen.findByText("No traces match")).toBeInTheDocument();
    unmount();

    listTraces.mockRejectedValueOnce(new ApiError(500, "Trace store unavailable"));
    renderWithRouter(<TracesPage />, "/traces");
    expect(await screen.findByRole("alert")).toHaveTextContent("Trace store unavailable");
  });
});
