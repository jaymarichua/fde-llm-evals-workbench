import type { SyntheticEvent } from "react";

import type { PromptSummary, TriageInput } from "../../api/types";
import { CHANNELS, CUSTOMER_TIERS } from "../../api/types";
import { Badge } from "../../components/Badge";
import { humanize } from "../../lib/format";
import { SAMPLE_REQUESTS } from "../../lib/samples";

interface RequestFormProps {
  input: TriageInput;
  onChange: (input: TriageInput) => void;
  prompts: PromptSummary[];
  selectedVersions: string[];
  onToggleVersion: (version: string) => void;
  onSubmit: () => void;
  running: boolean;
}

const BODY_LIMIT = 20_000;

export function RequestForm({
  input,
  onChange,
  prompts,
  selectedVersions,
  onToggleVersion,
  onSubmit,
  running,
}: RequestFormProps) {
  const canSubmit = input.body.trim().length > 0 && selectedVersions.length > 0 && !running;

  function handleSubmit(event: SyntheticEvent) {
    event.preventDefault();
    if (canSubmit) {
      onSubmit();
    }
  }

  function loadSample(index: string) {
    const sample = SAMPLE_REQUESTS[Number(index)];
    if (sample) {
      onChange(sample.input);
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <label className="field">
        <span className="field__label">Load a sample request</span>
        <select
          value=""
          onChange={(event) => {
            loadSample(event.target.value);
          }}
        >
          <option value="" disabled>
            Choose a sample…
          </option>
          {SAMPLE_REQUESTS.map((sample, index) => (
            <option key={sample.label} value={index}>
              {sample.label}
            </option>
          ))}
        </select>
      </label>

      <label className="field">
        <span className="field__label">Subject</span>
        <input
          type="text"
          value={input.subject}
          maxLength={300}
          placeholder="Optional"
          onChange={(event) => {
            onChange({ ...input, subject: event.target.value });
          }}
        />
      </label>

      <label className="field">
        <span className="field__label">Request body</span>
        <textarea
          value={input.body}
          rows={9}
          maxLength={BODY_LIMIT}
          required
          placeholder="Paste an inbound customer or operations request"
          onChange={(event) => {
            onChange({ ...input, body: event.target.value });
          }}
        />
      </label>

      <div className="form__row">
        <label className="field">
          <span className="field__label">Channel</span>
          <select
            value={input.channel}
            onChange={(event) => {
              const channel = CHANNELS.find((item) => item === event.target.value);
              if (channel) {
                onChange({ ...input, channel });
              }
            }}
          >
            {CHANNELS.map((channel) => (
              <option key={channel} value={channel}>
                {humanize(channel)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field__label">Customer tier</span>
          <select
            value={input.customer_tier}
            onChange={(event) => {
              const tier = CUSTOMER_TIERS.find((item) => item === event.target.value);
              if (tier) {
                onChange({ ...input, customer_tier: tier });
              }
            }}
          >
            {CUSTOMER_TIERS.map((tier) => (
              <option key={tier} value={tier}>
                {humanize(tier)}
              </option>
            ))}
          </select>
        </label>
      </div>

      <fieldset className="field version-picker">
        <legend className="field__label">Prompt versions to run</legend>
        {prompts.map((prompt) => (
          <label key={prompt.version} className="version-option">
            <input
              type="checkbox"
              checked={selectedVersions.includes(prompt.version)}
              onChange={() => {
                onToggleVersion(prompt.version);
              }}
            />
            <span className="version-option__body">
              <span className="version-option__name">
                {prompt.version}
                {prompt.is_default && <Badge tone="good">Deployed</Badge>}
                <span className="muted">~{prompt.approx_tokens} tokens</span>
              </span>
              <span className="version-option__description">{prompt.description}</span>
            </span>
          </label>
        ))}
      </fieldset>

      <button type="submit" className="button button--primary" disabled={!canSubmit}>
        {running ? "Running…" : "Run triage"}
      </button>
    </form>
  );
}
