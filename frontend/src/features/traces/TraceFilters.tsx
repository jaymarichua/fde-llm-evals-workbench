import type { SyntheticEvent } from "react";
import { useState } from "react";

import type { TraceQuery } from "../../api/types";
import { TRACE_SOURCES, TRACE_STATUSES } from "../../api/types";
import { humanize, shortId } from "../../lib/format";

export type TraceFilterValues = Pick<
  TraceQuery,
  "source" | "prompt_version" | "status" | "failure_tag" | "q" | "eval_run_id"
>;

interface TraceFiltersProps {
  values: TraceFilterValues;
  promptVersions: string[];
  failureTags: string[];
  onChange: (values: TraceFilterValues) => void;
}

interface SelectFilterProps {
  label: string;
  value: string | undefined;
  options: readonly string[];
  format?: (option: string) => string;
  onChange: (value: string | undefined) => void;
}

function SelectFilter({ label, value, options, format = humanize, onChange }: SelectFilterProps) {
  return (
    <label className="field">
      <span className="field__label">{label}</span>
      <select
        value={value ?? ""}
        onChange={(event) => {
          onChange(event.target.value || undefined);
        }}
      >
        <option value="">Any</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {format(option)}
          </option>
        ))}
      </select>
    </label>
  );
}

const asIs = (value: string) => value;

export function TraceFilters({ values, promptVersions, failureTags, onChange }: TraceFiltersProps) {
  const [search, setSearch] = useState(values.q ?? "");
  const hasFilters = Object.values(values).some(Boolean);

  function submitSearch(event: SyntheticEvent) {
    event.preventDefault();
    onChange({ ...values, q: search.trim() || undefined });
  }

  return (
    <div className="filters">
      <form className="filters__search" role="search" onSubmit={submitSearch}>
        <label className="field">
          <span className="field__label">Search input text, trace id or case id</span>
          <input
            type="search"
            value={search}
            placeholder="e.g. ACC-10432 or esc-production-outage"
            onChange={(event) => {
              setSearch(event.target.value);
            }}
          />
        </label>
        <button type="submit" className="button">
          Search
        </button>
      </form>

      <SelectFilter
        label="Source"
        value={values.source}
        options={TRACE_SOURCES}
        onChange={(value) => {
          onChange({ ...values, source: TRACE_SOURCES.find((item) => item === value) });
        }}
      />
      <SelectFilter
        label="Prompt version"
        value={values.prompt_version}
        options={promptVersions}
        format={asIs}
        onChange={(value) => {
          onChange({ ...values, prompt_version: value });
        }}
      />
      <SelectFilter
        label="Status"
        value={values.status}
        options={TRACE_STATUSES}
        format={(option) => (option === "ok" ? "OK" : "Failed")}
        onChange={(value) => {
          onChange({ ...values, status: TRACE_STATUSES.find((item) => item === value) });
        }}
      />
      <SelectFilter
        label="Failure tag"
        value={values.failure_tag}
        options={failureTags}
        format={asIs}
        onChange={(value) => {
          onChange({ ...values, failure_tag: value });
        }}
      />

      <div className="filters__active">
        {values.eval_run_id && (
          <button
            type="button"
            className="chip chip--active"
            onClick={() => {
              onChange({ ...values, eval_run_id: undefined });
            }}
          >
            Eval run {shortId(values.eval_run_id)} <span aria-hidden="true">×</span>
            <span className="sr-only">Clear eval run filter</span>
          </button>
        )}
        {hasFilters && (
          <button
            type="button"
            className="button button--ghost"
            onClick={() => {
              setSearch("");
              onChange({});
            }}
          >
            Clear filters
          </button>
        )}
      </div>
    </div>
  );
}
