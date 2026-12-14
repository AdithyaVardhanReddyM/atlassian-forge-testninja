-- Saved test accounts, per installation. Passwords are encrypted by the backend before they
-- are stored (see secrets_box.py) and are only ever handed to a runner, for one run.
create table if not exists test_accounts (
    id                 uuid primary key default gen_random_uuid(),
    installation_id    text not null references installations (installation_id),
    label              text not null,                     -- role, e.g. "Reviewer", "Admin"
    login_url          text,                              -- where to sign in; empty = preview start page
    username           text not null,
    secret_ciphertext  text,                              -- Fernet token; null = no password
    notes              text,                              -- hints for the agent (2FA off, SSO button…)
    is_default         boolean not null default false,
    created_by         text,
    created_at         timestamptz not null default now(),
    updated_at         timestamptz not null default now(),
    last_checked_at    timestamptz,
    last_login_ok_at   timestamptz,
    last_login_error   text
);
create index if not exists test_accounts_inst_idx on test_accounts (installation_id);

alter table runs add column if not exists test_account_id uuid references test_accounts (id) on delete set null;
alter table runs add column if not exists purpose text not null default 'test';   -- test, login_check
