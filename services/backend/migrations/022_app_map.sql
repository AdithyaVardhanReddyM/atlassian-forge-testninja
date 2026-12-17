-- The app map (appmap.py): what explorer agents and test runs saw of each app, screen by screen,
-- with pictures, the moves between screens, and the problems found; designs linked to screens and
-- checked against the built app (design.py); the same screen compared across platforms
-- (platforms.py).

-- An exploration: several explorer agents, each its own run (runs.purpose 'map'), that use the
-- app to map its screens and find problems. plan: one entry per explorer {focus, accountId}.
create table if not exists explorations (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null,
    app              text not null,
    address          text,                              -- a web address; null for app builds
    screens          text[] not null default '{desktop}', -- desktop, phone, tablet, android, ios
    app_builds       jsonb,                             -- {"android": {...}, "ios": {...}}
    explorers        integer not null default 3,
    minutes          integer not null default 10,
    strategy         text not null default 'balanced',  -- balanced, wide, deep
    focus            text,
    avoid            text,
    allow_changes    boolean not null default false,
    a11y             boolean not null default true,
    account_id       uuid,
    plan             jsonb not null default '[]',
    state            text not null default 'running',   -- running, finished, cancelled
    trigger          text not null default 'manual',    -- manual, pull_request, schedule, agent
    pull_request_id  uuid,
    commit_sha       text,
    started_by       text,
    summary          jsonb,
    created_at       timestamptz not null default now(),
    finished_at      timestamptz
);
create index if not exists explorations_app_idx
    on explorations (installation_id, app, created_at desc);

alter table runs add column if not exists exploration_id uuid;
alter table runs add column if not exists explorer integer;
create index if not exists runs_exploration_idx on runs (exploration_id) where exploration_id is not null;

-- Which explorer took which screen, so explorers spread over the app instead of repeating each
-- other. state: claimed (taken, not reached yet), visited.
create table if not exists exploration_screens (
    exploration_id   uuid not null references explorations (id) on delete cascade,
    path             text not null,
    explorer         integer not null,
    state            text not null default 'claimed',
    platform         text not null default 'web',
    at               timestamptz not null default now(),
    primary key (exploration_id, path, platform)
);

-- Pictures of each screen, from explorers (on arrival) and test runs (when a check is judged).
-- elements: what is on the screen, for comparing platforms and designs.
create table if not exists screen_captures (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null,
    app              text not null,
    path             text not null,
    platform         text not null default 'web',       -- web, ios, android
    device           text not null default 'desktop',   -- desktop, phone, tablet, firefox, ...
    source           text not null default 'test',      -- test, explore
    run_id           uuid references runs (id) on delete set null,
    exploration_id   uuid,
    image_path       text not null,
    width            integer,
    height           integer,
    title            text,
    url              text,
    elements         jsonb,
    created_at       timestamptz not null default now()
);
create index if not exists screen_captures_screen_idx
    on screen_captures (installation_id, app, path, created_at desc);

-- How people move between screens: from, to, the controls used (name -> times), and how often
-- tests and explorers made the move.
create table if not exists screen_moves (
    installation_id  text not null,
    app              text not null,
    from_path        text not null,
    to_path          text not null,
    via              jsonb not null default '{}',
    tests            integer not null default 0,
    explores         integer not null default 0,
    first_seen_at    timestamptz not null default now(),
    last_seen_at     timestamptz not null default now(),
    primary key (installation_id, app, from_path, to_path)
);

