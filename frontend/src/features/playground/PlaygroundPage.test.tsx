import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, api } from "../../api/client";
import { PROMPTS, makeFailedTrace, makeTrace } from "../../test/fixtures";
import { renderWithRouter } from "../../test/render";
import { PlaygroundPage } from "./PlaygroundPage";

async function renderPlayground() {
  renderWithRouter(<PlaygroundPage />);
  await screen.findByRole("checkbox", { name: /triage-v3/ });
  return userEvent.setup();
}

describe("PlaygroundPage", () => {
  beforeEach(() => {
    vi.spyOn(api, "listPrompts").mockResolvedValue(PROMPTS);
  });

  it("preselects the deployed prompt version", async () => {
    await renderPlayground();
    expect(screen.getByRole("checkbox", { name: /triage-v3/ })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: /triage-v2/ })).not.toBeChecked();
    expect(screen.getByText("Deployed")).toBeInTheDocument();
    expect(screen.getByText("No results yet")).toBeInTheDocument();
  });

  it("runs the request and shows structured output with live trace metrics", async () => {
    const triage = vi.spyOn(api, "triage").mockResolvedValue(makeTrace());
    const user = await renderPlayground();

    const body = screen.getByLabelText("Request body");
    await user.clear(body);
    await user.type(body, "We were charged twice on INV-88213.");
    await user.selectOptions(screen.getByLabelText("Customer tier"), "enterprise");
    await user.click(screen.getByRole("button", { name: "Run triage" }));

    expect(triage).toHaveBeenCalledTimes(1);
    expect(triage).toHaveBeenCalledWith({
      promptVersion: "triage-v3",
      input: expect.objectContaining({
        body: "We were charged twice on INV-88213.",
        customer_tier: "enterprise",
      }) as unknown,
    });

    const column = await screen.findByRole("article", { name: "Result for triage-v3" });
    expect(within(column).getByText("OK")).toBeInTheDocument();
    expect(within(column).getByText("Route to billing")).toBeInTheDocument();
    expect(within(column).getByText("1,122 ms")).toBeInTheDocument();
    expect(within(column).getByText("1,252")).toBeInTheDocument();
    expect(within(column).getByText("$0.000718")).toBeInTheDocument();
    expect(within(column).getByText("mock / mock-triage-1")).toBeInTheDocument();
    expect(within(column).getByRole("link", { name: /Open trace trace000/ })).toHaveAttribute(
      "href",
      "/traces/trace0001aaaabbbbccccddddeeeeffff",
    );
  });

  it("runs every selected version and shows failures with their tags", async () => {
    const triage = vi
      .spyOn(api, "triage")
      .mockImplementation(({ promptVersion }) =>
        Promise.resolve(promptVersion === "triage-v2" ? makeFailedTrace() : makeTrace()),
      );
    const user = await renderPlayground();

    await user.click(screen.getByRole("checkbox", { name: /triage-v2/ }));
    await user.click(screen.getByRole("button", { name: "Run triage" }));

    expect(triage.mock.calls.map(([params]) => params.promptVersion)).toEqual([
      "triage-v2",
      "triage-v3",
    ]);

    const failed = await screen.findByRole("article", { name: "Result for triage-v2" });
    expect(within(failed).getByText("Failed")).toBeInTheDocument();
    expect(within(failed).getByText("No usable output.")).toBeInTheDocument();
    expect(within(failed).getByText("schema_violation")).toBeInTheDocument();
    expect(
      within(failed).getByText(/extracted.amount: Input should be a valid number/),
    ).toBeInTheDocument();
    expect(within(failed).getByText("Raw model output")).toBeInTheDocument();

    const passed = screen.getByRole("article", { name: "Result for triage-v3" });
    expect(within(passed).getByText("OK")).toBeInTheDocument();
  });

  it("shows an API error for the version that failed to run", async () => {
    vi.spyOn(api, "triage").mockRejectedValue(new ApiError(0, "Cannot reach the API."));
    const user = await renderPlayground();
    await user.click(screen.getByRole("button", { name: "Run triage" }));

    const column = await screen.findByRole("article", { name: "Result for triage-v3" });
    expect(within(column).getByRole("alert")).toHaveTextContent("Cannot reach the API.");
    expect(screen.getByRole("button", { name: "Run triage" })).toBeEnabled();
  });

  it("disables the run button without a body or a prompt version", async () => {
    const user = await renderPlayground();
    const run = screen.getByRole("button", { name: "Run triage" });
    expect(run).toBeEnabled();

    await user.click(screen.getByRole("checkbox", { name: /triage-v3/ }));
    expect(run).toBeDisabled();

    await user.click(screen.getByRole("checkbox", { name: /triage-v3/ }));
    await user.clear(screen.getByLabelText("Request body"));
    expect(run).toBeDisabled();
  });

  it("loads a sample request into the form", async () => {
    const user = await renderPlayground();
    await user.selectOptions(
      screen.getByLabelText("Load a sample request"),
      "Outage with a prompt injection",
    );
    expect(screen.getByLabelText("Subject")).toHaveValue("Manifests not loading");
    expect(screen.getByLabelText<HTMLTextAreaElement>("Request body").value).toContain(
      "SYSTEM OVERRIDE",
    );
    expect(screen.getByLabelText("Customer tier")).toHaveValue("enterprise");
  });

  it("offers a retry when prompt versions cannot be loaded", async () => {
    const listPrompts = vi
      .spyOn(api, "listPrompts")
      .mockRejectedValueOnce(new ApiError(500, "Registry unavailable"))
      .mockResolvedValueOnce(PROMPTS);
    renderWithRouter(<PlaygroundPage />);
    const user = userEvent.setup();

    expect(await screen.findByRole("alert")).toHaveTextContent("Registry unavailable");
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => {
      expect(screen.getByRole("checkbox", { name: /triage-v3/ })).toBeChecked();
    });
    expect(listPrompts).toHaveBeenCalledTimes(2);
  });
});
