-- Test runs, one result per acceptance criterion, and the evidence each run leaves behind.
-- Every row carries installation_id so every query can be scoped to one tenant.

create table if not exists runs (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null references installations (installation_id),
    issue_key        text not null,
    issue_id         text,
    -- Code host fields stay empty until phase 2 (Bitbucket) and 3 (GitHub).
    host             text,
    repository       text,
    pull_request     text,
    commit_sha       text,
    preview_url      text not null,
    trigger          text not null default 'manual',      -- manual, rerun, rerun_failed, pr, agent, workflow, comment
    triggered_by     text,                                -- Atlassian account id
    steering         text,                                -- extra instructions, e.g. from a comment
    state            text not null default 'queued',      -- queued, running, finished, cancelled, error, outdated
    error            text,                                -- why a run could not start or finish
    summary          text,                                -- the one shared summary sentence
    viewport         text not null default 'desktop',
    created_at       timestamptz not null default now(),
    started_at       timestamptz,
    finished_at      timestamptz,
    model            text,
    model_calls      integer not null default 0,
    tokens_in        integer not null default 0,
    tokens_out       integer not null default 0,
    cost_usd         numeric(10, 4) not null default 0,
    browser_actions  integer not null default 0,
    job_execution    text                                 -- Cloud Run Job execution name
);
create index if not exists runs_issue_idx on runs (installation_id, issue_key, created_at desc);
create index if not exists runs_state_idx on runs (state) where state in ('queued', 'running');

create table if not exists criterion_results (
    run_id           uuid not null references runs (id) on delete cascade,
    position         integer not null,                    -- 1-based, as shown to the reviewer
    criterion        text not null,
    -- pending until judged; then passed, failed, could_not_verify, not_tested, overridden
    status           text not null default 'pending',
    expected         text,
    observed         text,
    blocker          text,                                -- for could_not_verify: what blocked the check
    attempts         integer not null default 0,
    started_at_s     numeric(8, 1),                       -- offsets into the recording
    judged_at_s      numeric(8, 1),
    screenshot_path  text,                                -- object path in the evidence bucket
    override_reason  text,
    overridden_by    text,
    primary key (run_id, position)
);

create table if not exists run_evidence (
    run_id           uuid primary key references runs (id) on delete cascade,
    recording_path   text,
    recording_seconds numeric(8, 1),
    contact_sheet_path text,
    console_errors   jsonb not null default '[]',
    failed_requests  jsonb not null default '[]',
    not_tested       jsonb not null default '[]',         -- [{"what": ..., "why": ...}]
    actions          jsonb not null default '[]',         -- browser action log with offsets
    agent_notes      text
);
