# TestNinja — product spec

Draft 1 · 15 Dec 2026 · for Codegeist 2026 (Apps for Software Teams, Best Agents bonus)

## In one sentence

TestNinja tests every pull request on the running app, checks the ticket's acceptance criteria one by one, and puts the results and a recording on the Jira ticket, so anyone on the team can review and approve before it merges.

## Why it is worth building

- **The use case is proven.** More than a dozen funded companies sell pull request testing in a real browser (Canary, Simulithic, Composal, Momentic, QA Wolf, QA.tech, Greptile, Ranger).
- **The Jira side is open.** Those tools post results on the pull request for developers. None of the ones reviewed puts a result per acceptance criterion on the existing Jira ticket for a reviewer who doesn't read code.
- **Bitbucket is poorly served.** Almost all of them are GitHub-only. The best Bitbucket support found has no automatic run, cannot find the preview, and cannot block a merge.
- **It complements Atlassian's own feature.** Atlassian's code reviewer compares the code with the acceptance criteria. TestNinja checks the running app.

## The core flow

1. **A pull request opens or updates** on GitHub or Bitbucket.
2. **TestNinja finds the ticket** from the issue key in the branch name, pull request title or commits, and reads its acceptance criteria.
3. **It finds the running preview** of the change (Vercel, Netlify, Render and similar), or the app build for mobile.
4. **It shows a short test plan**: the criteria it will check, the standing checks it adds, and anything it will skip and why.
5. **It tests in a real browser** using a saved test account, working through every criterion even if an earlier one fails.
6. **Results appear on the Jira ticket**: a one-line summary, a result per criterion, a recording with a chapter per criterion, screenshots, and any errors the app raised during the run.
7. **Anyone with permission approves or requests changes** on the ticket. The approval applies to that exact commit.
8. **The pull request shows one comment, updated in place, and a merge check** that passes only when the current commit is approved.

## Results a reviewer can trust

Every criterion gets exactly one of these results:

| Result | Meaning |
|---|---|
| Passed | The agent saw the expected behaviour |
| Failed | The agent saw different behaviour; expected and actual are stated |
| Could not verify | Something blocked the check; the blocker and how to fix it are named (login failed, feature flag off, page not found) |
| Not tested | Skipped on purpose, with the reason |
| Overridden | A reviewer accepted it manually and gave a reason |

Rules that keep the summary honest:

- "Could not verify" is never counted as a pass.
- A run that tested nothing is reported as "nothing tested", not as a pass.
- Only failures caused by this pull request block the merge. Problems that also exist on the main branch are listed separately.
- A new commit marks earlier results "Outdated" and clears the approval.
- Results are locked once approved.

## Where TestNinja appears

### On the Jira ticket

- **Collapsed by default.** One status line, for example "5 of 6 passed · awaiting approval". Nothing takes space on tickets that have no run.
- **Full results view** when opened: summary line, criteria rows, recording, errors, "not tested" list, approval controls.
- **Run history** in the ticket's activity tab, grouped by commit.
- **Actions menu:** Run, Re-run, Re-run failed only, Re-run with a preset.
- **Development panel:** each run shows as a build with passed, failed and skipped counts.

### Across Jira

- **Searchable fields** such as TestNinja status, number of failed criteria, and approved or not. Example search: tickets in the current sprint with a failed criterion.
- **Dashboard widgets:** awaiting approval, failed criteria this sprint, pass rate by sprint, tickets merged without a run.
- **Bulk actions** on a sprint, backlog or search result: re-run TestNinja for these tickets.
- **Automation actions:** "Run TestNinja" and "Get TestNinja result", with values other rules can use.
- **Workflow rule:** a ticket cannot move to Done unless the current commit is approved, with a clear message saying why.
- **Board cards:** a short text status that admins can add to the card layout.
- **Command palette:** re-run and open results.

### In Confluence

- **Testing guide page per space.** A normal page the agent reads before every run: how to log in, which test accounts exist, areas to avoid, known issues. Anyone can edit it. Credentials are never stored on the page.
- **Results block.** Drop it into any page to show live results for a ticket, an epic, a release or a search filter. It exports as a real table to PDF and Word.
- **Release test report.** One page per release, created and kept up to date automatically, with results and recordings.
- **Sign-off page.** Who approved which commit and when, exportable to PDF.
- **Requirements pages.** A small "Tested 12 of 14" indicator on pages whose linked tickets have results, in spaces that opt in.
- **"Add to page"** from a ticket inserts the results table, key screenshots and the recording link.

### On the pull request

