-- A Vercel token per Jira installation, so TestNinja can turn the Vercel dashboard link in a
-- Bitbucket build status into the preview's own address. Sealed with secrets_box.
create table if not exists vercel_connections (
    installation_id    text primary key,
    token_ciphertext   text not null,
    account_name       text,
    connected_at       timestamptz not null default now()
);
