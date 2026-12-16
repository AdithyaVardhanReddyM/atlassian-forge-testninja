-- Phase 5: TestNinja across Jira.

-- Approval rules: how many different people must approve a commit, and (optionally) the Jira
-- group they must belong to.
alter table installations add column if not exists approvals_required integer not null default 1;
alter table installations add column if not exists approver_group_id text;
alter table installations add column if not exists approver_group_name text;
-- The coding agent a failure is handed to on the pull request, as it is mentioned there
-- ("@claude", "@copilot", "@codex"); empty: the button is hidden.
alter table installations add column if not exists coding_agent text;
-- Forge custom field ids on this site (looked up once: "customfield_10050"), by module key.
alter table installations add column if not exists field_ids jsonb not null default '{}';

-- What TestNinja last wrote to each work item (fields, issue property, development panel), so
-- the same values are not written again and dashboards can read it without Jira.
create table if not exists work_item_status (
    installation_id  text not null,
    issue_key        text not null,
    status           text not null,                  -- Not tested, Testing, Passed, Failed, Not verified
    approval         text not null,                  -- Approved, Awaiting approval, Changes requested, No pull request
    failed           integer not null default 0,
    passed           integer not null default 0,
    total            integer not null default 0,
    gate             text not null default 'pass',   -- pass, block: the "move to Done" rule
    gate_reason      text,
    run_id           uuid,
    payload          jsonb not null default '{}',
    synced_at        timestamptz not null default now(),
    primary key (installation_id, issue_key)
);

-- Notes on one criterion of one run: a comment, "this result is wrong", or the reason it was
-- accepted as a known issue.
create table if not exists criterion_notes (
    id               uuid primary key default gen_random_uuid(),
    run_id           uuid not null references runs (id) on delete cascade,
    position         integer not null,
    kind             text not null,                  -- comment, wrong, known_issue
    body             text not null,
    account_id       text,
    created_at       timestamptz not null default now()
);
create index if not exists criterion_notes_run_idx on criterion_notes (run_id, position);
alter table criterion_results add column if not exists disputed boolean not null default false;

-- Checks tested on every run in a project, saved from a passing criterion.
create table if not exists standing_checks (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null,
    project_key      text not null,
    criterion        text not null,
    source_issue_key text,
    created_by       text,
    created_at       timestamptz not null default now(),
    archived_at      timestamptz
);
create index if not exists standing_checks_project_idx
    on standing_checks (installation_id, project_key) where archived_at is null;
alter table criterion_results add column if not exists standing_check_id uuid;

-- Bugs created from a failed criterion; TestNinja comments on the bug when a re-test passes.
create table if not exists bug_links (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null,
    issue_key        text not null,                  -- the work item that was tested
    run_id           uuid references runs (id) on delete set null,
    position         integer,
    criterion        text not null,
    bug_key          text not null,
    created_by       text,
    created_at       timestamptz not null default now(),
    fixed_run_id     uuid,
    fixed_reported_at timestamptz
);
create index if not exists bug_links_issue_idx on bug_links (installation_id, issue_key);

-- Read-only links to a work item's results for people outside Jira.
create table if not exists share_links (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null,
    issue_key        text not null,
    run_id           uuid references runs (id) on delete cascade,   -- null: always the latest run
    token_hash       text not null unique,
    hint             text not null,
    created_by       text,
    created_at       timestamptz not null default now(),
    expires_at       timestamptz not null,
    revoked_at       timestamptz
);
create index if not exists share_links_issue_idx on share_links (installation_id, issue_key);

create table if not exists share_views (
    link_id          uuid not null references share_links (id) on delete cascade,
    viewed_at        timestamptz not null default now(),
    visitor          text,                           -- a hash of the address, never the address
    user_agent       text
);
create index if not exists share_views_link_idx on share_views (link_id, viewed_at desc);

-- Named run settings: dark mode, a language, a role (test account), screens, instructions.
create table if not exists run_presets (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null,
    name             text not null,
    color_scheme     text,                           -- dark, light; null: the app's default
    locale           text,                           -- "fr-FR"; null: English
    test_account_id  uuid references test_accounts (id) on delete set null,
    screens          text[],
    steering         text,
    created_by       text,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now()
);
create index if not exists run_presets_inst_idx on run_presets (installation_id);

alter table runs add column if not exists preset_id uuid references run_presets (id) on delete set null;
alter table runs add column if not exists preset_name text;
alter table runs add column if not exists color_scheme text;
alter table runs add column if not exists locale text;

-- The steps the tester took for each criterion, in a person's words ("Click **Archive
-- completed**"), for bug reports and fix prompts.
alter table criterion_results add column if not exists steps jsonb;
