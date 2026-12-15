-- Finding and reaching previews on any hosting (see previews.py).

-- Which commit is running at which address. Every way TestNinja learns a preview writes here:
-- the TestNinja pipeline step, build statuses, Vercel, address rules, links in comments.
-- A pull request can be tested once its head commit is running at an address TestNinja can
-- reach. A later report of another commit at the same address supersedes the earlier one, so
-- a shared server (qa2, staging) is never tested as running a commit it no longer runs.
create table if not exists deployments (
    id                 uuid primary key default gen_random_uuid(),
    jira_installation  text not null,
    host               text not null,                  -- bitbucket, github
    repo_uuid          text,
    repo_full_name     text,                           -- lower case, "workspace/repo"
    commit_sha         text not null,
    url                text,                           -- empty for a failed build
    environment        text,                           -- preview, qa2, staging (from the step)
    source             text not null,                  -- pipeline, build_status, vercel, address_rule, comment, description
    source_detail      text,                           -- the build's name, the pipeline's link
    state              text not null default 'ready',  -- ready, building, failed
    trusted            boolean not null default true,  -- false: a link anyone could have posted
    pull_request       integer,
    branch             text,
    reported_at        timestamptz not null default now(),
    superseded_at      timestamptz
);
create unique index if not exists deployments_unique_idx
    on deployments (jira_installation, host, coalesce(repo_uuid, repo_full_name), commit_sha,
                    coalesce(url, ''), source);
create index if not exists deployments_commit_idx on deployments (jira_installation, commit_sha);
create index if not exists deployments_url_idx on deployments (jira_installation, url);

-- The team's own addresses (previews, staging, sign-in pages), one pattern per entry, such as
-- "*.preview.acme.com". Links on them are accepted wherever they appear, they decide which
-- preview is tested when a commit has several, and test passwords are typed only there.
alter table installations add column if not exists app_addresses jsonb not null default '[]';

-- Address rules: where a repository's previews live when nothing reports them, such as
-- https://pr-{pr}.preview.acme.com. A version page, when set, must show the commit first.
create table if not exists address_rules (
    id                 uuid primary key default gen_random_uuid(),
    jira_installation  text not null,
    repository         text,                           -- "workspace/repo"; null = every repository
    template           text not null,
    version_path       text,
    created_by         text,
    created_at         timestamptz not null default now()
);
create index if not exists address_rules_inst_idx on address_rules (jira_installation);

-- Preview access: secrets that get the browser past a preview's protection, each sent only to
-- the addresses it is saved for. kind: vercel (protection bypass), basic (user and password),
-- header (any header, such as a Cloudflare Access service token). Sealed with secrets_box.
create table if not exists preview_access (
    id                 uuid primary key default gen_random_uuid(),
    jira_installation  text not null,
    addresses          text not null,                  -- pattern, such as "*-acme.vercel.app"
    kind               text not null,
    name               text,                           -- header name, or basic-auth user
    secret_ciphertext  text not null,
    created_by         text,
    created_at         timestamptz not null default now()
);
create index if not exists preview_access_inst_idx on preview_access (jira_installation);

-- The key a pipeline sends with the TestNinja step. One per Jira site; only its hash is kept.
create table if not exists report_keys (
    jira_installation  text primary key,
    key_hash           text not null unique,
    hint               text not null,                  -- last four characters, to recognise it
    created_by         text,
    created_at         timestamptz not null default now(),
    last_used_at       timestamptz
);

-- Where a pull request's preview came from, and what to tell people while there is none.
alter table pull_requests add column if not exists preview_source text;
alter table pull_requests add column if not exists preview_trusted boolean not null default true;
alter table pull_requests add column if not exists preview_state text;   -- waiting, failed
alter table pull_requests add column if not exists preview_note text;    -- Markdown

-- A run on an address anyone could have posted (a link in a comment) gets no test password
-- unless the address is one of the team's own.
alter table runs add column if not exists preview_trusted boolean not null default true;
