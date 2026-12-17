-- Slack, Microsoft Teams and Google Chat: incoming webhooks TestNinja posts to when a work
-- item's testing changes state (failed, waiting for a reviewer, approved, changes requested).
-- Off until an admin adds one. The address is a secret (anyone holding it can post), so it is
-- sealed like test account passwords and only its host and last characters are shown.
create table if not exists chat_webhooks (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null,
    kind             text not null,                  -- slack, teams, google_chat
    label            text not null,
    url_sealed       text not null,
    url_hint         text not null,
    events           text[] not null default array['failed', 'awaiting', 'approved', 'changes'],
    projects         text[] not null default '{}',   -- empty: every project
    created_by       text,
    created_at       timestamptz not null default now(),
    last_sent_at     timestamptz,
    last_error       text,
    last_error_at    timestamptz
);
create index if not exists chat_webhooks_installation_idx on chat_webhooks (installation_id);
