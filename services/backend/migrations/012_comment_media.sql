-- Pictures in pull request comments: a short clip of each failed step, the setting that
-- decides where pictures may appear, and whether the repository is private.
alter table criterion_results add column if not exists clip_path text;
alter table installations add column if not exists pr_media text not null default 'private';
alter table pull_requests add column if not exists repo_private boolean;
