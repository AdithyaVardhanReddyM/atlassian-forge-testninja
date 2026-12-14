-- What the agent should know about the ticket beyond its criteria: the summary and the rest of
-- the description (for example "released behind the bulk-archive feature flag").
alter table runs add column if not exists ticket_summary text;
alter table runs add column if not exists ticket_context text;
