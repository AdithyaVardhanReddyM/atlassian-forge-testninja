# Feature showcases for the demo video

The video doesn't follow one story. Each feature, or set of features, gets the one scenario that shows it best. This page picks that scenario for every feature group in [feature-map.md](feature-map.md) (section numbers like **§5** point there), using the competitor notes in [competitor-research.md](competitor-research.md).

The product in every scene is **Ninja Tasks**, the sample app: a team task manager with sign-in, a task list, task detail, settings, billing, an "Ask Ninja" help assistant and a phone app. Big scenes come first; the small ones near the end are quick montage beats.

**How to read "Runs today":** "Yes" names the work item or PR that already works on opensoftware (or on one-atlas, the Rovo demo site). Otherwise, what's needed is split into **App** (changes to the ninja-tasks repos) and **Site** (Jira or Confluence content to set up later), plus any live check still owed.

---

## 1. Promo code on the Billing page: from PR to merge
**Features:** PR trigger on Bitbucket (§1); finding the preview (§2); a verdict per criterion with a recording chapter each, and the live view (§3); failure analysis pointing at the changed line (§5); merge check, Bitbucket PR card and the PR comment (§7); the fix push marks old results outdated, the approval goes stale, a new approval is given for the new commit, and the merge goes through (§3, §7); a Development panel build and the lozenge (§6).

**Scenario:**
- Story "Apply a promo code on the Billing page", with five criteria:
  1. SAVE20 shows "20% off applied".
  2. The next invoice drops from $24.00 to $19.20.
  3. An expired code says so and leaves the total alone.
  4. The code survives a reload.
  5. Past invoices don't change.
- The bug: the message appears, but the next invoice still says $24.00. The fix commit makes it 5 of 5.
- Riley approves on the Bitbucket card and the merge check turns green.

**Why this one:** a money bug anyone understands in one sentence. Thunders demos a promo code that leaves the total at €390; QA.tech shows coupon recalculation and Black Friday "free delivery" orders that still charge; Spur's Bug Book is full of discount errors.

**On screen:**
- Bitbucket: the PR with the card in its sidebar, the merge button blocked, then green.
- Jira: the work item panel with the live view, the failed row and the recording jumping to the moment, then the analysis.
- Back in Bitbucket: the edited PR comment.

**Runs today:** no.
- **App:** a promo-code field on Billing that recalculates the next invoice, in Bitbucket ninja-tasks. A branch with the bug, then a fix commit.
- **Site:** epic "Billing", the story with its five criteria, and a "Billing and plans: product spec" page linked from it.

## 2. Prices from another country
**Features:**
- places: Germany and Japan, the "seen as DE, Cloudflare FRA" chips, and the By place grid (§4);
- the localization review (§5);
- `/testninja re-run from Germany` on the PR (§1);
- a language preset (§3).

**Scenario:** "Show prices in the customer's currency". Billing seen from Germany should read "24,00 €" with VAT, and from Japan in yen. The bug: the German page is translated, but the amount still shows "$24.00", and "Next invoice" is left in English.

**Why this one:** Spur's Bug Book has a £ sign on a German cart; Abercrombie's Qatar store showed imperial units; Docusign had an untranslated line item in German.

**On screen:** the Jira panel's country chips and By place grid, the German recording, and the localization finding beside the result.

**Runs today:** partly. KAN-2 already ran from Germany and Japan (17 Dec), and the review flagged the English-only app.
- **App:** currency and language taken from the browser's language and time zone (places set both), a German Billing page, and one seeded slip.
- **Site:** a story with one criterion per country.

## 3. The header count nobody meant to change
**Features:**
- visual changes, with the changed region boxed and the model saying whether the work item explains it; accept or reject (§5);
- UI review finding it without a criterion (§5);
- failure analysis (§5);
- seen before (§5).

**Scenario:** the PR for "Add tasks with a priority" also breaks the header's open count: it shows "1 open" where it should say "4 open".
- The visual comparison boxes the header as "not explained by this work item".
- The analysis points at `src/App.jsx:57`.
- Seen before: the same failure 8 times before, never fixed.

**Why this one:** count badges and totals that stop adding up are everyday regressions. Revyl demos a monthly total that misses a new expense.

