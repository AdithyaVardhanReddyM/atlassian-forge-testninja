-- Places: a run tests the preview from other countries (TestNinja's exit points or a team's
-- own proxy). Each web check is made once per place; `place` null means the runner's own
-- connection, as before.
alter table runs add column if not exists places text[];
alter table criterion_results add column if not exists place text;
alter table run_presets add column if not exists places text[];
alter table installations add column if not exists agent_places text[];
alter table explorations add column if not exists place text;

-- A team's own exit: a proxy in a country (any country, or residential addresses).
create table if not exists custom_places (
  id uuid primary key default gen_random_uuid(),
  installation_id text not null,
  name text not null,
  country text not null,
  city text,
  locale text,
  timezone text,
  proxy_ciphertext text not null,
  proxy_host text,
  created_by text,
  created_at timestamptz not null default now()
);
create index if not exists custom_places_installation on custom_places (installation_id);

-- How each place was seen by Cloudflare on a run (country, data centre), or why it failed.
alter table run_evidence add column if not exists places jsonb;
