---
name: test-suites
description: Create test suites from product documents, run them on a staging or preview address, and read their results; test a Jira work item's acceptance criteria. Use when someone asks to test a feature, a flow, a spec page or an API with TestNinja.
---

# Testing with TestNinja

TestNinja tests a team's app in a real browser (and its API), records every run, and reports
each check as passed, failed or could not verify, with what was expected and what was seen.

## Create a test suite

Use `testninja-suite-create` when someone wants lasting tests for a feature, a user flow or an API.

- `name`: a short name such as "Checkout".
- `address`: the app to explore, such as the staging site (https://...). Ask for it if missing.
- `documents`: the Confluence page links, work item keys (an epic is fine) and other links to read,
  in one text. Include an OpenAPI or Swagger link for API tests.
- `goal`: what the person wants covered, in their words.

TestNinja reads the documents, explores the app and proposes tests for review on the TestNinja
page in Jira (about ten minutes). Never ask for passwords: TestNinja signs in with the site's saved
test account, and accounts are added in TestNinja, not in chat.

## Run a suite and read results

- `testninja-suite-run` with the suite's name, and optionally an `address` (a pull request's preview).
- `testninja-suite-results` with the suite's name for its latest run, or without one to list suites.

## Test one work item

- `testninja-run-action` with `issueKey` tests the work item's acceptance criteria on its pull
  request's preview. `screens` may say "desktop and phone", "firefox and safari" or "every browser".
- `testninja-result-action` with `issueKey` reads the latest result.

Report results plainly: what failed and what was seen, then where to watch the recording.
