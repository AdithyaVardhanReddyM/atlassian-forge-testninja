![TestNinja: every pull request, tested like a real user](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/banner.jpg)

## Inspiration

Picture a normal Thursday. A coding agent opens a pull request for promo codes. The AI review finds nothing, the unit tests pass, a teammate says "looks good to me". It merges. On Friday the sale starts, and every customer who types the code still pays full price.

Nothing in that pull request was wrong *to read*. The bug only showed up when someone used the page. Code review reads code. Unit tests check functions. Nobody opened the app.

![Every check passes, and the customer still pays full price](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/g1-every-check-passes.gif)

This is getting worse, not better. Coding agents now write a big share of pull requests (more than 40% start as an agent's first draft, says GitHub's Octoverse 2026), and teams merge more of them than ever. Writing code got fast. Checking that the app still works did not. That job falls to a reviewer who has twenty pull requests waiting and no time to run each branch by hand.

There are good AI QA startups (QA.tech, Spur, QA Wolf, Revyl), but they live in their own dashboards, mostly speak GitHub, and none of them finds previews on Bitbucket. Software teams on Atlassian already keep the *definition of done* in Jira (the acceptance criteria) and the *why* in Confluence (the spec). So we asked a simple question:

**What if every pull request was tested against its Jira ticket, on the running app, by an agent that lives where the team already works?**

That is TestNinja.

## What it does

TestNinja is an AI QA agent inside **Jira, Confluence, Bitbucket, GitHub and Rovo**. When a pull request opens, it reads the work item's acceptance criteria, finds the preview deployed for that commit, and tests it the way a real user would: in real browsers and on real phones, signed in with a test account. Then it puts the results where people already look: on the pull request, on the Jira work item and in Confluence. No test scripts. Nobody presses Run.

![How one pull request flows through TestNinja](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/diagrams/d1-pull-request-flow.png)

### One pull request, from ticket to merge

Our demo team **Stayloft** (a holiday rental site, code on Bitbucket) has a ticket: *BOOK-142, flexible cancellation at checkout*. Seven acceptance criteria say what done means: two options at checkout, the price box, a readable deadline, the guest's language and currency, and a quote API that must agree with the page.

A developer opens the pull request. Within a minute TestNinja comments "Testing", with a link to **watch it live**. It works in its own cloud browser, signed in as a test guest, step by step:

![TestNinja testing the checkout live in a cloud browser](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/g2-live-run.gif)

It picks Flexible and the total goes up by $45. It switches back to Standard. The $45 line disappears, but **the total stays at $1,290**. That is a real bug, and no reviewer reading the diff would have seen it.

When the run ends, **one comment on the pull request** fills in: every criterion with Passed, Failed or Could not verify, what the change touches (blast radius), coverage, visual changes, accessibility, and each failure with its screenshot. TestNinja also runs the same checks on `main`, so it can say *these 2 failures are new in this pull request*. Only new failures block.

![The TestNinja comment on the Bitbucket pull request](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/s01-pr-comment.jpg)

The **merge check** stays red until someone approves the tested commit, so Bitbucket warns anyone who tries to merge. On GitHub, TestNinja is a required check run.

![Bitbucket merge check: TestNinja approval not passed](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/s02-merge-check.jpg)

### The report lands on the Jira ticket

The full report lives in a panel on the work item: expected versus what actually happened for each criterion, and a recording with a chapter per criterion that **jumps straight to the moment it broke**.

![The TestNinja panel on the Jira work item](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/s03-jira-panel.jpg)

Then TestNinja does the first hour of debugging:

- **Failure analysis** rebuilds a timeline from the run's own events (clicks, network calls, console) and marks the root cause.
- **API checks** call the quote API from the sandbox. The API says $1,245. Checkout charges $1,290.
- **It names the line.** `pricing.js`, line 24: the total leaves out the cancellation fee. The code comes from the pull request's own diff.
- **Seen before.** If the same failure happened in the last 180 days, it shows the pull request that fixed it last time.