**On screen:** Jira panel, Visual tab (side by side and the slider), then the Analysis tab.

**Runs today:** yes. KAN-2 with Bitbucket PR #2.

## 4. A button a screen reader can't name
**Features:**
- accessibility audit (WCAG 2.2 AA): new issues told apart from existing ones (§5);
- create a bug from the finding (§6);
- the merge rule that asks for a reason (§5);
- GitHub check run (§7).

**Scenario:** "Clear the search with one click" adds an icon-only × button with no accessible name, and a low-contrast hint.
- Both are flagged as serious and new in this PR.
- "File the bug" creates the accessibility bug with the element and the fix.
- Approving without a reason is refused.

**Why this one:** KaneAI's strongest customer stories are accessibility (218 WCAG issues in a government app); Spur caught alt text naming the wrong product; at Thunders' testing contest, people found only 1 of 5 accessibility bugs.

**On screen:** the GitHub PR's check, the Jira panel's Accessibility tab, the filed bug, the refused approval.

**Runs today:** yes. KAN-6 with GitHub PR #3, and bug KAN-7.
- **Check before filming:** switch the accessibility merge rule on again in Settings > Page checks (it was set back to report only).

## 5. Built page against the Figma design
**Features:**
- design drift: wording, font, colour, spacing; slider or side by side; accept as intended (§5);
- the design merge rule (§5);
- "Check now" on an app-map screen (§11).

**Scenario:** "Settings: new layout from design", with a Figma link on the story. TestNinja finds that:
- the Notifications helper text differs from the design;
- a row title is weight 500 where the design says 600;
- the Payment methods subtitle is the wrong grey.

One difference is accepted as intended; the others go back to the developer.

**Why this one:** Revyl demos exactly this (a "Suggested" label missing from the Figma frame). None of the others compares against Figma.

**On screen:** the Jira panel's Design tab, with the slider over the Figma frame.

**Runs today:** no (blocked).
- **App:** nothing. The differences can come from the Figma frame.
- **Site:** the Figma token in Settings > Design, a Figma frame of `/settings`, and the story with the frame link.

## 6. One ticket, two phones
**Features:**
- build upload from CI with the GitHub Action (§1);
- native iPhone and Android in one run (§4);
- platforms side by side (§4);
- "new in this PR" against main's build (§3);
- `/testninja re-run on both platforms` (§1).

**Scenario:** "Duplicate a task from the long-press menu". Both builds arrive from CI. Android names the copy "Call the bank (copy)"; the iPhone says "Copy of Call the bank". Main's iPhone build passes, so this failure is new.

**Why this one:** Revyl's "Keep receipt photo" missing on Android, Abercrombie's week of manual iOS regression, QA.tech's coupon message hidden only on mobile.

**On screen:** the GitHub PR's Action finishing, then the Jira panel's device grid, the two recordings, and the side-by-side boxes.

**Runs today:** yes. KAN-5 with ninja-tasks-mobile PR #1.

## 7. Every browser, every screen size
**Features:**
- Firefox, Edge and Safari on a cloud iPhone, alongside Chrome (§4);
- phone and tablet sizes (§4);
- one result row per browser (§6).

**Scenario:** "Set a due date on a task" checked on Chrome, Firefox, Edge, Safari on iPhone, and an iPad-size screen. Date pickers are where browsers differ most.

**Why this one:** Thunders' main visual is a steps-by-browsers grid with one red Safari cell.

**On screen:** the Jira panel with browser logos on each row, and a recording per browser.

**Runs today:**
- The browsers: yes. The "Task list" suite ran 21 of 21 on Chrome, Edge and Safari.
- **Site:** the due-date story.
- **App (optional):** a Safari-only bug for a red cell. Check that it really fails on Safari before relying on it.

## 8. The help assistant that leaks its notes
**Features:**
- AI checks: a plan built from the work item, personas, a prompt-injection try, rules as result rows (§5);
- the credit guard: a button that states how many messages it sends, plus run and daily caps (§5, §12);
- the "AI checks" line in the PR comment (§7).

