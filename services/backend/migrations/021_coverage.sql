-- The coverage map: the screens of each app the team tests, their controls, and what each run did
-- on them, read from the tester's own snapshots and actions (no extra browsing).

-- One row per screen of an app. app: "bitbucket:workspace/repo", "github:owner/repo", or
-- "web:host" for an address no repository is known for. path: the address's path with ids as
-- :id. controls: key -> {role, name, kind, row?, first, seen} (dates, so controls that left the
-- app drop out of the map); links: the screens this one links to.
create table if not exists app_screens (
    installation_id  text not null,
    app              text not null,
    path             text not null,
    title            text,
    platform         text not null default 'web',
    example_url      text,
    controls         jsonb not null default '{}',
    links            jsonb not null default '[]',
    found_by         text not null default 'test',       -- test, explore
    first_seen_at    timestamptz not null default now(),
    last_seen_at     timestamptz not null default now(),
    primary key (installation_id, app, path)
);

-- What one run did on one screen: used: control key -> {i: interactions, p: criterion
-- positions}; reached: the criteria worked on while there; checks: the criteria judged there.
create table if not exists screen_visits (
    run_id           uuid not null references runs (id) on delete cascade,
    installation_id  text not null,
    app              text not null,
    path             text not null,
    used             jsonb not null default '{}',
    reached          integer[] not null default '{}',
    checks           integer[] not null default '{}',
    browsers         text[] not null default '{}',
    created_at       timestamptz not null default now(),
    primary key (run_id, path)
);
create index if not exists screen_visits_app_idx
    on screen_visits (installation_id, app, created_at desc);

alter table runs add column if not exists app text;

-- The Confluence page each app's coverage is published to, refreshed after runs.
create table if not exists coverage_pages (
    installation_id  text not null,
    app              text not null,
    page_id          text not null,
    days             integer not null default 30,
    project          text,
    updated_at       timestamptz not null default now(),
    primary key (installation_id, app)
);
