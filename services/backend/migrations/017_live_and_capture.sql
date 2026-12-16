-- Watching a run live, its step log, everything the page did, API checks, other browsers.

-- Signed links to each part's live screen while the run goes: {"chrome": url, "firefox": url}.
alter table runs add column if not exists live jsonb;

-- What the tester did, step by step, as it happened: actions in words, what it said, API calls
-- and checks, results. Shown live in Jira and on the live page, and kept as the run's log.
create table if not exists run_steps (
    run_id    uuid not null references runs (id) on delete cascade,
    seq       bigserial,
    ts        timestamptz not null,
    at_s      numeric(8, 1),                -- offset into that screen's recording
    screen    text,                         -- desktop, phone, firefox, edge, android, ios, safari
    position  integer,                      -- the criterion it belongs to
    kind      text not null,                -- action, say, api, check, value, result, screen, page, proposal, mismatch
    text      text not null,
    url       text,
    ok        boolean,
    detail    jsonb,
    primary key (run_id, seq)
);

-- The newest picture of each phone's screen, for the live view (phones have no stream).
create table if not exists run_frames (
    run_id  uuid not null references runs (id) on delete cascade,
    screen  text not null,
    jpeg    bytea not null,
    at      timestamptz not null default now(),
    primary key (run_id, screen)
);

-- API calls, checks and saved values made for a criterion.
alter table criterion_results add column if not exists api jsonb;

-- Every request (with timings and the bodies of API calls and failures), console messages at
-- every level, web vitals per page, and one recording per extra browser.
alter table run_evidence add column if not exists network jsonb not null default '[]';
alter table run_evidence add column if not exists console_log jsonb not null default '[]';
alter table run_evidence add column if not exists vitals jsonb not null default '[]';
alter table run_evidence add column if not exists browser_recordings jsonb not null default '[]';
