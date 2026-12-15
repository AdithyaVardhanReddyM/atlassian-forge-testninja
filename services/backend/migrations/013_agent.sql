-- Phase 4: the agent.

-- Several screen sizes in one run. Each result says which screen it was checked on (desktop,
-- tablet, phone); runs.screens lists them in the order they were tested.
alter table criterion_results add column if not exists screen text;
alter table runs add column if not exists screens text[];

-- Runs started without anyone looking at the panel (assigning the work item to TestNinja,
-- moving it to a status, a comment, another agent) report their outcome somewhere:
-- {"comment": true} posts a comment on the work item, {"task": "<A2A task id>"} answers the
-- Rovo agent connector. reported_at is set once the report went out.
alter table runs add column if not exists report_to jsonb;
alter table runs add column if not exists reported_at timestamptz;

-- Jira site settings for the agent.
-- start_statuses: moving a work item into one of these statuses starts a run ([{id, name}]).
-- agent_screens: the screens a run started by the agent covers.
-- app_account_id: TestNinja's own Jira user, so its comments never count as requests.
alter table installations add column if not exists start_statuses jsonb not null default '[]';
alter table installations add column if not exists agent_screens text[] not null
    default '{desktop}';
alter table installations add column if not exists app_account_id text;

-- Keys that let another agent (an MCP client such as a coding agent) use TestNinja on one Jira
-- site. Only a hash is kept; the key is shown once, when it is created.
create table if not exists agent_keys (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null references installations (installation_id),
    label            text not null,
    key_hash         text not null unique,
    key_hint         text not null,                     -- the last four characters
    created_by       text,                              -- Atlassian account
    created_at       timestamptz not null default now(),
    last_used_at     timestamptz,
    revoked_at       timestamptz
);
create index if not exists agent_keys_installation_idx on agent_keys (installation_id);

-- Tasks from the Rovo agent connector (A2A), and the run each one started.
create table if not exists agent_tasks (
    id               text primary key,
    installation_id  text not null,
    context_id       text,
    issue_key        text,
    run_id           uuid references runs (id) on delete set null,
    state            text not null default 'submitted', -- A2A task states
    ask              text,                              -- what the person wrote (Rovo chat)
    reply            text,                              -- the last message sent back
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now()
);
create index if not exists agent_tasks_run_idx on agent_tasks (run_id);
