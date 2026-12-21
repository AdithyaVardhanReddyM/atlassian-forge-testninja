-- A team's own AI model (own_model.py, settings → AI model): TestNinja's tester, explorers,
-- page and design checks, Rovo answers and every other model call then go to the team's
-- provider with the team's key. No provider: TestNinja's own model, as before.
alter table installations add column if not exists model_provider text;    -- openai, anthropic, gemini, openrouter, compatible
alter table installations add column if not exists model_name text;
alter table installations add column if not exists model_base_url text;     -- compatible only
alter table installations add column if not exists model_key_sealed text;   -- secrets_box.seal
alter table installations add column if not exists model_key_hint text;     -- last four characters
alter table installations add column if not exists model_checked_at timestamptz;
