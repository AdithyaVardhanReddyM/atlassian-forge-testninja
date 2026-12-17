-- AI checks: conversations with an app's AI feature (a chat, an assistant, AI search), judged
-- against rules it must always follow. They send messages to the team's own AI, which costs the
-- team money, so a run never starts without a person pressing Run on a plan that says how many
-- messages it sends, and the limits below are counted by the backend, message by message.
create table if not exists ai_checks (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null,
    issue_key        text,
    name             text not null,
    url              text,
    how_to_open      text,
    rules            jsonb not null default '[]',
    conversations    jsonb not null default '[]',
    turns            integer not null default 3,
    created_by       text,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now()
);
create index if not exists ai_checks_issue_idx on ai_checks (installation_id, issue_key);

alter table runs add column if not exists ai_check_id uuid;
alter table runs add column if not exists ai_budget integer;
alter table runs add column if not exists ai_sent integer not null default 0;

create table if not exists ai_conversations (
    id               uuid primary key default gen_random_uuid(),
    run_id           uuid not null references runs (id) on delete cascade,
    idx              integer not null,
    persona          text,
    language         text,
    goal             text,
    state            text not null default 'pending',   -- pending, running, done, stopped, failed
    messages         jsonb not null default '[]',
    verdicts         jsonb not null default '[]',
    note             text,
    screenshot_path  text,
    created_at       timestamptz not null default now(),
    unique (run_id, idx)
);

alter table installations add column if not exists ai_run_cap integer not null default 20;
alter table installations add column if not exists ai_day_cap integer not null default 100;
alter table installations add column if not exists ai_turn_cap integer not null default 4;
alter table installations add column if not exists ai_on_prs boolean not null default false;
alter table installations add column if not exists ai_pr_cap integer not null default 10;
