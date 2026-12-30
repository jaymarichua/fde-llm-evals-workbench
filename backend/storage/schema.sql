-- Workbench store. JSON documents are stored as TEXT and validated by Pydantic on read.

CREATE TABLE IF NOT EXISTS traces (
    id                TEXT PRIMARY KEY,
    created_at        TEXT NOT NULL,
    source            TEXT NOT NULL CHECK (source IN ('playground', 'api', 'eval')),
    eval_run_id       TEXT,
    case_id           TEXT,
    input             TEXT NOT NULL,
    prompt_version    TEXT NOT NULL,
    prompt_sha        TEXT NOT NULL,
    provider          TEXT NOT NULL,
    model             TEXT NOT NULL,
    status            TEXT NOT NULL CHECK (status IN ('ok', 'failed')),
    output            TEXT,
    raw_output        TEXT,
    error             TEXT,
    latency_ms        REAL NOT NULL,
    prompt_tokens     INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    total_tokens      INTEGER NOT NULL,
    cost_usd          REAL,
    failure_tags      TEXT NOT NULL DEFAULT '[]',
    grader_results    TEXT
);

CREATE INDEX IF NOT EXISTS idx_traces_created_at ON traces (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_traces_eval_run ON traces (eval_run_id);
CREATE INDEX IF NOT EXISTS idx_traces_prompt_version ON traces (prompt_version);

CREATE TABLE IF NOT EXISTS eval_runs (
    id             TEXT PRIMARY KEY,
    created_at     TEXT NOT NULL,
    dataset_name   TEXT NOT NULL,
    dataset_sha    TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    prompt_sha     TEXT NOT NULL,
    provider       TEXT NOT NULL,
    model          TEXT NOT NULL,
    judge          TEXT NOT NULL,
    git_sha        TEXT,
    total_cases    INTEGER NOT NULL,
    passed_cases   INTEGER NOT NULL,
    pass_rate      REAL NOT NULL,
    summary        TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_eval_runs_created_at ON eval_runs (created_at DESC);

CREATE TABLE IF NOT EXISTS eval_case_results (
    run_id         TEXT NOT NULL REFERENCES eval_runs (id) ON DELETE CASCADE,
    case_id        TEXT NOT NULL,
    category       TEXT NOT NULL,
    description    TEXT NOT NULL,
    passed         INTEGER NOT NULL,
    trace_id       TEXT NOT NULL,
    latency_ms     REAL NOT NULL,
    cost_usd       REAL,
    failure_tags   TEXT NOT NULL DEFAULT '[]',
    grader_results TEXT NOT NULL,
    PRIMARY KEY (run_id, case_id)
);

CREATE TABLE IF NOT EXISTS eval_comparisons (
    id               TEXT PRIMARY KEY,
    created_at       TEXT NOT NULL,
    baseline_run_id  TEXT NOT NULL REFERENCES eval_runs (id) ON DELETE CASCADE,
    candidate_run_id TEXT NOT NULL REFERENCES eval_runs (id) ON DELETE CASCADE,
    passed           INTEGER NOT NULL,
    comparison       TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_eval_comparisons_created_at ON eval_comparisons (created_at DESC);
