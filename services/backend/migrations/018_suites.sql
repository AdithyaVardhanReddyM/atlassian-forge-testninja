-- Test suites: lasting tests for a feature, a flow or an API, proposed by exploring the app with
-- the team's documents, reviewed in Jira, and run on any address, on pull requests and on a
-- schedule.

create table if not exists test_suites (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null,
    project_key      text,                          -- the Jira project it belongs to
    name             text not null,
    goal             text,                          -- what the team wants covered
    target_url       text,                          -- default address to run on (staging)
    test_account_id  uuid,
    kinds            text[] not null default '{web}',   -- web, api
    allow_changes    boolean not null default false,    -- may exploring create records
    max_tests        integer not null default 25,
    sources          jsonb not null default '[]',   -- [{kind, id, key, url, title}]
    pages            jsonb not null default '[]',   -- the app's pages, from exploring
    notes            jsonb not null default '[]',   -- mismatches with the documents, unreachable parts
    summary          text,
    explore_run_id   uuid,
    last_run_id      uuid,
    -- Which pull requests it runs on: work items of this epic, with these components or labels.
    epic_key         text,
    components       text[] not null default '{}',
    labels           text[] not null default '{}',
    on_pull_requests text not null default 'affected',  -- affected, all, never
    schedule         text not null default 'none',      -- none, daily, weekdays, hourly
    next_run_at      timestamptz,
    page_id          text,                          -- the suite's Confluence page
    created_by       text,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now()
);
create index if not exists test_suites_site_idx on test_suites (installation_id, updated_at desc);

create table if not exists suite_tests (
    id               uuid primary key default gen_random_uuid(),
    suite_id         uuid not null references test_suites (id) on delete cascade,
    position         integer not null,
    group_name       text not null default 'General',
    title            text not null,
    kind             text not null default 'web',    -- web, api
    steps            jsonb not null default '[]',
    expected         text not null,
    source           text,                           -- the document it came from, or "explored"
    priority         text not null default 'normal', -- high, normal
    page_url         text,
    status           text not null default 'proposed',  -- proposed, active, rejected
    last_status      text,
    last_run_id      uuid,
    last_run_at      timestamptz,
    from_run_id      uuid,                           -- the exploring run that proposed it
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now()
);
create index if not exists suite_tests_suite_idx on suite_tests (suite_id, position);

alter table runs add column if not exists suite_id uuid;
alter table criterion_results add column if not exists test_id uuid;
