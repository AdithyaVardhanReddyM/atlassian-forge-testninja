-- Mobile apps: app builds a pipeline (or a person) gives TestNinja, and runs that test them on
-- cloud Android and iPhone devices (see builds.py and the runner's mobile.py).

-- One app build: an Android .apk or an iOS simulator build (.app in a .zip). The file lives in
-- the evidence bucket under builds/, or at a download address someone gave.
create table if not exists app_builds (
    id                 uuid primary key default gen_random_uuid(),
    jira_installation  text not null,
    platform           text not null,                  -- android, ios
    state              text not null default 'uploading',  -- uploading, ready, failed
    source             text not null,                  -- pipeline, upload, link
    file_name          text,
    file_path          text,                           -- object path in the evidence bucket
    download_url       text,                           -- a link someone gave, instead of a file
    size_bytes         bigint,
    app_id             text,                           -- package name or bundle id
    app_name           text,
    version            text,
    build_number       text,
    host               text,                           -- bitbucket, github
    repo_uuid          text,
    repo_full_name     text,                           -- lower case
    commit_sha         text,
    branch             text,
    pull_request       integer,
    issue_key          text,                           -- from the branch, or chosen in Jira
    build_url          text,                           -- the pipeline run that made it
    name               text,                           -- shown in messages, such as "Android debug"
    problem            text,                           -- why a build could not be used
    created_by         text,                           -- Atlassian account id, for uploads in Jira
    created_at         timestamptz not null default now(),
    ready_at           timestamptz
);
create index if not exists app_builds_commit_idx
    on app_builds (jira_installation, commit_sha) where state = 'ready';
create index if not exists app_builds_issue_idx
    on app_builds (jira_installation, issue_key, created_at desc);
create index if not exists app_builds_recent_idx
    on app_builds (jira_installation, created_at desc);

-- A run on app builds has no preview address of its own.
alter table runs alter column preview_url drop not null;
-- {"android": {"id", "name", "version", "appId", "commit"}, "ios": {...}}
alter table runs add column if not exists app_builds jsonb;
-- {"android": {"model": "phone", "os": "15"}, "ios": {"model": "iphone", "os": "26"}}
alter table runs add column if not exists devices jsonb;

-- One recording per phone (offsets of a phone's results point into its own recording), the two
-- phones side by side, and what the app logged when it crashed or failed.
alter table run_evidence add column if not exists device_recordings jsonb not null default '[]';
alter table run_evidence add column if not exists side_by_side_path text;
alter table run_evidence add column if not exists app_problems jsonb not null default '[]';
alter table run_evidence add column if not exists device_labels jsonb;

-- The site's mobile settings: default devices, and whether a pull request with an app build is
-- tested on the phones automatically.
alter table installations add column if not exists mobile_settings jsonb not null default '{}';
