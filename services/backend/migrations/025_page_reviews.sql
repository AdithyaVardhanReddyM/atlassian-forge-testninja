-- UI review and localization: what a careful look at each visited page found (runner
-- review.py). One row per page per browser and place; findings carry boxes as fractions of the
-- saved picture and the map problem each became.
create table if not exists page_reviews (
    id               uuid primary key default gen_random_uuid(),
    run_id           uuid not null references runs (id) on delete cascade,
    installation_id  text not null,
    app              text,
    url              text not null,
    path             text,
    screen           text,
    place            text,
    locale           text,
    image_path       text,
    width            integer,
    height           integer,
    title            text,
    summary          text,
    ui               boolean not null default false,
    l10n             boolean not null default false,
    findings         jsonb not null default '[]',
    created_at       timestamptz not null default now()
);
create index if not exists page_reviews_run_idx on page_reviews (run_id);

alter table installations add column if not exists ui_review boolean not null default true;
alter table installations add column if not exists l10n_review text not null default 'auto';
