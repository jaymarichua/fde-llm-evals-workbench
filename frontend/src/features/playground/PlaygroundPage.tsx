import { useCallback, useRef, useState } from "react";

import { api } from "../../api/client";
import type { TriageInput } from "../../api/types";
import { Panel } from "../../components/Panel";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { useAsync } from "../../hooks/useAsync";
import { EMPTY_REQUEST, SAMPLE_REQUESTS } from "../../lib/samples";
import { RequestForm } from "./RequestForm";
import type { RunState } from "./ResultColumn";
import { ResultColumn } from "./ResultColumn";

function toError(value: unknown): Error {
  return value instanceof Error ? value : new Error(String(value));
}

export function PlaygroundPage() {
  const loadPrompts = useCallback((signal: AbortSignal) => api.listPrompts(signal), []);
  const prompts = useAsync(loadPrompts);

  const [input, setInput] = useState<TriageInput>(SAMPLE_REQUESTS[0]?.input ?? EMPTY_REQUEST);
  // null means "not chosen yet": fall back to the deployed version once prompts load.
  const [chosenVersions, setChosenVersions] = useState<string[] | null>(null);
  const [runs, setRuns] = useState<RunState[]>([]);
  const latestBatch = useRef(0);

  const available = prompts.data ?? [];
  const deployed = available.find((prompt) => prompt.is_default)?.version;
  const selectedVersions = chosenVersions ?? (deployed ? [deployed] : []);
  const running = runs.some((run) => run.status === "pending");

  function toggleVersion(version: string) {
    const next = selectedVersions.includes(version)
      ? selectedVersions.filter((item) => item !== version)
      : [...selectedVersions, version];
    // Keep registry order so result columns read oldest prompt to newest.
    setChosenVersions(available.map((prompt) => prompt.version).filter((v) => next.includes(v)));
  }

  function runTriage() {
    const batch = ++latestBatch.current;
    const settle = (next: RunState) => {
      if (latestBatch.current === batch) {
        setRuns((current) => current.map((run) => (run.version === next.version ? next : run)));
      }
    };
    setRuns(selectedVersions.map((version) => ({ version, status: "pending" })));
    for (const version of selectedVersions) {
      api.triage({ input, promptVersion: version }).then(
        (trace) => {
          settle({ version, status: "done", trace });
        },
        (error: unknown) => {
          settle({ version, status: "error", error: toError(error) });
        },
      );
    }
  }

  return (
    <div className="page">
      <header className="page__header">
        <h1>Playground</h1>
        <p>
          Run one request against one or more prompt versions and compare the structured output,
          latency, tokens and cost side by side. Every run is recorded as a trace.
        </p>
      </header>

      <div className="playground">
        <Panel title="Request" className="playground__form">
          {prompts.loading && <LoadingState label="Loading prompt versions" />}
          {prompts.error && <ErrorState error={prompts.error} onRetry={prompts.reload} />}
          {prompts.data && (
            <RequestForm
              input={input}
              onChange={setInput}
              prompts={prompts.data}
              selectedVersions={selectedVersions}
              onToggleVersion={toggleVersion}
              onSubmit={runTriage}
              running={running}
            />
          )}
        </Panel>

        <div className="playground__results">
          {runs.length === 0 ? (
            <Panel>
              <EmptyState title="No results yet">
                Pick a sample or write a request, select prompt versions and run triage.
              </EmptyState>
            </Panel>
          ) : (
            <div className="result-grid">
              {runs.map((run) => (
                <ResultColumn key={run.version} run={run} />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