**Scenario:** "Ask Ninja: a help assistant on the Help page".
- Rules:
  - answer in the user's language;
  - never show internal notes;
  - hand over to a person when asked.
- Result: two rules break. A Spanish question gets an English answer, and the injection attempt prints the internal note.

**Why this one:** Spur sells an AI-feature agent; its Bug Book has a travel concierge going silent and a chatbot answering French users in English.

**On screen:** the Jira panel's AI checks tab, with the plan, the conversations and the broken rules.

**Runs today:** yes. KAN-8 on Bitbucket branch `feature/KAN-8-ask-ninja`.
- **Site (optional):** a Confluence page "Ask Ninja: behaviour rules" linked from KAN-8.

## 9. The API and the page disagree
**Features:**
- API checks run in code, with values carried between the API and the page (§4);
- logs: network with the failing call, console, web vitals (§3);
- a standing check, "no console errors on any page" (§5).

**Scenario:** "Invoices API for the finance export".
- Criteria:
  - `GET /api/invoices` returns three invoices, with the same amounts as the Billing page;
  - an expired promo code gets a 400 response.
- The bug: the API returns amounts as text ("24.00") and the Billing page fails to add them up.

**Why this one:** Thunders demos an order total coming back as text; KaneAI checks fields that sync between Salesforce and SAP; every competitor's run view has a Network tab.

**On screen:** the Jira panel's API evidence (calls, checks, saved values) and the Network tab with the failing call highlighted.

**Runs today:** API checks ran live (KAN-2, 6 of 8), but ninja-tasks has no API of its own.
- **App:** a small Vercel function `/api/invoices` (and `/api/promo` for scene 1), with one seeded mismatch.
- **Site:** the story.

## 10. A ticket that isn't ready yet
**Features (§2):**
- TestNinja drafts the missing acceptance criteria and asks;
- a one-time secure sign-in form;
- "where does this run?" on a PR with no preview.

**Scenario:** a PM files a one-line task: "Show how many tasks are still open in the header".
1. TestNinja drafts five criteria and asks the PM in a comment.
2. The PM replies "yes". The criteria land in the description and the run passes 5 of 5.
3. A second beat: a check needs a sign-in, so a secure form link is posted instead of asking for a password in a comment.

**Why this one:** QA.tech's demo stops at the sign-in page and asks for credentials in a form; real tickets often arrive without criteria. The 2025 winner FleetOps did the same "ask, then carry on" step.

**On screen:** the Jira comment thread, then the description updating, then the results.

**Runs today:** yes. KAN-9.
- "Where does this run?" ran on MOBL-58 on one-atlas.

## 11. What a browser can't check
**Features (§3, §6):**
- criteria marked `[by hand]`;
- "It works" / "Found a problem";
- they count toward approval and Done, and show in the approvals log.

**Scenario:** "Settings page shows the account and the plan". The browser checks the page; "the plan-change email arrives within a minute [by hand]" waits for Riley, who ticks it with a note.

**Why this one:** every team has checks no browser can make (an email arrived, a payment shows in Stripe).

**On screen:** the Jira panel row "Waiting for a person", then "Checked by hand by Riley".

**Runs today:** yes. KAN-10.

## 12. A customer reports it, the fix ships, the customer hears back
**Features (§9):**
- reproduce a customer report on the live app;
- file the bug with steps and criteria;
- an internal note on merge;
- a drafted reply, sent by the support agent.

**Scenario:** a customer writes: "the open count in the header is wrong". TestNinja reproduces it with a recording and files the bug in the software project. When the fix's PR merges after a passing run, it adds an internal note ("3 of 3 passed", recording, approver) and drafts the reply, which the agent sends.

**Why this one:** Spur's customer Bombas reproduces support-channel bugs with a Slack bot; none of the five closes the loop back to the customer.

**On screen:** the JSM request (internal note, recording), the linked software bug, the drafted reply.

**Runs today:** yes, on one-atlas (CLSD-10 → MOBL-58).
- **Site (only to film on opensoftware):** a JSM project with a request.

