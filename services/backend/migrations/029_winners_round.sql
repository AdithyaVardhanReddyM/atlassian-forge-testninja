-- Ideas from the Codegeist 2025 winners (docs/ideas-from-2025-winners.md).

-- Questions TestNinja asks when it cannot go on (questions.py): a work item without acceptance
-- criteria, a pull request without a preview address, a check that needs a sign-in TestNinja
-- does not have. TestNinja comments on the work item and mentions the person; the answer comes
-- as a reply, in the panel, or (for a sign-in) through a one-time form, and the run then starts.
create table if not exists questions (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null references installations (installation_id),
    issue_key        text not null,
    kind             text not null,                  -- criteria, preview, sign_in
    state            text not null default 'open',   -- open, answered, dismissed
    asked_of         text,                           -- the Atlassian account mentioned
    comment_id       text,
    draft            jsonb,                          -- proposed criteria, the role to sign in as
    detail           text,                           -- what stopped TestNinja, in words
    resume           jsonb not null default '{}',    -- how to start again: {via, ...}
    answer           jsonb,
    answered_by      text,
    form_token_hash  text,                           -- sha256 of the one-time form token
    form_expires_at  timestamptz,
    created_at       timestamptz not null default now(),
    answered_at      timestamptz
);
create unique index if not exists questions_open_idx
    on questions (installation_id, issue_key, kind) where state = 'open';
create index if not exists questions_asked_idx on questions (installation_id, asked_of, state);

-- Checks for a person (personchecks.py): checks a browser cannot do. Marked "[by hand]" on the
-- work item, or handed over from the panel. The run skips them; the person says it works or
-- what is wrong, and the result counts like any other.
create table if not exists person_checks (
    installation_id  text not null references installations (installation_id),
    issue_key        text not null,
    criterion_norm   text not null,                  -- lower-cased, spaces collapsed
    criterion        text not null,
    assignee         text,                           -- Atlassian account id, or nobody yet
    assigned_by      text,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now(),
    primary key (installation_id, issue_key, criterion_norm)
);
alter table criterion_results add column if not exists by_person boolean not null default false;
alter table criterion_results add column if not exists checked_by text;
alter table criterion_results add column if not exists checked_at timestamptz;
alter table criterion_results add column if not exists check_note text;

-- Customer reports from Jira Service Management (customers.py): TestNinja reproduces a
-- request on the live app, files the bug for developers with what should happen as its
-- acceptance criteria, and when the fix is tested, approved and merged it adds an internal note
-- to the request and drafts the reply to the customer.
create table if not exists customer_reports (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null references installations (installation_id),
    request_key      text not null,
    state            text not null default 'new',    -- new, reproducing, reproduced,
                                                     -- not_reproduced, bug_filed, fixed, replied
    criteria         jsonb not null default '[]',    -- what should happen, from the request
    steps            jsonb not null default '[]',    -- what the customer did
    address          text,                           -- where it was reproduced
    run_id           uuid references runs (id) on delete set null,
    bug_key          text,
    fix              jsonb,                          -- {prId, host, repo, number, url, runId,
                                                     --  approvedBy, mergedAt, passed, total}
    note_comment_id  text,
    reply_draft      text,
    reply_kind       text,                           -- fixed, more_info
    replied_at       timestamptz,
    replied_by       text,
    created_by       text,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now(),
    unique (installation_id, request_key)
);
create index if not exists customer_reports_bug_idx on customer_reports (installation_id, bug_key);
-- Where customers' problems are reproduced, and where their bugs are filed.
alter table installations add column if not exists live_address text;
alter table installations add column if not exists bug_project text;

-- Spec pages that no longer match the app (specdrift.py): sentences in a work item's linked
-- Confluence pages that the tested, merged app now contradicts, each with an inline comment.
create table if not exists spec_findings (
    id               uuid primary key default gen_random_uuid(),
    installation_id  text not null references installations (installation_id),
    issue_key        text not null,
    page_id          text not null,
    page_title       text,
    page_url         text,
    sentence         text not null,
    now_does         text,                           -- what the app does instead
    run_id           uuid references runs (id) on delete set null,
    pull_request_id  uuid,
    position         integer,                        -- the criterion that showed it
    comment_id       text,
    comment_url      text,
    comment_error    text,
    state            text not null default 'open',   -- open, resolved, dismissed
    created_at       timestamptz not null default now()
);
create unique index if not exists spec_findings_sentence_idx
    on spec_findings (installation_id, page_id, md5(sentence));
create index if not exists spec_findings_issue_idx on spec_findings (installation_id, issue_key);

-- The first-open welcome on the TestNinja page: shown until someone picks a path or closes it.
alter table installations add column if not exists welcome_done_at timestamptz;

-- Two more chat events: TestNinja needs an answer (a question above), and a customer's problem
-- is fixed. Existing webhooks get them too; people can turn them off per webhook.
update chat_webhooks set events = events || array['question']
    where not ('question' = any(events));
update chat_webhooks set events = events || array['customer']
    where not ('customer' = any(events));
alter table chat_webhooks alter column events
    set default array['failed', 'awaiting', 'approved', 'changes', 'question', 'customer'];
