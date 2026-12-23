import { useCallback } from "react";
import { NavLink, Outlet } from "react-router-dom";

import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import { Badge } from "./Badge";

const NAV_ITEMS = [
  { to: "/", label: "Playground", end: true },
  { to: "/evals", label: "Eval runs", end: false },
  { to: "/traces", label: "Traces", end: false },
];

function ProviderStatus() {
  const load = useCallback((signal: AbortSignal) => api.health(signal), []);
  const health = useAsync(load);

  if (health.error) {
    return <Badge tone="bad">API unreachable</Badge>;
  }
  if (!health.data) {
    return <Badge>Connecting…</Badge>;
  }
  return (
    <div className="provider-status">
      <Badge tone={health.data.provider === "mock" ? "neutral" : "good"} title="LLM provider">
        {health.data.provider}
      </Badge>
      <span className="provider-status__text">
        {health.data.model} · deployed {health.data.default_prompt_version}
      </span>
    </div>
  );
}

export function AppLayout() {
  return (
    <div className="app">
      <header className="app__header">
        <div className="app__brand">
          <span className="app__logo" aria-hidden="true" />
          <span>LLM Evals Workbench</span>
        </div>
        <nav className="app__nav" aria-label="Primary">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => (isActive ? "nav-link nav-link--active" : "nav-link")}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <ProviderStatus />
      </header>
      <main className="app__main">
        <Outlet />
      </main>
    </div>
  );
}