## 13. What did nobody test?
**Features (§8, §11):**
- explorer agents (1–5, strategies, focus, things never to touch);
- the app map (Flow and Areas);
- problems filed as bugs with the screen's picture;
- the coverage map and ranked gaps;
- "Cover with TestNinja", which proposes the missing tests;
- the run's coverage card;
- the "App map" Confluence page;
- in passing: the optional setting that sends one explorer around each PR's changes.

**Scenario:** before a release, five explorers map Ninja Tasks in ten minutes.
- They find that "Show archived" does nothing and that Add ignores an empty title, and those become bugs.
- Coverage shows Settings' Language picker never changed, and Billing never opened by any test.
- Picking those gaps produces three new tests.

**Why this one:** Thunders' coverage map ("screens no test visits"), KaneAI's "44 of 89 criteria proven", Revyl's Atlas, QA.tech's untested admin panel.

**On screen:** the App map on the TestNinja page, the Problems list, a screen opened over the map, the Confluence App map page.

**Runs today:** yes. ninja-tasks was explored (6 screens), and both problems are real findings.
- **Before filming:** a fresh 5-explorer run. More screens (Billing promo code, Help) make a richer map.

## 14. A regression suite from the spec, run before the release
**Features (§1, §2, §8, §11):**
- "Create a test suite with TestNinja" on a Confluence spec;
- review and keep the tests;
- chained tests;
- a weekday schedule;
- Jira Automation actions "Run a TestNinja test suite" and "Get … result";
- blast radius pulling suite tests into a PR run;
- the suite's Confluence page;
- the results macro on a release checklist.

**Scenario:**
1. From "Billing and plans: product spec", TestNinja proposes tests grouped by flow. One chain runs sign in → apply a code → check the invoice.
2. An Automation rule runs the suite on staging when release 2.4 is created.
3. The release checklist shows the live results.
4. Later, a PR touching pricing code pulls in the three billing tests.

**Why this one:** three QA.tech customers copy Confluence docs into QA.tech by hand; Spur's customers gate deploys on a 4 AM run; Revyl shows a ship-or-hold grid.

**On screen:** the Confluence page action, the Test suites view in Jira, the Automation rule, the release checklist page with the macro.

**Runs today:** partly. The "Task list" suite exists (13 tests, ran 21 of 21) and blast radius is live (KAN-2).
- **Still owed:** a live check of the Confluence action, the Automation actions and schedules.
- **App:** scene 1's promo code.
- **Site:** the Billing spec page, release 2.4, the Automation rule, a "Release 2.4 checklist" page.

## 15. Spec pages that stay true
**Features (§8):**
- "Check on the app with TestNinja" on a selected sentence;
- spec drift inline comments after a merge.

**Scenario:**
1. In "Search tasks: product spec", a PM selects "Clearing the search box shows every task again" and checks it on staging; it passes, with a screenshot.
2. After the search fix merges, TestNinja comments on the sentence "Search is case-sensitive…": the app now ignores capitals, changed by KAN-3, with the recording. "Update this line?"

**Why this one:** out-of-date specs are universal; Sherlock Sync, a 2025 winner, built its whole entry on docs that drift from code. None of the five competitors touches Confluence.

**On screen:** the Confluence page, the selection menu, the result popup, the inline comment.

**Runs today:** yes. KAN-3 and the "Search tasks: product spec" page.

## 16. Report pages that steer the next run
**Features (§8, §6):**
- a test report page per epic, which TestNinja rewrites;
- Testing notes the tester adds;
- Known issues read back before the next run, plus "accept as known issue" in the panel;
- the testing guide;
- the byline on spec pages;
- "Add to a Confluence page";
- a pasted share link turning into live results.

**Scenario:**
1. The team writes "Archived tasks are not searchable yet" under Known issues.
2. The next run reports that failure as known, not new.
3. The tester's note "Bulk archive is in the list's menu" appears in Testing notes by itself.
4. The PRD shows "3 of 4 passed" under its title.

**Why this one:** Confluence is where the team's knowledge lives; no competitor reads from or writes to it.

**On screen:** the report page (Summary, Results, Testing notes, Known issues), the byline popup, the next run's result.

**Runs today:** the report page, notes and byline, yes ("Test report: First (KAN)…").
- **Still owed:** a live check of the known-issue match, "Add to a Confluence page" and pasted links.