-- Problems explorers find, pinned to the screen they were on. The same problem found again is
-- one row (fingerprint), seen once more.
create table if not exists map_problems (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null,
    app              text not null,
    path             text not null,
    fingerprint      text not null,
    kind             text not null,     -- crash, error, request, broken_link, a11y, visual, slow, behaviour
    severity         text not null default 'medium',    -- high, medium, low
    title            text not null,
    detail           text,
    evidence         jsonb not null default '{}',
    platform         text,
    device           text,
    exploration_id   uuid,
    run_id           uuid references runs (id) on delete set null,
    seen             integer not null default 1,
    state            text not null default 'open',      -- open, dismissed, filed
    bug_key          text,
    dismissed_by     text,
    note             text,
    first_seen_at    timestamptz not null default now(),
    last_seen_at     timestamptz not null default now(),
    unique (installation_id, app, fingerprint)
);
create index if not exists map_problems_app_idx
    on map_problems (installation_id, app, state, last_seen_at desc);

-- Designs: a Figma frame linked to a screen of an app; every run or explorer that reaches the
-- screen compares the built screen with it.
alter table installations add column if not exists figma_token text;      -- sealed
alter table installations add column if not exists figma_user text;
alter table installations add column if not exists design_checks boolean not null default true;
alter table installations add column if not exists design_gate text not null default 'report';
alter table installations add column if not exists explore_prs boolean not null default false;
alter table installations add column if not exists platform_checks boolean not null default true;

create table if not exists design_links (
    installation_id  text not null,
    app              text not null,
    path             text not null,
    file_key         text not null,
    node_id          text not null,
    url              text not null,
    name             text,
    width            integer,
    height           integer,
    thumb_path       text,
    linked_by        text,
    created_at       timestamptz not null default now(),
    primary key (installation_id, app, path)
);

-- One design compared with the built screen. differences: [{n, kind, what, severity,
-- design: {x, y, w, h}, built: {x, y, w, h}, expected}].
create table if not exists design_checks (
    id               uuid primary key default gen_random_uuid(),
    run_id           uuid references runs (id) on delete cascade,
    installation_id  text not null,
    app              text,
    path             text,
    file_key         text,
    node_id          text,
    figma_url        text,
    frame_name       text,
    page_url         text,
    screen           text,
    source           text not null default 'work_item',  -- work_item, screen
    design_path      text,
    built_path       text,
    width            integer,
    height           integer,
    built_height     integer,
    state            text not null,     -- match, drift, failed, no_page
    note             text,
    differences      jsonb not null default '[]',
    summary          text,
    review           jsonb,
    created_at       timestamptz not null default now()
);
create index if not exists design_checks_run_idx on design_checks (run_id);
create index if not exists design_checks_screen_idx
    on design_checks (installation_id, app, path, created_at desc);

-- The same check (or screen) on two platforms side by side: iPhone and Android, or Chrome and
-- another browser. differences: [{n, kind, what, a: box, b: box, platformNormal, expected}].
create table if not exists platform_checks (
    id               uuid primary key default gen_random_uuid(),
    run_id           uuid references runs (id) on delete cascade,
    installation_id  text not null,
    app              text,
    path             text,
    criterion        text,
    position_a       integer,
    position_b       integer,
    screen_a         text not null,
    screen_b         text not null,
    label_a          text,
    label_b          text,
    image_a          text,
    image_b          text,
    width_a          integer,
    height_a         integer,
    width_b          integer,
    height_b         integer,
    state            text not null,     -- same, different, failed
    differences      jsonb not null default '[]',
    summary          text,
    created_at       timestamptz not null default now()
);
create index if not exists platform_checks_run_idx on platform_checks (run_id);
create index if not exists platform_checks_screen_idx
    on platform_checks (installation_id, app, path, created_at desc);

-- Differences a person marked as expected on these platforms; later checks mark them the same.
create table if not exists platform_expected (
    installation_id  text not null,
    app              text not null,
    fingerprint      text not null,
    what             text,
    marked_by        text,
    created_at       timestamptz not null default now(),
    primary key (installation_id, app, fingerprint)
);

-- The pictures already on each app's Confluence page: screen path -> {image, fileId, width,
-- height}, so a refresh uploads only the pictures that changed.
alter table coverage_pages add column if not exists pictures jsonb not null default '{}';
