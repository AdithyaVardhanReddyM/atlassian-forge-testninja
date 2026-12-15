-- Jira site setting: may the author of a pull request approve their own commit? Off by default;
-- solo developers and small teams turn it on in TestNinja settings.
alter table installations add column if not exists allow_self_approval boolean not null default false;