- **One comment, edited in place,** with earlier rounds collapsed at the bottom. It leads with the status, the work item and its Confluence pages, and one callout with the result and the next step. Each failed criterion gets what was expected, what the tester saw, and a short cropped clip of that step that opens the recording there. Clips and the recording link appear on private repositories by default; a setting allows them everywhere or nowhere, since anyone who can read a public pull request can open them.
- **A merge check with plain status text:** "Waiting for preview", "Pull request is a draft", "Queued", "Awaiting approval", "Approved for commit a1b2c3".
- **Comment commands** to re-run or to steer ("test this as an admin user").
- **The same behaviour on GitHub and Bitbucket.**

### In chat

- **Slack or Teams message** with the summary line and buttons: Open in Jira, Approve, Re-run.
- **Off by default.** When on, it notifies on a change of state, not on every run.

## The agent

TestNinja is an assignable agent in Jira.

- **Assign the ticket to it,** or put it on a "Ready for testing" step in the workflow.
- **Mention it in a comment** to steer: "re-test criterion 3 on a phone-sized screen".
- **Ask it in Rovo chat:** "what failed in sprint 42?", "which tickets are waiting for approval?"
- **Other agents can call it.** A coding agent can ask TestNinja to test its change and get the failures back, then fix and ask again.

## Small features, by stage

### Setup

- Three-step setup that ends with a sample run, so the first screen is never empty.
- Saved test accounts per user role, with a "Test my login" button and the time of the last successful login.
- Log in once in a real browser and reuse the session, for apps where scripted login is awkward.
- Preview access settings for protected previews.
- Connection health page showing the real error when a run cannot start.
- Global defaults with per-project overrides.
- Published outbound addresses for teams that restrict access to their previews.

### Deciding what to test

- Accepts criteria as bullets, numbered lists, checkboxes or Given/When/Then, from the description, a custom field or a checklist. Shows the parsed list for confirmation the first time.
- Reads "What to test" and "Out of scope" sections in the pull request description.
- Standing checks on every run: no new errors in the browser console, no failed requests.
- Criteria templates per ticket type. For bugs: "the reported problem no longer occurs".
- For bug fixes: reproduces the problem on the main branch first, then confirms it is gone on the pull request.
- Scales how much it tests to the size and risk of the change, and says so in one line.
- Skips changes with nothing visible (documentation only) with a stated reason and no cost.
- A Loom link on the ticket is read as extra instructions.

### Running

- Starts on its own when the preview is ready; also by button, status change, assignment, comment or automation.
- Re-run, re-run failed only, cancel.
- Desktop and phone-sized screens in the same run; presets for dark mode and language.
- Retries before reporting a failure, and shows how many attempts were made.
- Live progress: criteria update on the ticket as the run proceeds.
- Time and spending limits, with one clear notice when reached.

### Reading results

- One-sentence summary: "4 of 6 criteria passed, 1 failed, 1 could not be verified (feature flag off)."
- Recording opens at the first failure; next and previous keys move between criteria.
- Recording is trimmed of idle time, captioned per step, with click highlights, speed control, and typed secrets masked.
- A link to the exact moment for each criterion, shareable.
- Before and after view against the main branch.
- Browser errors and failed requests explained in plain language; large logs are linked, not pasted.
- Every result carries its context automatically: page address, browser, screen size, commit, test account used.
- A "not tested" list naming what the agent did not exercise.
- History per criterion: "failed in 2 of the last 5 runs".

### Acting on results

- Approve or request changes. Rules: number of approvers required, no approval by the pull request's author, restrict to a group.
- "Approve anyway" requires a written reason, which is kept in the history.
- Comment on a single criterion.
- Create a bug from a failed criterion, prefilled with steps, expected and actual behaviour, environment and the recording link; warns if a similar bug exists; comments on the bug when a re-test passes.
- Copy a fix prompt, or hand the failure to a coding agent.
- "This result is wrong" on any criterion, feeding a quality report.
- Accept a known issue with a note, so it stops blocking.
- Save a passing check as a standing check for future pull requests.
- Read-only share link with an expiry date and a view log, for people without a Jira seat.
- Export results as PDF or CSV.

### Reporting and administration

- Sprint and release summaries.
- Usage and cost per project.
- History of approvals and overrides.
- Retention period for recordings, stated plainly, with where they are stored.
- Permissions for who can approve, who can start runs, and who can manage test accounts.
- Clean uninstall with a full export; TestNinja adds no ticket types and writes only to its own fields.

## Loom

Loom has no public API and cannot be extended by a Forge app. One route exists through Atlassian's MCP server, which the TestNinja backend can call with a key from the customer's admin.

