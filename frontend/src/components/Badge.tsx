import type { ReactNode } from "react";

import type { Priority, TraceStatus } from "../api/types";

export type BadgeTone = "neutral" | "info" | "good" | "warn" | "bad";

interface BadgeProps {
  tone?: BadgeTone;
  title?: string;
  children: ReactNode;
}

export function Badge({ tone = "neutral", title, children }: BadgeProps) {
  return (
    <span className={`badge badge--${tone}`} title={title}>
      {children}
    </span>
  );
}

const PRIORITY_TONES: Record<Priority, BadgeTone> = {
  p1: "bad",
  p2: "warn",
  p3: "info",
  p4: "neutral",
};

export function PriorityBadge({ priority }: { priority: Priority }) {
  return <Badge tone={PRIORITY_TONES[priority]}>{priority.toUpperCase()}</Badge>;
}

export function StatusBadge({ status }: { status: TraceStatus }) {
  return <Badge tone={status === "ok" ? "good" : "bad"}>{status === "ok" ? "OK" : "Failed"}</Badge>;
}

export function PassBadge({ passed }: { passed: boolean }) {
  return <Badge tone={passed ? "good" : "bad"}>{passed ? "Pass" : "Fail"}</Badge>;
}
