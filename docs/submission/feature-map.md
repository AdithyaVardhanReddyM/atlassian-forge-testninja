# TestNinja feature map

Every feature and capability TestNinja has today, for writing the demo video's story and script. Checked on 18 Dec 2026 against the code on `main` (commit e8214d2: Forge manifest, Custom UI, backend and runner), the build plan, `docs/findings.md`, the project memory and the session transcripts.

**Status words**
- **Live**: deployed and seen working on a real site and a real pull request or work item (where it was seen is in brackets).
- **Deployed**: deployed to development and covered by automated tests, but nobody has watched it work end to end on a real site yet. Check it before filming.
- **Blocked**: can't be shown today, and why.

**Examples** are written as a production team would meet them. The sample app is ninja-tasks, a team task manager with sign-in, a task list (priority, search, archive), task detail, settings and billing, an "Ask Ninja" help assistant, and an Expo mobile app. "Today: KAN-x" means a work item on opensoftware already runs that scene. "Needs" means the sample app or the site needs something first.

Where things live, in short: the **Jira work item** (panel, lozenge, Activity tab, comments, fields), the **TestNinja page** in Jira (For you, Overview, Report, App map, Test suites, Approvals; also a tab in every project), **Jira settings > Apps > TestNinja** (14 tabs), the **pull request** (Bitbucket card and merge check, GitHub check run, one comment on both), **Confluence** pages, macros and menus, **Rovo** (agent and chat), and **MCP** for coding agents.

---

## 1. How a test run starts

