-- Gaps someone asked TestNinja to cover (coverage.py, "Cover with TestNinja" on the app map).
-- The map shows each one as being explored while its run goes on, and as waiting in the suite
-- once the run has proposed tests, until a run covers the gap and it leaves the map.
create table if not exists gap_covers (
    installation_id  text not null,
    app              text not null,
    gap_id           text not null,
    run_id           uuid not null,
    suite_id         uuid,
    asked_by         text,
    created_at       timestamptz not null default now(),
    primary key (installation_id, app, gap_id, run_id)
);
create index if not exists gap_covers_by_app on gap_covers (installation_id, app, created_at desc);
