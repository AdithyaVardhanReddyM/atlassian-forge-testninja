-- Phase 2 finish: re-runs requested in pull request comments, and checking failures against
-- the branch the pull request merges into.

-- Where the pull request merges to, so a failure can be tried there too.
alter table pull_requests add column if not exists destination_branch text;
alter table pull_requests add column if not exists destination_commit text;

-- A baseline run repeats a pull request run's failed criteria on the destination branch.
-- purpose: test, login_check, baseline.
alter table runs add column if not exists baseline_of uuid references runs (id) on delete cascade;
alter table runs add column if not exists baseline_branch text;
-- On a pull request run: why the destination branch could not be checked, if it could not.
alter table runs add column if not exists baseline_note text;
create index if not exists runs_baseline_idx on runs (baseline_of) where baseline_of is not null;

-- On a pull request run's result: the same criterion's result on the destination branch.
alter table criterion_results add column if not exists main_status text;
