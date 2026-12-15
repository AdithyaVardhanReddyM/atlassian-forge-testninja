-- Phase 3: GitHub.

-- Installations of the TestNinja GitHub App. One is linked to a Jira site only after the person
-- connecting it signs in with GitHub and GitHub confirms they can manage that installation.
create table if not exists github_installations (
    installation_id           bigint primary key,
    account_login             text not null,
    account_id                bigint,
    account_type              text,                     -- User, Organization
    repository_selection      text,                     -- all, selected
    linked_jira_installation  text,
    linked_by                 text,                     -- the Atlassian account that connected it
    linked_at                 timestamptz,
    suspended_at              timestamptz,
    removed_at                timestamptz,
    created_at                timestamptz not null default now(),
    updated_at                timestamptz not null default now()
);
create index if not exists github_installations_jira_idx
    on github_installations (linked_jira_installation);

-- The GitHub account of a Jira user, from signing in with GitHub. Needed to tell whether the
-- person approving a GitHub pull request in Jira wrote it.
create table if not exists github_users (
    jira_installation  text not null,
    account_id         text not null,                   -- Atlassian account
    github_user_id     bigint not null,
    github_login       text not null,
    linked_at          timestamptz not null default now(),
    primary key (jira_installation, account_id)
);

-- The TestNinja check run on the head commit (GitHub), and what was last published to it.
alter table pull_requests add column if not exists check_run_id bigint;
alter table pull_requests add column if not exists check_sha text;
alter table pull_requests add column if not exists check_digest text;
alter table pull_requests add column if not exists author_name text;
alter table pull_requests add column if not exists html_url text;
-- A pull request from a fork runs someone else's code: no test account signs in on it.
alter table pull_requests add column if not exists from_fork boolean not null default false;
