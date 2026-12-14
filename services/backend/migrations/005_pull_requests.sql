-- Phase 2: pull requests from code hosts, linked to a Jira site; approvals bound to a commit.

-- Latest app tokens Forge sent with an invocation, so the backend can call Jira or Bitbucket
-- when an event arrives from the other product. Short-lived; refreshed by scheduled triggers.
alter table installations add column if not exists product text not null default 'jira';
alter table installations add column if not exists system_token text;
alter table installations add column if not exists token_seen_at timestamptz;
-- For a Bitbucket installation: its workspace and the Jira installation it reports to.
alter table installations add column if not exists workspace_uuid text;
alter table installations add column if not exists workspace_slug text;
alter table installations add column if not exists linked_jira_installation text;

create table if not exists pull_requests (
    id                 uuid primary key default gen_random_uuid(),
    host               text not null,                  -- bitbucket, github
    host_installation  text not null,                  -- the code host app's installation id
    jira_installation  text,                           -- the linked Jira installation, when known
    workspace_uuid     text,
    repo_uuid          text not null,
    repo_slug          text,
    repo_full_name     text,
    pr_number          integer not null,
    title              text,
    author_account_id  text,
    source_branch      text,
    head_commit        text,
    state              text not null default 'open',   -- open, merged, declined
    draft              boolean not null default false,
    issue_key          text,
    preview_url        text,
    comment_id         text,                           -- the one comment TestNinja keeps updated
    created_at         timestamptz not null default now(),
    updated_at         timestamptz not null default now(),
    unique (host, repo_uuid, pr_number)
);
create index if not exists pull_requests_issue_idx on pull_requests (jira_installation, issue_key);
create index if not exists pull_requests_commit_idx on pull_requests (repo_uuid, head_commit);

alter table runs add column if not exists pull_request_id uuid references pull_requests (id) on delete set null;
alter table runs add column if not exists outdated boolean not null default false;

create table if not exists approvals (
    id                 uuid primary key default gen_random_uuid(),
    pull_request_id    uuid not null references pull_requests (id) on delete cascade,
    commit_sha         text not null,
    run_id             uuid references runs (id) on delete set null,
    decision           text not null,                  -- approved, changes_requested
    reason             text,
    account_id         text not null,
    created_at         timestamptz not null default now()
);
create index if not exists approvals_pr_idx on approvals (pull_request_id, commit_sha, created_at desc);
