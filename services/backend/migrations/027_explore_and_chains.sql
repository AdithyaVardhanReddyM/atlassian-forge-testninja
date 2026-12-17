-- Exploring the unpredictable way: the team's own instructions for explorers ("after each
-- button, go back before going forward twice").
alter table explorations add column if not exists instructions text;

-- Chained suite tests: a test that starts where another one ended (sign in, then check out,
-- then return the order), in the same browser, after it passed.
alter table suite_tests add column if not exists after_test_id uuid;
alter table criterion_results add column if not exists after_position integer;