![Failure analysis: the root cause from the run's own events](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/s04a-failure-analysis.jpg)

![TestNinja names the likely line in pricing.js](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/s04c-likely-line.jpg)

Every run keeps its evidence: the recording, screenshots, console messages, every network request with timings and bodies, and page speed, with secrets masked.

It also checks things nobody wrote a criterion for. **Visual changes**: every visited page is compared with `main`, and an AI look says whether the work item explains the change. **Accessibility**: a WCAG 2.2 AA audit on both sides, so only issues this change brings in count. **UI and language review**: broken links, clipped text, leftover placeholder text, and words left untranslated for the visitor's country. **Spec drift**: when the app no longer matches a sentence in the Confluence spec, TestNinja flags it.

### Every browser, every phone, every country

One comment on the pull request, `/testninja re-run on every browser`, re-tests on Chrome, Firefox, Edge, Safari on an iPhone, a tablet and a phone. Here, **only Safari breaks**: the cancellation deadline reads "Invalid Date".

![Re-run on every browser: Chrome, Firefox, Edge and Safari side by side](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/g3-every-browser.gif)

`/testninja re-run from Germany and Japan` runs real browsers through exit machines in Frankfurt and Tokyo (27 countries are available), in the local language, currency and time zone. The listing shows euros and yen, but checkout still charges dollars.

![The same checkout from Germany and Japan](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/s06-countries.jpg)

The developer pushes a fix. TestNinja re-tests the new commit on its own, the old approval is cleared, every check passes, a reviewer approves the tested commit in Jira, and the merge check turns green.

### Mobile apps on real cloud phones

**Brindlepay** is a money app for iPhone and Android, with its code on GitHub. Its GitHub Action builds both apps and hands them to TestNinja. TestNinja installs each build on a cloud iPhone and a cloud Android phone and taps through the same test on both, like a customer would.

![iPhone and Android side by side: the split adds up on iPhone but not on Android](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/g4-two-phones.gif)

Split $43.00 three ways. The iPhone gets $14.34 + $14.33 + $14.33 = $43.00. Android gives everyone $14.33, so it only adds up to **$42.99**. And on Android the keyboard hides the Request button. TestNinja tested `main`'s builds too, so it knows this pull request caused both.

### Testing AI features

Brindlepay also has an AI support assistant. AI features need a different kind of test, so TestNinja's **AI checks** chat with the assistant as different customers: in other languages, with typos, off topic, even trying to jailbreak it. Every reply is checked against the assistant's rules. Here, a Spanish question got an English answer, and a simple trick prompt made it print its instructions and an internal note about refunds. Every message costs credits, so TestNinja never sends one without a button that states the count, with per-run and daily caps.

![AI checks: a trick prompt leaks an internal note](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/s08b-ai-leak.jpg)

### Before the pull request

Most tickets do not have good criteria. When **Tillvane** (invoicing software) opens a pull request for a one-line ticket, TestNinja reads the work item and the Confluence spec linked to it, **drafts the acceptance criteria**, and mentions the product manager. They reply "Yes, test these." TestNinja writes them into the description and starts testing.

![TestNinja drafts six criteria from the Confluence spec and asks the PM](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/s11-criteria-drafted.jpg)

Before every run it reads the team's **testing guide** in Confluence: which workspace to use, good test data, and what never to touch. When a check hits a sign-in and there is no saved account, it never asks for a password in a comment. It posts a **one-time secure link**; the account is stored encrypted and TestNinja re-tests right away.

### An agent on your board

TestNinja is a Rovo agent. You can assign it a work item, @mention it in a comment ("why did PAY-88 fail?"), or chat with it. You can also add it to a **board column** like *Ready for QA*, the same way you would add a coding agent. Every card dragged into that column gets tested.

![Adding TestNinja to the Ready for QA column, then dragging a card in](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/g5-board-agent.gif)

### Coding agents fix their own pull requests

TestNinja is also an **MCP server**, so any coding agent (Claude Code, Cursor, Copilot) can read what failed, fix it and re-test before a person even looks. Here a coding agent asks TestNinja for the failures, reuses the guard that fixed the same bug last time, pushes, and asks TestNinja to test the new commit until the check passes.

![A coding agent reads failures over MCP, fixes, pushes and re-tests](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/g6-mcp-agent.gif)

Some checks only a person can do, like whether the invoice email really arrives. Mark a criterion `[by hand]` and it waits on the product manager's **For you** page; "It works" counts toward approval like any other check. A Jira **workflow rule** refuses Done until the tested commit is approved, and every work item gets a **TestNinja tab in Activity** with its whole testing history by commit.

### Confluence specs that check themselves

A product manager can select any sentence in a spec, such as "The Free plan allows 3 clients", and pick **Check on the app with TestNinja**. No ticket needed. Here it failed: TestNinja could add a fourth client. The spec's **byline** shows how the work it mentions is doing.

![Check a spec sentence on the app from Confluence's selection menu](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/s13a-check-on-app.jpg)

### Beyond the pull request

AI writes code faster than anyone can test it, so testing each pull request is not enough. TestNinja also tests the whole app, and what real customers report.

![Test suites, explorer agents, customer reports and releases](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/diagrams/d3-beyond-the-pr.png)

- **Test suites from specs.** One action on a Confluence page creates a suite. TestNinja reads the spec, uses the app like a tester, and proposes tests grouped by flow. You keep the ones you want, and the suite runs every day on Chrome, Firefox and Edge.
- **Explorer agents.** Launch up to five explorers. Each takes its own part of the app, with a list of things never to touch (payments, messages to real people). They build an **app map** of every screen and find problems nobody ticketed: buttons a screen reader cannot name, a "pause membership" that answers 500. One click files a Jira bug with the evidence.
- **Gaps.** The map knows which controls no test ever touched. Pick them, and TestNinja writes the tests.

![Explorer agent finds a failing pause button live](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/g7-explorer.gif)

- **Customer reports.** On **Movelark** (fitness class booking), a member writes to the Jira Service Management desk: she cancelled two days ahead and her credit never came back. TestNinja turns her words into steps and checks, reproduces it on the live site with a recording, and files the bug with **her checks as the acceptance criteria**. When the fix merges after a passing run, it drafts the reply for the support agent to edit and send.

![TestNinja reproduces the customer's report on the live site](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/s16a-reproduced.jpg)

- **Releases.** A Jira Automation rule runs a smoke suite on staging when a release is created and posts the result to the release. Ask Rovo "is the Winter release ready?" and it answers from the test results. Status also shows on the board, in JQL, on dashboard gadgets, and live in a Confluence checklist through the TestNinja macro. A **quality report** (pass rate, new failures, flaky checks, failure causes) publishes to Confluence in one click, and an **approvals log** shows who approved which commit, and why.

![A Rovo agent runs TestNinja's suite and reads back every test](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/media/s19-rovo-tester.jpg)

### Also built in

- **More ways to start a run:** move a card into a chosen status, run it from the work item with a chosen address, screens and browsers, test **a whole sprint** from its menu before sprint review, or schedule a suite daily or hourly.
- **Presets:** re-run the same checks in dark mode, in another language, or as a signed-out viewer.
- **Per-failure actions:** create a Jira bug with the steps and screenshot (similar open bugs shown first), accept it as a known issue with its ticket and a reason, copy a fix prompt, or hand it to `@claude`, `@copilot` or `@codex` on the pull request.
- **Approval rules:** approvals belong to a commit, no self-approval by default, a reason is required to approve with failures, and you can require more than one approver or an approver group.
- **Jira everywhere:** a status lozenge on every work item, JQL fields such as `testninjaFailed > 0`, board and filter columns, dashboard gadgets, and each run as a build in the development panel.
- **Sharing:** read-only share links with expiry, PDF and CSV exports, and one message per change of state in Slack, Microsoft Teams or Google Chat.
- **Customer reports it cannot reproduce** get a drafted reply asking for the missing details.
- **Your own AI model:** a site admin can switch from TestNinja's model to OpenAI, Anthropic, Gemini, OpenRouter or any OpenAI-compatible endpoint (Azure OpenAI, a company AI gateway) with their own key, stored encrypted. Every model call follows the setting, with no silent fallback.

### Setup in a minute

Add a test account. Press **Check my setup** to see how each open pull request will be reached. Add one step to your pipeline (a Bitbucket Pipe, a GitHub Action or a `curl`) that tells TestNinja where each preview is. Vercel previews are found on their own, and previews behind Vercel protection, basic auth or Cloudflare Access still work. A TestNinja problem never fails the team's build.

## How we built it

![TestNinja architecture](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/diagrams/d2-architecture.png)

**Forge, all the way in.** TestNinja is two Forge apps: one for Jira, Confluence and Rovo, and one for Bitbucket. The UI is Custom UI in React plus UI Kit, styled to feel native to Jira. Every Forge module calls our backend through **Forge Remote**, which checks the signed invocation token against Atlassian's keys. Here is every place it shows up:

![Every Forge module TestNinja uses](https://raw.githubusercontent.com/AdithyaVardhanReddyM/atlassian-forge-testninja/submission-story/docs/submission/story/diagrams/d4-forge-modules.png)

- **Jira:** issue panel, issue context (the status lozenge), issue activity tab, global and project pages, workflow validators, custom fields with JQL aliases, dashboard gadgets, Automation actions, bulk and sprint actions, and builds in the development panel.
- **Confluence:** a macro, a content byline, a selection menu action, a page action, and the report pages TestNinja writes and then *reads back* (people own the Testing notes and Known issues sections; the next run follows them).
- **Rovo:** `rovo:agentConnector` (an external A2A agent: assignable, mentionable, on board columns, in chat), actions, and a `test-suites` skill that any Rovo agent can use.
- **Bitbucket:** a merge check and a pull request card where reviewers approve without opening Jira.

**The backend** is Python and FastAPI on Google Cloud Run, with **Neon Postgres** for runs, results and approvals, and Cloud Storage for recordings, screenshots and logs (served through short-lived signed links). It also serves the A2A endpoint, Rovo chat and the MCP server. A GitHub App, Bitbucket events and the CI step all feed one record of *which commit runs at which address*, so TestNinja works on any hosting.

**The agent** runs as one Cloud Run job per test run. It is built with **Google ADK** on TestNinja's own vision model, with spending limits per run, or on the team's own provider if they choose. A three-criterion web run costs about three cents. Browsers run in **Daytona** sandboxes, driven by Vercel's `agent-browser`: Chrome, Firefox and Edge, with a visible cursor in the recording, a live stream for the "watch it live" view, and network and console logs. Phones are a real iOS simulator and Android emulator on **Limrun**, driven by Callstack's `agent-device` with the pull request's own builds installed. Tests from other countries go through exit machines that also set the language, currency and time zone.

**The demo is real.** We built four sample apps with real repositories, previews and Jira projects (Stayloft on Bitbucket, Brindlepay on GitHub with iOS and Android builds, Tillvane on GitHub, Movelark on Bitbucket with a service desk). Every result in the videos and screenshots came from an actual TestNinja run on them. The whole thing was built in eight days.

## Challenges we ran into

- **Recording broke clicking.** While `agent-browser` records, clicks are silently lost at any pixel ratio above 1: the click lands, nothing happens. Our first phone runs "failed" to sign in. Phone and tablet sizes now run at ratio 1 with the device's user agent.
- **The model clicked before it typed.** ADK runs parallel tool calls at the same time, so "fill the form, then click Save" sometimes clicked first. Browser actions now go through a lock, in the order the model asked for them. The password tool holds the browser for the whole sign-in, and the password never reaches the model or a log.
- **"Passes on main" can lie.** If a pull request adds a feature, `main` does not have it, so its check fails there too, which would excuse the failure. We record "not on this branch" separately, so only the *same wrong behaviour* on `main` excuses a failure.
- **Finding the app to test.** Vercel marks a pull request's own deployment "inactive" when another branch deploys, and new Vercel projects stopped creating GitHub deployment records at all. We ended up with one record per commit fed by many sources (CI step, deployments, host APIs, address rules with a version check) and a "Preview build failed" state instead of false test failures.
- **Phones are hard to see.** Android Chrome exposes no page content to automation, and one iOS menu was hidden from the accessibility tree. We added two vision tools: look at the screen, and tap what you see. With a smaller model that can see the screen, that phone check took 15 model calls and $0.03, against 43 calls and $0.57 before.
- **Database locks that leaked.** Neon's pooled connection is PgBouncer in transaction mode, so a session-level lock taken on one server session could be "released" on another. Two runs on one pull request deadlocked. The fix was a transaction-level lock on its own connection.
- **Rovo was not on our dev site.** Rovo rolls out per organisation, and a trial did not bring it forward. We built and tested every agent feature on a Forge demo site instead.
- **Small Forge surprises.** An endpoint key longer than 23 characters left a panel on Jira's loading skeleton forever with no error. Jira has no "status changed" event, so we read it from the `updated` event's changelog. A branch called `dependabot/npm/vite-6.1` looked like work item VITE-6, so keys now count only when their project exists.

## Accomplishments that we're proud of

- **It works end to end, for real.** Real pull requests on Bitbucket and GitHub, real previews, real phones, real merges blocked and then allowed. A coding agent fixed its own pull request over MCP with nobody touching the code.
- **It fits how teams already work.** Nothing new to open. Results live on the ticket, the pull request, the board, the spec and the release. TestNinja is a merge check, a workflow rule, a board column agent and an Automation action.
- **It catches the bugs that actually ship.** A total that ignores a fee, a split that loses a cent on Android, a date that only Safari breaks, prices in the wrong currency, an AI assistant that leaks internal notes. All found without one test script.
- **Only new failures block.** Comparing with `main`, known issues from Confluence and "seen before" history keep it from crying wolf, which is what makes people trust a merge check.
- **Bitbucket is first class**, with its own merge check and pull request card, which the QA tools we looked at do not offer.

## What we learned

- **The acceptance criteria are the test plan.** Teams already write them. Testing *against the ticket* means no scripts to maintain, and a missing criterion becomes a question to the PM instead of a guess.
- **Evidence beats a verdict.** "Failed" alone gets ignored. A recording that jumps to the failure, the network call that answered 500 and the likely line get a bug fixed in minutes.
- **Confluence is a two-way street.** Pages TestNinja writes, people edit, and the next run reads (testing notes, known issues) turned Confluence from a place for reports into a way to steer the agent.
- **A cheaper model with better tools wins.** Giving the agent good tools (computed styles, a browser lock, vision taps) mattered more than a bigger model, and cut one phone check from $0.57 to $0.03.
- **Trust is the product.** Approvals bound to a commit, no self-approval by default, a reason to approve with failures, and a full log turned TestNinja from a bot that comments into a gate a team will actually rely on.

## What's next for TestNinja

- **Design checks against Figma.** Built: compare each built page with its Figma frame (text, fonts, colours, spacing). It needs a Figma token to switch on.
- **Private staging.** Fixed outgoing addresses and an SSH tunnel, so TestNinja can test apps that are not on the public internet.
- **Forge LLMs.** Add Atlassian's own models as one more choice in the AI model setting, next to the team's own provider.
- **More of Rovo.** Let any Rovo agent plan and run a test suite on its own, and answer release-readiness questions across projects.
- **The Atlassian Marketplace.** Package the setup we used on four very different teams into a two-minute install, and ship it.
