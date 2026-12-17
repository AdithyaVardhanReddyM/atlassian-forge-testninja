-- Visual changes and accessibility per page, failure analysis per check, and their settings.

-- Each page the tester visited, checked after the criteria on each Chrome screen size: a
-- full-page screenshot of the preview and of the address it is compared with, the regions that
-- changed, the model's reading of them, and an accessibility audit of both.
create table if not exists page_checks (
    id              uuid primary key default gen_random_uuid(),
    run_id          uuid not null references runs (id) on delete cascade,
    seq             integer not null default 0,
    screen          text not null,
    url             text not null,
    path            text not null,
    title           text,
    capture_path    text,
    width           integer,
    height          integer,
    compare_url     text,
    compare_label   text,
    compare_path    text,
    compare_height  integer,
    visual_state    text,             -- changed, same, no_compare, sign_in, failed
    visual_note     text,
    diff_percent    numeric(7, 3),
    regions         jsonb not null default '[]',
    triage          jsonb,            -- {summary, changes: [{n, what, kind, expected, why}]}
    a11y            jsonb,            -- {rules: [...], passes, incomplete, score, newElements, before}
    review          text,             -- accepted, rejected (a person's call on the visual change)
    review_note     text,
    reviewed_by     text,
    reviewed_at     timestamptz,
    created_at      timestamptz not null default now()
);
create index if not exists page_checks_run_idx on page_checks (run_id, seq);

-- Why a check failed, worked out after the run from everything it left behind.
create table if not exists failure_analyses (
    run_id      uuid not null references runs (id) on delete cascade,
    position    integer not null,
    analysis    jsonb not null,
    category    text,
    helpful     boolean,
    feedback_by text,
    created_at  timestamptz not null default now(),
    primary key (run_id, position)
);

-- The address pages are compared with, as resolved for the run (cached for the runner).
alter table runs add column if not exists compare_url text;
alter table runs add column if not exists compare_label text;

-- Settings: on by default; WCAG 2.2 AA; compare runs without a pull request against this
-- address (the staging address when empty); whether new serious accessibility issues need a
-- reason to approve.
alter table installations add column if not exists visual_checks boolean not null default true;
alter table installations add column if not exists a11y_checks boolean not null default true;
alter table installations add column if not exists a11y_standard text not null default 'wcag22aa';
alter table installations add column if not exists compare_address text;
alter table installations add column if not exists a11y_gate text not null default 'report';
