-- One row per Forge app installation (Jira/Confluence site or Bitbucket workspace).
create table if not exists installations (
    installation_id text primary key,
    app_environment text not null,
    cloud_id        text,
    site_url        text,
    first_seen_at   timestamptz not null default now(),
    last_seen_at    timestamptz not null default now()
);
