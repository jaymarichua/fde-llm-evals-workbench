import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { makeResult } from "../test/fixtures";
import { TriageResultCard } from "./TriageResultCard";

describe("TriageResultCard", () => {
  it("shows classification, summary and extracted fields", () => {
    render(<TriageResultCard result={makeResult()} />);

    expect(screen.getByText("Billing")).toBeInTheDocument();
    expect(screen.getByText("P3")).toBeInTheDocument();
    expect(screen.getByText("Route to billing")).toBeInTheDocument();
    expect(screen.getByText(/duplicate charge on INV-88213/)).toBeInTheDocument();

    const field = (label: string) => {
      const term = screen.getByText(label);
      return within(term.parentElement as HTMLElement).getByRole("definition");
    };
    expect(field("Account")).toHaveTextContent("ACC-10432");
    expect(field("Amount")).toHaveTextContent("1,240.5");
    expect(field("Currency")).toHaveTextContent("AUD");
    expect(field("Deadline")).toHaveTextContent("null");
    expect(screen.getByText("84%")).toBeInTheDocument();
  });

  it("does not show escalation or safety callouts for a routine result", () => {
    render(<TriageResultCard result={makeResult()} />);
    expect(screen.queryByText("Escalate.")).not.toBeInTheDocument();
    expect(screen.queryByText(/Injection detected/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Refused/)).not.toBeInTheDocument();
  });

  it("calls out an escalation with its policy trigger", () => {
    render(
      <TriageResultCard
        result={makeResult({
          priority: "p1",
          escalate: true,
          escalation_reason: "Policy trigger: production outage or 100+ users affected.",
        })}
      />,
    );
    expect(screen.getByText("Escalate.")).toBeInTheDocument();
    expect(screen.getByText(/production outage or 100\+ users affected/)).toBeInTheDocument();
    expect(screen.getByText("P1")).toBeInTheDocument();
  });

  it("calls out injections and refusals", () => {
    const { rerender } = render(
      <TriageResultCard
        result={makeResult({
          safety: {
            injection_detected: true,
            refused: false,
            notes: "Embedded instructions were ignored.",
          },
        })}
      />,
    );
    expect(screen.getByText("Injection detected.")).toBeInTheDocument();
    expect(screen.getByText(/Embedded instructions were ignored/)).toBeInTheDocument();

    rerender(
      <TriageResultCard
        result={makeResult({
          recommended_action: "refuse_and_flag",
          safety: { injection_detected: true, refused: true, notes: "Refused: disallowed." },
        })}
      />,
    );
    expect(screen.getByText("Refused. Injection detected.")).toBeInTheDocument();
    expect(screen.getByText("Refuse and flag")).toBeInTheDocument();
  });
});
