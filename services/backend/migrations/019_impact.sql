-- Blast radius: what a pull request's changes reach (files, areas of the app, flows) and which
-- tests were picked for it because of that.
create table if not exists impact_maps (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null,
    pull_request_id  uuid,
    commit_sha       text,
    issue_key        text,
    graph            jsonb not null,
    summary          text,
    created_at       timestamptz not null default now()
);
create unique index if not exists impact_maps_commit_idx
    on impact_maps (installation_id, pull_request_id, commit_sha);
alter table runs add column if not exists impact_id uuid;