1. **Loom as instructions.** A Loom link on the ticket, including output from Loom's "Record for Agent", is read as extra test instructions or as a description of the bug.
2. **Publish to Loom, optional.** Each recording can be uploaded to the team's Loom with a comment at each criterion's timestamp, so it plays natively in Confluence.
3. **Narration, optional.** A spoken summary added to the recording so Loom can generate chapters and a summary. Without speech, Loom's AI produces nothing.

TestNinja keeps its own copy of every recording regardless. No Marketplace app found uses Loom for testing.

## Code hosts

| | GitHub | Bitbucket |
|---|---|---|
| Result on the pull request | The TestNinja check run; a branch rule that requires it blocks the merge | Merge check (blocking needs the Premium plan) |
| Finding the preview | The TestNinja step, deployment records, build statuses and check runs, address rules, then comments | The TestNinja step, build statuses, Vercel, address rules, then comments |
| Connecting to Jira | Jira admin clicks Connect GitHub, installs the GitHub app and signs in with GitHub; only an installation they can manage is linked | Jira admin installs TestNinja, workspace admin installs the Bitbucket app |
| The author may not approve | Approvers sign in with GitHub once, so TestNinja can match them to the pull request's author | Bitbucket and Jira share Atlassian accounts |
| Pull requests from forks | Tested without signing in to a test account | The same |

The same backend design extends to GitLab and Azure DevOps later.

## Mobile

In build order:

1. **Phone and tablet sized web views** in the existing browser run.
2. **Android apps on cloud emulators.**
3. **iOS apps on cloud simulators,** with the same test shown side by side on both platforms.
4. **Real devices** if customers ask.

Getting the app build for each pull request is the hard part. TestNinja picks it up automatically from GitHub build output or Expo's build service where it can; otherwise the team adds one upload step to its pipeline, which is how the existing mobile testing products work. On Bitbucket the upload step is always needed.

Emulators cannot cover fingerprint or face login, or real push notifications. Limrun can feed the camera from a video and serve in-app purchases from a local StoreKit configuration on iOS; TestNinja does not use either yet.

How it works (built 16 Dec 2026): a run's screens can include `android` and `ios` next to the web screens. Each phone gets a Limrun device with the build installed; an agent drives it with agent-device (taps, typing, swipes, long presses, pinches, drags, system alerts), records it, and reports a result per criterion per phone. The panel shows the phones side by side, a grid of each criterion on each device, the builds tested, and app crashes from the app's logs. Pull requests wait for their head commit's build when the repository sends builds.

## What TestNinja will not do

- Write or maintain a test suite for the team.
- Review code.
- Replace test management tools.
- Show promotions, tips or panels nobody asked for.
- Charge per Jira user when only a few people review.
- Require a second login or a separate paid seat to view results.

## Risks and open questions

- **Several installs.** One Forge app covers Jira and Confluence; Bitbucket needs a second Forge app; GitHub needs a GitHub app. A hosted backend connects them.
- **Hosted backend.** The browser, the AI model and the recordings run outside Atlassian, so TestNinja cannot carry the "Runs on Atlassian" badge.
- **Login reliability.** This is the most common blocker reported for every tool in this space.
- **Assignable agent module is new.** Its release status is unlabelled and results must be written back to the ticket by the backend.
- **Marketplace listing.** An app spanning Jira and Confluence must be a paid listing.
- **Loom upload limits are undocumented,** and inline playback in a Jira comment posted by an app is unconfirmed.
- **Mobile device provider.** Limrun, a young company; checked on 16 Dec 2026 on its free trial. Google's Developer Device Platform is the fallback for Android.
- **Cost per run.** Estimated at $0.30–$0.70 for web and about $1 for mobile; both are estimates, not measurements.
- **Codegeist rules.** The official rules page could not be read by our tools; deadline and prize details come from secondary sources.

## Where the ideas come from

| Idea | Proven by |
|---|---|
| Honest "could not verify" result | QA.tech, Greptile, Ranger, Momentic |
| One updating comment on the pull request | QA.tech, Chromatic, Currents, Meticulous |
| Chaptered, trimmed recording | Greptile, Devin, Warp |
| Per-step rows with evidence and "create bug" | Xray |
| Pass or fail visible from the ticket | Zephyr (its most-upvoted praise) |
| Searchable progress fields | Checklists for Jira, Smart Checklists |
| Approval rules and history | Group Sign-Off, Approval Path |
| PDF export of results | Better PDF Exporter, Xporter |
| Share link without a Jira seat | External Share for Jira |
| Saved presets | Deep Clone |
| Copy fix prompt | Playwright, Momentic, Meticulous, Greptile, Currents |
| Save a passing check for future runs | QA.tech, Ranger |
| One upload step for mobile builds | Autosana, Maestro, QA Wolf |
