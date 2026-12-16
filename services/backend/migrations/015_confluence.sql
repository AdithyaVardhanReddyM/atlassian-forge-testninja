-- Confluence: test report pages TestNinja keeps, the testing guide it reads, spot checks of a
-- sentence on a page.

-- One installation covers Jira and Confluence on a site; each product's calls go to its own
-- address with a token from that product's invocations.
alter table installations add column if not exists confluence_base_url text;
alter table installations add column if not exists confluence_token text;
alter table installations add column if not exists confluence_token_at timestamptz;
alter table installations add column if not exists environment_id text;     -- for macro keys
alter table installations add column if not exists confluence_space_id text;
alter table installations add column if not exists confluence_space_key text;
alter table installations add column if not exists reports_parent_id text;  -- "TestNinja test reports"
alter table installations add column if not exists report_epics boolean not null default true;
alter table installations add column if not exists report_releases boolean not null default false;
alter table installations add column if not exists guide_page_id text;
alter table installations add column if not exists read_linked_pages boolean not null default true;

-- Pages TestNinja keeps up to date, one per epic (or project, for work items without one) and
-- per release.
create table if not exists report_pages (
    installation_id  text not null,
    kind             text not null,                   -- epic, project, release
    ref              text not null,                   -- epic key, project key, version id
    page_id          text not null,
    title            text,
    space_key        text,
    last_written_version integer,
    last_error       text,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now(),
    primary key (installation_id, kind, ref)
);

-- Practical notes the tester leaves for the next run ("Bulk archive is under the ⋯ menu").
alter table run_evidence add column if not exists next_notes jsonb not null default '[]';

-- A spot check: one sentence from a Confluence page, checked on an address of the team's app.
alter table runs add column if not exists page_id text;
alter table runs add column if not exists page_title text;

-- The address of the team's app that sentences on Confluence pages are checked against by
-- default (usually staging).
alter table installations add column if not exists check_address text;