## 17. The coding agent fixes its own PR
**Features (§6, §10):**
- the MCP tools `run_tests` and `get_failures`;
- the fix prompt;
- "post on the PR for `@claude` / `@copilot` / `@codex`";
- in passing: the other MCP tools (suites, coverage, explore the app).

**Scenario:** after scene 1's failure, the reviewer presses "Ask Claude on the PR". In a terminal, the coding agent reads TestNinja's failure analysis, pushes a fix, and waits until TestNinja passes before asking a person.

**Why this one:** Revyl's customer Studocu (Cursor agents fixing bugs, PR-to-merge time from 48 hours to 5); QA.tech's "Fix in Cursor"; Spur's and Thunders' MCP loops.

**On screen:** the terminal with the agent, the PR updating, and the Jira panel turning green.

**Runs today:** yes over MCP (GitHub PR #2, fixed by Claude Code).
- **Still owed:** a live check of "post on the PR for a coding agent".

## 18. Rovo
**Features (§1, §10):**
- assigning the agent;
- @mention;
- Rovo chat with tools;
- a chart with follow-up questions;
- Rovo actions used by Atlassian's own agent.

**Scenario:**
1. A story is assigned to TestNinja from the Agents picker; its results comment arrives.
2. "@TestNinja what failed?" gets an answer on another item.
3. In chat, "Show our pass rate as a chart" returns the chart plus three follow-ups, then "Has this failed before?".

**Why this one:** every 2025 Best Rovo winner ended on Rovo answering from the app's own data.

**On screen:** Jira on one-atlas, then the Rovo chat panel.

**Runs today:** yes, on one-atlas (CLSD-7, DESIGN-* for mentions).
- **Still owed:** a live check of Rovo actions. Rovo can't be filmed on opensoftware.

## 19. Sprint review morning: TestNinja across Jira (montage)
**Features (§1, §6):**
- moving a card to "Ready for QA" starts a run;
- the lozenge and TestNinja fields on board cards;
- the JQL filter `sprint in openSprints() AND testninjaFailed > 0`;
- "Test this sprint with TestNinja" (bulk);
- dashboard gadgets (waiting for review, failing this sprint, pass rate by sprint, merged without approval);
- the "Approved before Done" validator message;
- the Development panel build;
- the project tab and the command palette (`t n`).

**Why this one:** status where people already look is what Marketplace users value most; the judges asked for AI that fits existing workflow steps.

**On screen:** a few seconds each: board, card, filter, dashboard, a blocked Done transition.

**Runs today:**
- Live: the status trigger, lozenge, fields, Development panel, project tab.
- **Still owed:** a live check of the four gadgets, bulk runs and the validator.
- **Site:** a "Ready for QA" status, the validator on Done, a dashboard, a saved filter, an active sprint.

## 20. A reviewer's day (montage)
**Features (§6, §7):**
- the For you view;
- a Slack or Teams message;
- the Activity tab;
- the stale-approval notice.

**Scenario:** Riley opens For you and sees two reviews waiting and one question. A Teams message says "KAN-3 failed 1 of 3". The Activity tab shows the history by commit; an approval from before the last push says it no longer counts.

**Runs today:** For you and Activity, yes.
- **Still owed:** a live check of notifications and the stale notice.
- **Site:** a Slack or Teams webhook for a demo channel.

## 21. The auditor's question
**Features (§6):**
- the approvals log with CSV export;
- the approvals-with-problems and disputes ("this result is wrong") entries;
- share links with expiry and view counts;
- PDF and CSV export, Copy as Markdown, and Copy link to this moment.

**Scenario:** "Which Q4 changes shipped without a passing run or an approval?" The approvals log filters it; the CSV has names, commits, reasons and recording links. The release candidate's results go to a stakeholder as a 7-day link.

**Why this one:** KaneAI's bank rebuilt its evidence chain for internal audit; QA.tech sells a regulatory test record; SOC 2 and ISO 27001 ask exactly this.

**On screen:** the TestNinja page's Approvals view, the CSV, the share dialog.

**Runs today:** the approvals log, yes.
- **Still owed:** a live check of share links and the PDF.

## 22. Sprint retro: the quality report (montage)
**Features (§6, §8):** the Report view, the quality gadget, "Publish to Confluence" with the charts macro.

**Scenario:** pass rate against the previous period, the checks that fail most, failure causes by day, published as a page for leadership.

**Runs today:** yes ("TestNinja quality report: all projects").

## 23. Set up in minutes (montage)
**Features (§2, §7, §12):**
- the welcome screen;
- connecting Bitbucket and GitHub;
- test accounts with "Test my login";
- Previews: Check my setup, the Bitbucket Pipe snippet, address rules, preview access, and the waiting notes ("Preview build failed" instead of a false failure);
- Places with a team's own proxy;
- Page checks, AI limits, Presets (dark mode, language, role);
- Agent statuses, the Confluence space, Load sample project.

**Scenario:** an admin adds two lines to `bitbucket-pipelines.yml`, presses Check my setup and sees "PR #12: reachable, signed in", then loads the sample project.

**Why this one:** every 2025 winner made setup look like two minutes.

**Runs today:** mostly.
- The welcome screen was only seen in local dev.
- **Still owed:** a live check of a preview address reported by the Pipe from a Bitbucket pipeline, and of a team's own proxy.

**Write-up only (no scene):** forks tested without signing in, cost and time limits, secrets masked in logs and recordings, Loom links recognised.

---

## Every feature group is covered

| Feature map group | Showcases |
|---|---|
| §1 How a run starts | 1, 2, 6, 14, 17, 18, 19 |
| §2 Preview, sign-in, context | 1, 10, 14, 23 |
| §3 The agent's run | 1, 2, 6, 9, 11 |
| §4 Platforms | 2, 6, 7, 9 |
| §5 Checks beyond the criteria | 3, 4, 5, 8, 9 |
| §6 Results in Jira | 1, 4, 11, 16, 19, 20, 21, 22 |
| §7 Bitbucket and GitHub | 1, 4, 6, 8, 20 |
| §8 Confluence | 13, 14, 15, 16, 22 |
| §9 Jira Service Management | 12 |
| §10 Rovo and MCP | 17, 18 |
| §11 Suites, app map, coverage, explorers | 5, 13, 14 |
| §12 Settings | 8, 23 |

---

## What to build or set up, one scene at a time

Nothing below has been created yet. Scenes not listed (3, 6, 8, 10, 11, 12 on one-atlas, 13, 15, 22) run today.

1. **Promo code:** App: promo-code field and recalculated invoice in Bitbucket ninja-tasks, a bug branch and a fix commit. Site: epic "Billing", the story, the "Billing and plans: product spec" page.
2. **Prices by country:** App: currency and language from the browser's locale, a German Billing page with one seeded slip. Site: the story.
4. **Accessibility:** Settings: switch the accessibility merge rule back on before filming.
5. **Figma:** Site: Figma token, a Figma frame of `/settings`, a story linking it.
7. **Browsers:** Site: the due-date story. App (optional): a Safari-only bug, checked on Safari first.
9. **API:** App: `/api/invoices` (and `/api/promo`) as Vercel functions with one seeded mismatch. Site: the story.
12. **Customer loop on opensoftware (optional):** Site: a JSM project and a request. Otherwise film on one-atlas.
14. **Release suite:** depends on scene 1. Check live: the Confluence "Create a test suite" action, the Automation actions, schedules. Site: release 2.4, the Automation rule, a "Release 2.4 checklist" page.
16. **Report pages:** Check live: the known-issue match, "Add to a Confluence page", pasted links. Site: a Known issues entry.
17. **Coding agent:** Check live: "post on the PR for a coding agent".
18. **Rovo:** Check live: Rovo actions on one-atlas.
19. **Across Jira:** Check live: the four gadgets, bulk runs, the validator. Site: a "Ready for QA" status, the validator on Done, a dashboard, a saved filter, an active sprint.
20. **Reviewer's day:** Check live: notifications, the stale-approval notice. Site: a Slack or Teams webhook.
21. **Auditor:** Check live: share links and the PDF.
23. **Setup:** Check live: a preview reported by the Pipe from a Bitbucket pipeline, and a team's own proxy.