| Feature | What it does | Where | Status | How to show it |
|---|---|---|---|---|
| Pull request opened or updated | Finds the work item key in the branch, title or commits and tests the new commit on its preview | Bitbucket, GitHub | Live (Bitbucket PR #2, GitHub PR #1) | A developer opens `feature/KAN-3-search` in Bitbucket; the Jira card says "Testing now" within a minute. Today: KAN-3 |
| Run from the work item | "Test now" with an address, screens, browsers, places and a preset | Jira panel | Live | A product manager re-tests a story on staging before sprint review, on Chrome and an iPhone-size screen |
| Status change | Moving a work item into a chosen status (for example "Ready for QA") starts a run | Jira workflow | Live (phase 4) | Dragging a card to "Ready for QA" on the sprint board starts testing; nobody presses Run |
| Assign to the agent | Picking TestNinja in the work item's Agents picker starts a run and posts results as a comment | Jira, Rovo | Live on one-atlas only (CLSD-7) | Assign a story to TestNinja like a teammate; it comments "3 of 3 passed" mentioning you. Needs: the Rovo site |
| @TestNinja mention and `/testninja` comment | "Re-test criterion 3 on a phone", "re-test the failed ones", "what failed?" | Jira comments | Mention live on one-atlas; `/testninja` deployed | "@TestNinja re-test the checkout criteria from Germany" in a comment |
| Pull request comment commands | Re-run, steer ("test as an admin"), "on both platforms", "from Japan" | PR comment | Live (KAN-5 "on both platforms") | Reviewer types `/testninja re-run on every browser` on the PR |
| Jira Automation actions | "Run TestNinja", "Get TestNinja result", "Run a test suite", "Get suite result", with values other rules use | Automation | Deployed | A rule: when a release is created, run the "Billing" suite on staging and post the result to the release |
| Bulk runs | Test many work items from a search, a sprint's menu or the backlog | Issue navigator, board | Deployed | Before sprint review, "Test this sprint with TestNinja" re-tests all 12 stories |
| Suite schedules | Run a suite daily, on weekdays or hourly | TestNinja page > Test suites | Deployed | The "Sign-in and billing" suite runs every weekday at 07:00 on production |
| Coding agent over MCP | `run_tests` from Claude Code, Cursor or any MCP client; waits for results | MCP | Live (Claude Code fixed ninja-tasks PR #2) | A coding agent pushes a fix, asks TestNinja, reads the failure, fixes again, and only then asks for review |
| Mobile build upload | A Bitbucket Pipe, a GitHub Action or `curl` sends the APK and iOS simulator build; the run starts when both arrive | CI, Jira panel | Live (KAN-5, ninja-tasks-mobile PR #1) | The CI build finishes and both phones start testing the PR. Today: KAN-5 |
| After a merge | A merged fix closes the loop on the customer's service request (section 9) | JSM | Live on one-atlas (CLSD-10) | Merge the fix; the customer's request gets "Fixed" and a drafted reply |

## 2. Before the run: the preview, sign-in and context

| Feature | What it does | Where | Status | How to show it |
|---|---|---|---|---|
| Finds the preview on any hosting | One record of which commit runs where, fed by the TestNinja CI step, GitHub deployments, Vercel, build statuses, address rules (`pr-{pr}.preview.acme.com` plus a version check) and links in comments | Backend, settings Previews tab | Live (Vercel on Bitbucket and GitHub; Pipe image published) | A team on Netlify adds the Bitbucket Pipe; the next PR is tested on `pr-418.preview.acme.com` |
| Waiting notes and "Preview build failed" | Says why it is waiting and the one thing to change | PR comment, Jira card | Live | The preview build fails; the PR says "Preview build failed" instead of a false test failure |
| Preview access | Vercel protection bypass, username and password, any header (Cloudflare Access), sent only to that address | Settings > Previews | Live (Vercel Authentication on ninja-tasks-gh) | Previews sit behind Cloudflare Access; TestNinja still gets in with a saved header |
| "Check my setup" | Shows where the latest open PRs would be tested and whether the browser gets in | Settings > Previews | Live | An admin presses it during setup and sees "PR #12: reachable, signed in" |
| Test accounts per role | Sealed credentials, "Test my login", last successful sign-in; typed only on trusted addresses | Settings > Test accounts | Live | Admin and viewer accounts; a criterion says "as a viewer, the Delete button is hidden" |
| Asks for missing criteria | Drafts criteria from the work item and its Confluence pages, asks the right person, writes them into the description on "yes", then runs | Jira comment, panel | Live (KAN-9) | A one-line story with no criteria: TestNinja asks the PM, who replies "yes", and testing starts |
| Asks where it runs | A PR with no preview after 20 minutes gets "where does this run?"; the reply's address is tested | Jira comment, panel | Live (MOBL-58 on one-atlas) | A service with no preview per PR: the developer replies with the staging address |
| One-time sign-in form | When checks hit a sign-in with no saved account, a single-use secure link saves one and re-tests; also corrects a rejected account | Jira comment, `/provide` page | Live (KAN-9) | "I couldn't do 5 checks on KAN-9: they need a signed-in account. Add one here." |
| Reads Confluence before testing | The testing guide, the report pages' Testing notes and Known issues, and spec pages linked to the work item | Confluence | Live (KAN-3) | The testing guide says "use the EU workspace for VAT"; the run follows it |
| Blast radius | Before a PR run, maps the changed files to app areas and adds the suite tests that cover them | Jira panel, PR comment (picture) | Live (KAN-2, Bitbucket PR #2) | A PR touches `pricing.ts`; TestNinja adds the three billing suite tests to the run |

## 3. The agent's run

| Feature | What it does | Where | Status | How to show it |
|---|---|---|---|---|
| Tests each acceptance criterion | A real browser, signed in; every criterion gets Passed, Failed (expected and seen), Could not verify (the blocker named), Not tested or Overridden; retries before a failure; works through all criteria | Jira panel | Live | "Search finds a task whatever the capitals": Failed, expected "Milk" for "milk", saw no results. Today: KAN-3 |
| Recording with a chapter per criterion | Screen recording with a visible cursor, each criterion a chapter, failure screenshots, GIF clips of failed steps | Panel, `/watch` page, PR comment | Live | Click a failed criterion and the video jumps to the moment it broke |
| Live view | Watch the agent's screen and its steps in words while it runs | Jira panel, `/live` page | Live (KAN-2) | The reviewer watches the agent sign in and type in the search box, steps ticking off |
| Logs | Console messages, network requests with timings and bodies (HAR), web vitals per page; secrets masked | Panel > Evidence | Deployed (in every web run since 17 Dec) | A failed check shows the `500` from `/api/tasks/search` beside it |
| Steering and presets | Free-text instructions; presets for dark mode, language and role | Panel, comments, settings | Deployed | "Re-run with preset: German, dark mode, viewer role" |
| Only new failures block | The same check on the main branch decides whether a failure is new | Panel, PR comment | Live (KAN-5: "Failed, passes on main") | "1 failure is new in this pull request; 1 already fails on main" |
| New commit, new run | Earlier results marked outdated, approval cleared, the new commit tested | Panel, PR | Live (phase 2 and 3 demos) | Developer pushes a fix; the old red result greys out and a new run starts |
| Checks by hand | Criteria marked `[by hand]` wait for a person ("It works" or "Found a problem"); they count for approval and Done | Panel, approvals log | Live (KAN-10) | "The welcome email arrives with the workspace name [by hand]": the PM ticks it |
| Chained suite tests | A suite test can start after another in the same browser; a chain stops when its first test fails | Suite runs | Deployed | "Create a workspace" then "Invite a teammate" then "Teammate sees the task" |
| Cost and time limits | Per-run limits; AI checks ask before spending credits (section 5) | Settings | Live | Not a scene; one line in the write-up |

## 4. Platforms

| Feature | What it does | Where | Status | How to show it |
|---|---|---|---|---|
| Desktop, phone and tablet sizes | Chrome at desktop, iPhone, iPad, Pixel and Galaxy sizes in one run, each recorded | Panel (screen picker, tabs) | Live | The new task-detail page tested on desktop and an iPhone-size screen side by side |
| Other browsers | Desktop Firefox and Microsoft Edge in their own sandboxes, Safari on a cloud iPhone, alongside Chrome | Panel, comments, MCP, presets | Live (Firefox on KAN-2; Edge and Safari in the "Task list" suite) | "On every browser": one result row per browser, with the browser logos |
| Native iOS and Android apps | Cloud iPhone simulator and Android emulator (Limrun), driven with agent-device; gestures, long-press, swipe | Panel (device grid, recordings) | Live (KAN-5, 7 of 8) | "Duplicate a task from the long-press menu": Android passes, iPhone names it "Copy of…". Today: KAN-5 |
| Platforms side by side | Matches the end screens of iPhone and Android (or two browsers) element by element and lists what a user would notice | Panel > Platforms | Live (KAN-5 re-run) | The two phones side by side with the differing label boxed |
| API checks | Calls the team's API from the sandbox with saved headers; checks are evaluated in code; values carried between API and UI | Panel > API evidence | Live (KAN-2, 6 of 8) | "POST /api/tasks returns 201 and the task appears in the list without a reload" |
| Places (run from other countries) | 27 countries through exit machines, or the team's own proxy; sets language and time zone; shows how Cloudflare sees the visitor | Panel (country chips, "By place"), settings Places | Live (KAN-2 from Germany and Japan); own proxy deployed | Billing page from Germany shows prices in euros and VAT; from Japan in yen. Needs: prices by country in ninja-tasks (today it always shows dollars) |

## 5. Checks beyond the acceptance criteria

| Feature | What it does | Where | Status | How to show it |
|---|---|---|---|---|
| Visual changes | Each visited page compared with the target branch's preview (or staging): row-matched pixel diff, numbered boxes, one model look saying whether the work item explains it; accept as the new look or reject | Panel > Visual, PR comment | Live (caught "1 open" vs "4 open" on KAN-2) | A PR about search also shifted the header count; TestNinja flags it as unexplained |
| Accessibility (WCAG 2.2 AA) | axe-core audit on both sides, so only issues the change brings in are new; severity, WCAG criterion, element, fix, prefilled bug; optional merge rule | Panel > Accessibility, settings Page checks | Live (KAN-6, GitHub PR #3; bug KAN-7; rule refused an approval) | A new icon-only "Clear search" button has no accessible name: serious, new in this PR, bug filed in one click |
| Design against Figma | Compares built pages with Figma frames: wording, font, colour, spacing, missing texts; slider or side by side; accept or reject | Panel > Design, settings Design | Blocked: needs the user's Figma token and a frame | Settings page vs its Figma frame: button text "Save" vs "Save changes", heading 24 px vs 20 px |
| UI review | Broken links and images, clipped or overlapping text, pages wider than a phone, typos, placeholder text, misleading labels | Panel > Review, app map problems | Live (found the open-count bug on its own) | "Lorem ipsum" left in the billing page's FAQ, caught without a criterion asking |
| Localization review | Untranslated text, mixed languages, wrong formats and currencies for the place | Panel > Review | Live (flagged the English-only app from Germany) | The German run finds "Upgrade now" untranslated next to German text |
| AI feature checks | Tests a chat assistant with planned conversations (personas, languages, prompt injection) against rules; never sends a message without a button that states the count; per-run and daily caps | Panel > AI checks, settings AI checks | Live (KAN-8: 2 rules broke) | The help assistant leaks its internal note when asked and answers Spanish in English. Today: KAN-8 |
| Failure analysis | Per failure: an event timeline from real events, the root cause marked, category (app bug, API error, test issue, environment, intended change, flaky), code cut from the PR's diff, suggested fix | Panel > Analysis, PR comment, bugs, MCP | Live (pinned `src/App.jsx:57` on KAN-2) | "Likely cause: `title.includes(term)` compares as typed. Suggested fix: compare lower-case" |
| Seen before | Same failure in the last 180 days, and the PR that fixed it last time with its files | Panel > Analysis, Rovo | Live (KAN-2: 8 earlier times) | "This failed the same way in March; PR #212 fixed it by changing `search.ts`" |
| Standing checks | Console errors and failed requests on every run; a passing check can be kept for the project | Panel, criterion menu | Deployed | "No console errors on any page" kept as a standing check |

## 6. Results in Jira

| Feature | What it does | Where | Status | How to show it |
|---|---|---|---|---|
| Results panel | Summary sentence, criteria rows, recording, evidence, approval controls; collapsed when there is no run | Work item | Live | The opening shot of every results scene |
| Lozenge on every work item | "Passed 4/4", "1 failed", "Approved", "Changes requested" without opening anything | Work item details column | Live (polish round) | Scrolling the sprint's work items, each shows its status at a glance |
| Activity tab | The work item's testing history by commit: runs, approvals with reasons, notes, bugs filed and fixed, share links and views, PRs | Work item > Activity > TestNinja | Live (KAN-2) | Next to Comments and History: "Approved by Riley for commit a1b2c3" |
| Results comment | Agent-started runs post a results comment mentioning who asked | Work item comments | Live | After a status-change run, the comment lists 4 of 5 passed with the recording link |
| Per-criterion actions | Create a bug (steps, screenshot, similar open bugs shown first; comments when a re-test passes), comment, "this result is wrong", accept as known issue, keep as standing check, copy a fix prompt, post on the PR for `@claude` / `@copilot` / `@codex`, copy link to this moment | Panel criterion menu | Bug creation live (KAN-7); the rest deployed | "Create bug" on a failure fills steps and the screenshot; "Ask Copilot on the PR" hands the fix to the coding agent |
| Fields and JQL | Read-only fields (status, failed, approval) for filters and board cards; JQL `testninjaStatus`, `testninjaApproval`, `testninjaFailed`, `testninjaGate`, `testninjaLastRun`, `testninjaRuns`, `testninjaApprovedBy` | Search, boards, filters | First four live; last three deployed | `sprint in openSprints() AND testninjaFailed > 0` lists what still fails this sprint |
| Development panel | Each run shows as a build with passed, failed and skipped counts | Work item > Development | Live | The Development panel shows "1 build failing" next to the PR |
| Workflow rules | "Approved before Done" and "Tested and approved" validators with TestNinja's reason as the message | Jira workflow | Deployed | Dragging an unapproved story to Done: "Pull request #4 is not approved yet" |
| Dashboard gadgets | Waiting for review, failing this sprint, pass rate by sprint, merged without approval, quality report | Jira dashboards | Quality gadget live; other four deployed | An engineering manager's dashboard on a Monday |
| TestNinja page | For you, Overview, Report, App map, Test suites, Approvals; command palette `t n`; also a tab in every project | Jira apps menu, project sidebar | Live | Opens on "For you": two reviews waiting, one question for you |
| For you | Questions asked of you, checks to do by hand, PRs to review, your work items' latest results, customers waiting | TestNinja page | Live | The reviewer starts the day here |
| Quality report | Pass rate, new failures, flaky checks, failure causes by day, devices, accessibility, visual changes, slow pages, against the period before | TestNinja page > Report, gadget, Confluence | Live | Sprint retro: pass rate up, "search" is the check that fails most |
| Approvals log | Approvals, approvals with problems and reasons, change requests, known issues, checks by hand, merges without approval; CSV with names and evidence | TestNinja page > Approvals | Live | An auditor asks for every change released in Q4 without a passing run (SOC 2 / ISO 27001 change evidence) |
| Share links and exports | Read-only links with expiry, view counts and revoke; PDF and CSV; Copy as Markdown | Run menu | Deployed | Send a client the results of the release-candidate run as a 7-day link |
| Chat notifications | Slack, Microsoft Teams, Google Chat: one message per change of state | Settings > Notifications | Deployed | "#web-team: KAN-3 failed 1 of 3 checks" with the link |
| Welcome screen | Until the first run: connect Bitbucket, connect GitHub, or try the sample project | TestNinja page | Seen only in the local dev server | First open on a judge's site |
| Load sample project | Creates the sample work items, links the hosted sample repos and test account | Settings > Sample | Live | Setup notes for judges, not a video scene |

## 7. Bitbucket and GitHub

| Feature | What it does | Where | Status | How to show it |
|---|---|---|---|---|
| Merge check | Passes only when the PR's current commit is approved in TestNinja; plain reasons ("Waiting for preview", "Awaiting approval", "Approved for commit a1b2c3") | Bitbucket merge checks | Live | Merge button blocked with "TestNinja approval: 1 criterion failed" |
| Bitbucket PR card | Why the merge is blocked, the work item and its Confluence pages, each criterion and the recording, Approve / Request changes / Test again | Bitbucket PR sidebar | Live (viewing); Approve from the card deployed | The reviewer approves from the PR page without opening Jira |
| GitHub check run | The same status as a check; GitHub's Re-run button re-tests; previous commit's check closed as outdated; required check enforced even for admins | GitHub PR checks | Live (PR #1 merged after approval) | "TestNinja: Awaiting approval" as a required check |
| One PR comment, edited in place | Status, work item, results, failed-step clips, likely cause, blast radius picture, coverage, design, platforms, places, AI checks lines; earlier rounds collapsed | Bitbucket, GitHub | Live (main lines); clips only on private repos by default | The single comment updates as the fix lands |
| Approvals bound to a commit | Approve or request changes per commit; no self-approval by default; reason needed to approve with failures; number of approvers and an approver group; GitHub sign-in to compare authors | Jira panel, PR card | Live; stale-approval notice deployed | A new push: "Earlier approval no longer counts" |
| Forks | PRs from forks are tested without signing in to a test account | Backend | Deployed | Write-up line only |
| CI step | Bitbucket Pipe, GitHub Action or curl reports the preview address and app builds; never fails the team's build | CI | Live (Pipe image, mobile Action) | Two lines added to `bitbucket-pipelines.yml` |

## 8. Confluence

| Feature | What it does | Where | Status | How to show it |
|---|---|---|---|---|
| Test report pages, read back | One page per epic (per project without an epic, optionally per release); TestNinja rewrites Summary, Results, Failures, Sign-off; people own Testing notes and Known issues, which the next run reads | Confluence space | Live ("Test report: First (KAN)…") | The team adds "Search ignores archived tasks" to Known issues; the next run reports it as known, not failed |
| Testing guide | A page the agent reads before every run: accounts by role, key flows, what to avoid | Confluence | Live | "Never press 'Delete workspace'" in the guide; the explorer respects it |
| Byline | "4 of 6 passed" under the title of pages that mention work items | Confluence page header | Live | The PRD shows "3 of 4 passed" under its title |
| Results macro and pasted links | Live results of work items, an epic, a release or JQL; pasting a share or recording link turns into live results | Any page | Macro deployed; pasting deployed | The release checklist page shows the release's live results table |
| Quality report page | "Publish to Confluence" writes the charts macro plus real tables | Confluence | Live | Monthly quality page for leadership |
| Check a sentence on the app | Select a sentence in a spec, "Check on the app with TestNinja": tested on staging with a screenshot, no work item needed | Confluence selection menu | Live (KAN-3 report page) | A PM selects "Free plan allows 3 projects" in the PRD and checks it on staging |
| Spec drift comments | When a tested PR merges, sentences in linked spec pages that the app now contradicts get an inline comment with the PR and recording | Confluence inline comments | Live ("Search tasks: product spec") | "This no longer matches the app. Now: search ignores capitals, changed by KAN-3 (PR #12). Update this line?" |
| Create a test suite from a page | A spec page becomes a proposed suite after exploring the app | Confluence page actions | Deployed | "Create a test suite with TestNinja" on the Billing PRD |
| Suite, app map and coverage pages | Pages TestNinja keeps for each suite and each app (screens with pictures, open problems, gaps) | Confluence | Live (Test suite: Task list; App map: ninja-tasks) | The App map page with a picture of every screen |
| Add to a Confluence page | Appends a results snapshot (criteria table, failure screenshots, recording link) to any page, the work item's own pages first | Run menu | Deployed | Add the release candidate's results to the release checklist |

## 9. Jira Service Management: customer reports

| Feature | What it does | Where | Status | How to show it |
|---|---|---|---|---|
| Reproduce a customer report | Turns the customer's words into steps and checks, reproduces on the live address, adds an internal note with the recording | JSM request panel | Live on one-atlas (CLSD-10) | "Search doesn't find my task 'Q4 Budget' when I type 'budget'": reproduced, recording attached |
| File the bug | Files it in the software project with steps, screenshot and the checks as acceptance criteria | Jira | Live (MOBL-58) | The bug lands in the dev team's backlog, ready to test |
| Close the loop | When the bug's PR merges after a passing run: internal note (PR, "3 of 3 passed", recording, approver) and a drafted reply the agent edits and sends | JSM | Live (reply sent from the panel) | Support sends "Fixed in today's release" with confidence |
| Not reproduced | Drafts a reply asking for detail | JSM | Live (CLSD-9) | Short beat only |

## 10. Rovo and MCP

| Feature | What it does | Where | Status | How to show it |
|---|---|---|---|---|
| Rovo agent | `rovo:agentConnector` (A2A): assignable, mentionable, in Rovo chat | Jira, Rovo | Live on one-atlas; not on opensoftware (Rovo not rolled out there) | Film on one-atlas |
| Rovo chat answers | 14 tools: what failed this sprint, waiting for approval, a work item's results, test a work item, create, run and read suites, coverage gaps, app problems, explore the app, quality chart, approvals log, seen before, my reviews | Rovo chat | Live (chart and follow-ups on one-atlas) | "Show our pass rate as a chart" returns a chart and three follow-up questions |
| Rovo actions and skill | Three actions (create a suite, run it, get results) plus run/result actions, and a `test-suites` skill, so any Rovo agent can use TestNinja | Rovo | Deployed; `app.rovo` metadata needs a newer Forge CLI before 5 Jan 2027 | Atlassian's own agent asked to "test the billing flow on staging" calls TestNinja |
| MCP server | 10 tools: list_criteria, run_tests, get_results, get_failures, list_suites, run_suite, get_suite_results, get_coverage, explore_app, get_app_problems; per-site keys | Any MCP client | run_tests and get_failures live; the rest deployed | Claude Code in a terminal fixing its own PR from TestNinja's failure report |

## 11. Test suites, the app map, coverage and explorers

| Feature | What it does | Where | Status | How to show it |
|---|---|---|---|---|
| Suites from product docs | Give Confluence pages, work items, files or links plus an address; the agent reads, explores, and proposes tests grouped by flow for review | TestNinja page > Test suites, Rovo, MCP | Live (suite "Task list", 13 tests) | From the Billing PRD, TestNinja proposes 9 tests for upgrade, downgrade and invoices |
| Suite runs | Any target, on any browser and phone; on PRs their changes reach; with a Confluence page per suite | Test suites view | Live (21 of 21 on Chrome, Edge, Safari) | Nightly regression on staging across three browsers |
| App map | Every screen with its latest picture, the moves between screens, coverage, problems, design and platform comparisons; Flow and Areas layouts | TestNinja page > App map | Live (6 screens of ninja-tasks) | The whole app laid out like a sitemap, built by the agents themselves |
| Explorer agents | 1 to 5 explorers with strategies (balanced, wide, deep, unpredictable), focus areas, things never to touch, a test account each, a place; they share the work | App map > Explore | Live (2 explorers); Unpredictable deployed (its one run hit an OpenRouter error) | Five explorers spread across a new release in 10 minutes |
| Problems found | Crashes, page errors, failed requests, broken links, accessibility, slowness, broken looks, wrong behaviour; file as a Jira bug with the picture, copy a fix prompt, or dismiss | App map > Problems | Live (found "Add task ignores empty title", "Show archived does nothing") | Explorers find a dead "Show archived" switch nobody wrote a ticket for |
| Coverage map | What tests did with each control (clicked, filled, sent empty, toggled both ways), screens no test opened, gaps ranked | App map, run card, PR comment | Live | "Settings: 2 of 5 controls tested; the Language picker never changed, the Notifications switch never turned off" |
| Cover with TestNinja | Picked gaps become instructions for an explorer that proposes tests into a suite; or list gaps in a Jira work item | App map > Gaps | Suite path live; work item deployed | Select three gaps, get three new tests |
| Explore around each PR | Optional: one explorer looks around each PR's changes after its run | Settings > Agent | Deployed | Write-up line |

## 12. Settings and administration

| Tab | What's there | Status |
|---|---|---|
| Test accounts | Accounts per role, Test my login | Live |
| Code hosts | Bitbucket, GitHub, Vercel, self-approval switch, PR media (clips on private repos only by default) | Live |
| Previews | Team's own addresses, address rules, access per address, Check my setup, CI step keys and snippets | Live |
| Mobile | Platforms, build wait time | Live |
| Places | Countries, the team's own proxies | Live (built-in); proxies deployed |
| Page checks | Visual changes, accessibility level, comparison address, merge rules, UI review, localization | Live |
| AI checks | Per-run and daily message caps, PR runs on or off | Live |
| Design | Figma token | Blocked (no token yet) |
| Rules | Approvals per commit, approver group, reason to approve with failures | Live |
| Presets | Dark mode, language, role, screens, instructions | Deployed |
| Agent | Statuses that start runs, default screens and places, explore around PRs | Live |
| Confluence | Space, report pages per epic or release, testing guide | Live |
| Notifications | Slack, Teams, Google Chat webhooks | Deployed |
| Sample | Load sample project | Live |

---

## Not working or not confirmed today

- **Design against Figma**: waiting for the user's Figma token and a frame. Not checked against real Figma.
- **Rovo on opensoftware**: Rovo isn't rolled out there; every Rovo scene must be filmed on one-atlas-zfhl.
- **Rovo actions and skill**: deployed, never called from a Rovo agent. `app.rovo` metadata becomes required on 5 Jan 2027 and needs a newer Forge CLI (and Node 24.22.1+).
- **Seen in local dev only**: the welcome screen.
- **Deployed, never seen live** (check before filming if used): workflow rules, Automation actions, bulk runs, suite schedules, four of the five gadgets, presets, share links and PDF/CSV, chat notifications, three newer JQL fields, stale-approval notice, Approve from the Bitbucket card, results macro and pasted links, "Add to a Confluence page", "Create a test suite" from a Confluence page, chained suite tests, a team's own proxy, AI checks on PRs, Unpredictable explorers, most MCP tools beyond run_tests and get_failures, logs as a separate check.
- **Known limits**: phones and Safari always run from the US; agent-browser can't grant geolocation; phones run at pixel ratio 1 without touch emulation (clicks are lost while recording at higher ratios); Loom links are only recognised, not read.
- **Sample-app state**: KAN-3's case bug is fixed on ninja-tasks `main`, so a "fails, then fixed" scene needs a branch that still has the bug (the KAN-3 helper branch, GitHub PR #2, is open). The live Neon database also holds about 615 fake sites and 715 runs written by backend tests; they don't show on opensoftware, but the Report view's site totals should be checked before filming.
