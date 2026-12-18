# TestNinja — build plan

Draft 2 · 14 Dec 2026 (stack updated) · builds what [testninja-spec.md](testninja-spec.md) describes

## How the plan is ordered

1. **Check the risky assumptions first.** A few platform behaviours decide the architecture. Each one gets a small test before anything depends on it.
2. **Build the testing loop before any code host.** The product's value is "a ticket gets trustworthy, recorded results per criterion". That loop is built and proven with a manually entered preview address, so it works before Bitbucket or GitHub is connected.
3. **Bitbucket before GitHub.** Bitbucket is where the gap is, and it runs on Forge, which the judges care about. GitHub reuses the same backend afterwards.
4. **Every phase ends in something that works end to end,** with a "done when" check that can be shown on screen.

Phases 0 to 4 together make a complete product that can be demonstrated. Everything after that adds to it. After phase 4 we stop, use it, and brainstorm the next round of features and polish.

## Architecture

```
            Jira + Confluence                Bitbucket                 GitHub
         ┌──────────────────────┐      ┌───────────────────┐   ┌──────────────────┐
         │ Forge app (Jira req.,│      │ Forge Bitbucket   │   │ GitHub App       │
         │ Confluence optional) │      │ app               │   │ (webhooks, checks│
         │ UI, fields, agent,   │      │ PR events, merge  │   │  comments)       │
         │ automation, macros   │      │ check, PR UI      │   │                  │
         └──────────┬───────────┘      └─────────┬─────────┘   └────────┬─────────┘
                    │ Forge Remote                │ Forge Remote         │ webhooks
                    └──────────────┬──────────────┴──────────────────────┘
                                   ▼
                    ┌─────────────────────────────────┐
                    │ TestNinja backend (API)          │
                    │ tenants and linking, run queue,  │
                    │ results and approvals, A2A agent │
                    │ endpoint, MCP tools, webhooks     │
                    └───────┬───────────────┬─────────┘
                            │ jobs           │ storage
                            ▼                ▼
                 ┌────────────────────┐   ┌──────────────────────┐
                 │ Runner (Cloud Run   │   │ Neon Postgres + GCS   │
                 │ Job): ADK agent on  │   │ (recordings,          │
                 │ Gemini; browser +   │   │ screenshots, logs)    │
                 │ ffmpeg in Daytona   │   └──────────────────────┘
                 └────────────────────┘
```

- **One backend serves every surface.** The Forge apps are thin: they show data, collect actions, and forward events. All logic lives in the backend, so Jira, Bitbucket and GitHub behave the same.
- **The runner is a separate container** that takes one run at a time, so a stuck browser never affects the API and runs scale independently.
- **Approvals are keyed by** host, repository, pull request and commit. The merge check and the Jira workflow rule both read the same record.

## Technology choices

| Area | Choice | Why |
|---|---|---|
| Language | Python for the backend and agent; TypeScript for the Forge apps | ADK's Python version has the A2A server and the LiteLLM connector; its TypeScript version has neither. Forge apps must be TypeScript |
| Repository | One GitHub monorepo (`AdithyaVardhanReddyM/atlassian-forge-testninja`, private until submission): uv for Python, pnpm for the Forge apps | Forge apps, backend, runner and shared code change together |
| Forge UI | Custom UI (React) for the results view and Confluence block; UI Kit for small panels and settings | The results view needs a video player and keyboard navigation; UI Kit is faster for simple screens |
| Backend | Python with FastAPI on Google Cloud Run (project `testninjs`) | Scales to zero, simple container deploys, paid from GCP credits |
| Database | Neon Postgres (project `steep-cherry-04161409`) | Runs, results, approvals and history are relational; JQL fields are synced from it; free tier, branch per pull request |
| Queue | Postgres-backed job queue (Procrastinate) to start | One less service; swap for Cloud Tasks if needed |
| Agent | Google ADK (Python) with the A2A server for `rovo:agentConnector` | The user's choice; native A2A |
| Models | DeepSeek V4.1 Flash (`deepseek/deepseek-v4.1-flash-1214`) through OpenRouter since 16 Dec 2026, with OpenRouter told to use only providers that keep no data; Gemini 4 Hydrogen is the fallback (`TESTNINJA_MODEL=google/gemini-4-hydrogen`), and the choice on Vertex AI with GCP credits | Near Gemini on agent benchmarks (AutomationBench 73.4% against 76.1%) at about a fifth of the cost; reads images for the phone agent's screenshots. One setting switches model or provider |
| Browser | Chromium in a Daytona sandbox per run, on a virtual screen; ffmpeg records the screen inside the sandbox; the agent drives it over CDP through a signed preview link | Keeps browser compute off GCP credits; the recording does not depend on the driving tool |
| Browser actions | Vercel's `agent-browser` (accessibility snapshot with element references) as the first set of tools; Stagehand later for cached, replayable actions | Small, reliable tools for the model; cheap repeat runs later |
| Runner | Cloud Run Jobs running the agent loop; the browser lives in Daytona | A stuck browser never affects the API; runs scale on their own |
| Mobile devices | Limrun (Y Combinator): cloud iOS simulators and Android emulators. The runner creates and deletes them with the Python SDK; the agent drives each one through its own MCP server | One provider for both platforms, devices ready in about a second, recording built in, 2,000 free trial minutes; Google's Developer Device Platform is the cheaper Android option later, paid from GCP credits |
| Recordings | Google Cloud Storage with short-lived signed links | Never public; retention set per customer |
| Secrets | Test account credentials encrypted with Cloud KMS, per tenant | Never stored in Forge storage, Confluence or logs |
| Sample app | Small Next.js app on Vercel, linked to both a Bitbucket and a GitHub repository | Gives real preview deployments for development, tests and the demo |

## Repository layout

```
testninja/
  apps/
    forge-atlassian/      Jira + Confluence Forge app (manifest, resolvers, Custom UI, UI Kit)
    forge-bitbucket/      Bitbucket Forge app (PR events, merge check, PR UI)
  services/
    backend/              Python: API, webhooks, queue, tenants, approvals, A2A and MCP endpoints
    runner/               Python: ADK agent, Daytona browser sessions, recording, evidence upload
  packages/
    core/                 shared types and rules: run, criterion, result statuses, summary text
    parsers/              acceptance criteria parser, issue key finder, preview finder
    atlassian-client/     Jira, Confluence and Bitbucket API helpers used by the backend
  demo/
    sample-app/           the app under test, with seeded tickets and known bugs
    fixtures/             recorded webhook payloads and ticket descriptions for tests
  docs/
```

## Data model (first version)

| Record | Key fields |
|---|---|
| Tenant | Jira site id, linked Bitbucket workspaces, linked GitHub installations, settings |
| Project settings | Jira project, repository mapping, preview rules, standing checks, approval rules, limits |
| Test account | Tenant, role name, login URL, encrypted credentials or saved browser session, last successful login |
| Run | Tenant, ticket key, host, repository, pull request, commit, preview address, trigger, state, timings, cost |
| Criterion result | Run, position, criterion text, result, expected, actual, start and end time in the recording, screenshots |
| Run evidence | Run, recording, console errors, failed requests, the "not tested" list |
| Approval | Host, repository, pull request, commit, approver, decision, reason, time |

Run states: queued, waiting for preview, running, finished, cancelled, outdated. Results per criterion use the five statuses in the spec. The summary sentence is generated in one shared function so every surface shows identical text.

## Phase 0 — Foundations and risk checks

**Accounts and environments**
- Atlassian developer site with Jira, Confluence and Rovo enabled.
- Bitbucket workspace; check which merge check behaviour is available on our plan.
- GitHub organisation for the GitHub App and the sample repository.
- Vercel project for the sample app with preview deployments on both repositories.
- Google Cloud project `testninjs` (billing linked; Vertex AI, Cloud Run, Secret Manager, Artifact Registry, Cloud Build enabled), OpenRouter key, Daytona key, Neon Postgres. Keys live in `.env` locally and in Secret Manager in production.

**Risk checks** — each is a throwaway test, written up in `docs/findings.md`:

| Check | What decides the design |
|---|---|
| Forge Remote call from the Jira app to our backend, with the signed token verified | The backbone of every surface |
| `rovo:agentConnector` installed on the dev site; assigning a ticket reaches our endpoint; it works for a user who is not an app contributor | Whether the assignable agent can be demonstrated to judges |
| Bitbucket Forge app receives pull request events; a merge check can block a merge | Bitbucket gating; what changes without the Premium plan |
| Vercel's Bitbucket integration posts a build status that carries the preview address | Automatic preview discovery on Bitbucket |
| Custom UI can play a video from a signed external link in the Jira ticket view | Whether the recording plays inline or opens in a new tab |
| Forge Realtime pushes updates into an open ticket | Live progress, or fall back to polling |
| Chromium in a Daytona sandbox, driven from Python over CDP, with ffmpeg recording the screen | Whether Daytona can host the browser and the recording |
| One ADK agent on Gemini (OpenRouter) drives that browser through a short test and judges it | Run time and cost per criterion |

**Scaffolding**
- Monorepo with lint, type checks, unit tests and CI.
- Backend deployed with a health endpoint; runner image builds and starts one Daytona browser session.
- Both Forge apps deployed to the dev environment.
- Sample app with three seeded tickets: one where the change passes, one with a visible bug, one blocked by a feature flag.

**Done when** the Jira app, installed on the dev site, shows a panel whose content comes from the backend over Forge Remote, and every risk check has a written answer.

## Phase 1 — The testing loop on a Jira ticket

No code host yet. A person pastes a preview address on the ticket and presses Run.

**Reading the ticket**
- Acceptance criteria parser: bullets, numbered lists, checkboxes and Given/When/Then, from the description or a chosen custom field.
- "Confirm criteria" view the first time a ticket is run.
- Test plan: the criteria to check, standing checks (console errors, failed requests), and what will be skipped and why.

**Running**
- Runner job: open the preview, log in with a saved test account, work through every criterion even after a failure, and judge each one with a stated expected and actual result.
- Honest results: "could not verify" with the named blocker, never counted as a pass; a run that tested nothing says so.
- Retries before a failure is reported, with the attempt count.
- Recording with a chapter per criterion; screenshots at each judgement; console errors and failed requests collected.
- Time and spending limits per run.

**Showing results in Jira**
- Collapsed status line on the ticket ("4 of 6 passed · 1 could not be verified").
- Full results view: summary sentence, criteria rows, recording that jumps to each criterion, errors, the "not tested" list.
- Live progress while the run is going.
- Run history in the activity tab.
- Actions menu: Run, Re-run, Re-run failed only, Cancel.

**Setup**
- Test accounts per role, with "Test my login" and the last successful login time.
- Saved browser session for apps where scripted login is awkward.

**Done when** the three seeded tickets each produce the expected outcome (all passed; one failed with expected and actual stated; one "could not verify: feature flag off"), with a recording that opens at the failure, and the same tickets give the same results on three consecutive runs.

## Phase 2 — Bitbucket

- Bitbucket Forge app; workspace linked to the Jira site through a pairing step started from Jira settings.
- On pull request created or updated: find the ticket key in the branch, title or commits; find the preview from build statuses, then from comments.
- Waiting states: "waiting for preview", "pull request is a draft", "queued".
- A new commit marks earlier results outdated, clears the approval and starts a new run.
- One pull request comment, edited in place, with earlier rounds collapsed.
- Approve and request changes on the Jira ticket, bound to the commit; no approval by the pull request's author; reason required to approve with failures.
- Merge check: passes only when the current commit is approved; plain status text.
- Comment commands on the pull request: re-run, and steering text passed to the agent.
- Only failures caused by this pull request block; for each failure, the same check on the main branch decides whether it already existed.

**Done when** the full demo works on Bitbucket: open a pull request with the seeded bug, the ticket shows a failed criterion and the merge is blocked; push a fix, the old results are marked outdated, the new run passes, someone approves, and the merge goes through.

## Phase 2b — Previews on any hosting

Done before phase 3, so GitHub plugs into the same design. Code: `services/backend/src/testninja_backend/previews.py`, the runner's `access.py`, `integrations/`, and the Previews section of the settings page.

- One record of which commit runs at which address (`deployments`). Every source writes to it: the TestNinja step, build statuses, Vercel, address rules, links in comments. A later report of another commit at the same address supersedes the earlier one, so a shared server is never tested as running a commit it no longer runs.
- The TestNinja step: `POST /report/deployment` with a key per Jira site (only its hash is stored). A curl snippet for Bitbucket Pipelines and any CI, a Bitbucket Pipe and a GitHub Action in `integrations/`. The step never fails the team's build unless asked to.
- The team's own addresses (`*.preview.acme.com`): links on them are trusted anywhere, they choose the preview when a commit has several (monorepos), and test passwords are typed only on them, on a trusted preview's own address and on each account's sign-in address. Patterns that would match strangers' sites (`*.vercel.app`) are refused.
- Address rules (`https://pr-{pr}.preview.acme.com`): used once the commit's builds pass; with a version page, only once it shows the commit. Waiting pull requests are checked again every five minutes.
- Preview access: Vercel protection bypass, username and password, or any header (Cloudflare Access), sent by the browser only to the addresses each is saved for.
- Waiting notes on the pull request and the Jira card: what was found on the commit and the one thing to change. "Preview build failed" when the build failed.
- The runner waits up to three minutes for a fresh preview to answer, and names a login wall (Vercel, Cloudflare Access, a password, an IP allowlist) instead of failing every criterion vaguely.
- "Check my setup" on the settings page: where the latest open pull requests would be tested, and whether the browser can get in.

Later, from the same record: testing after merge on staging, fixed outbound addresses and an SSH tunnel for private networks, and running the build in a TestNinja sandbox when a team has no preview at all.

## Phase 3 — GitHub

Code: `services/backend/src/testninja_backend/github.py`; the shared flow in `pullrequests.py` now goes through a small host object (`BitbucketHost`, `GitHubHost`).

- The TestNinja GitHub App (permissions: checks, pull requests and issues to write; statuses and deployments to read). Webhooks: pull requests, issue comments, statuses, check runs, deployment statuses.
- Connecting: Connect GitHub in TestNinja settings installs the app and has the admin sign in with GitHub. The installation is linked to the Jira site only when GitHub confirms the signed-in user can manage it, so nobody can link someone else's account.
- GitHub deployment records are the second source for `previews.discover`, after the TestNinja step: Vercel, Netlify, Render and any workflow job with an environment and a url write them. Other apps' check runs count as build statuses.
- The TestNinja check run on the head commit carries the same status text and the full comment: waiting and testing are queued or in progress, approved passes, no work item is neutral (never blocks), anything else asks for action. GitHub's own Re-run button on the check re-tests the commit. The previous commit's unfinished check is closed as outdated.
- The same single comment; commands are answered in a new comment that quotes them (GitHub has no comment threads), with a reaction on the command.
- Approving: GitHub accounts are not Atlassian accounts, so while self-approval is off, approvers sign in with GitHub once and TestNinja compares them with the pull request's author.
- Pull requests from forks (both hosts) are tested without signing in to a test account: their preview runs code from outside the team.
- Settings: a Code hosts tab with Bitbucket, GitHub, Vercel and the self-approval switch; a GitHub Actions tab for the TestNinja step.

**Done when** the Phase 2 demo passes unchanged on the GitHub copy of the sample repository (`AdithyaVardhanReddyM/ninja-tasks`, deployed by the Vercel project `ninja-tasks-gh`).

Passed on 15 Dec 2026: pull request #1 failed on the seeded bug (also on `main`, which has the same bug), the fix passed, the approval in Jira turned the required check green, and the merge went through.

## Phase 4 — The agent

Code: `jira_agent.py` (Rovo agent connector over A2A, Jira events), `chat.py` and `insights.py` (Rovo chat), `mcp_server.py` (other agents), `reports.py` (the results comment), `asks.py` (reading requests), `screens.py`; the runner's per-screen recording; the Agent tab in settings.

- **Assignable agent** in Jira through `rovo:agentConnector`, backed by the backend's A2A endpoint (A2A 1.0 JSON-RPC): assigning a ticket to TestNinja starts a run, Jira polls the task, and the results are posted as a comment on the ticket, mentioning who asked.
- **Workflow trigger:** moving a ticket into a status chosen in settings (for example "Ready for testing") starts a run (`avi:jira:updated:issue`).
- **Steering by mention:** "re-test criterion 3 on a phone-sized screen" in a comment that mentions TestNinja starts a focused run; "re-test the failed ones" and free-text instructions work too, and "what failed?" answers without testing. A `/testninja` comment on the ticket does the same without Rovo.
- **Rovo chat:** the same agent answers "what failed in this sprint?" and "which tickets are waiting for approval?" with a small ADK agent on Gemini whose tools read only what the asking person can see in Jira. It can also start a test.
- **Callable by other agents:** an MCP server at `/mcp` with `list_criteria`, `run_tests`, `get_results` (can wait) and `get_failures`, authenticated with a key per Jira site made in settings, so a coding agent can test its change, read the failures, fix and ask again.
- Phone-sized and tablet-sized screens in the same run: phones and tablets get the device's size and user agent (at pixel ratio 1 and without touch, because agent-browser's recording loses clicks otherwise; see findings); each screen is recorded on its own and joined into one recording. The panel, the agent's settings, comments and pull request commands ("on a tablet and a phone") can ask for several screens.

**Done when** a ticket assigned to TestNinja gets tested and reported without anyone pressing Run; a question in Rovo chat returns the correct list; and a coding agent connected over MCP fixes the seeded bug using TestNinja's failure report.

Passed on 16 Dec 2026, on the Forge demo site one-atlas-zfhl (the dev site's organisation has no Rovo yet): CLSD-7 picked in the work item's Agents picker was tested and the results posted as a comment; an @TestNinja mention answered; Rovo chat listed what failed and one work item's results. Over MCP, a headless Claude Code fixed the bug in ninja-tasks pull request #2 from TestNinja's failure report and waited until its commit passed.

This is the first complete product. **Stop here, use it on the sample app for a few days, and brainstorm the next round** before starting phase 5.

## Phase 5 — Jira, everywhere it helps

Built 16 Dec 2026 (backend 0.9.0). Code: `workitems.py`, `devpanel.py`, `feedback.py`, `sharing.py`, `presets.py`, `bulk.py`, `dashboards.py`, `rules.py`; Custom UI in `static/results/src/panel`, `jira/` and the Rules and Presets settings tabs.

- **One status per work item, written wherever Jira can use it** (`workitems.py`): the issue property `testninja` (searchable as `testninjaStatus`, `testninjaApproval`, `testninjaFailed`, `testninjaGate`), three read-only fields (TestNinja status, failed, approval) for filters, list views and board cards, and one build per run in the development panel with passed, failed and skipped counts.
- **Workflow rule:** two expression validators, "approved before Done" and "tested and approved", that read the property; the error message is the reason TestNinja gives ("pull request #4 is not approved yet").
- **Automation:** "Run TestNinja" (work item, optional preset, only failed, optional address) and "Get TestNinja result" (status, approval, failed, passed, total, summary, gate, run id).
- **Dashboard gadgets:** waiting for review, failing this sprint, pass rate by sprint (first run and now), merged without approval. A TestNinja page in Jira shows all four lists; the command palette opens it.
- **Bulk runs** from the issue navigator, a sprint's menu and the backlog.
- **Approval rules:** approvals needed per commit (each person once) and an optional approver group.
- **Per criterion:** comment, "this result is wrong", accept as a known issue, keep a passing check as a standing check for the project, create a bug (prefilled with the steps the tester now writes down, similar open bugs shown first, screenshot attached; TestNinja comments on the bug when a re-test passes), copy a fix prompt, or post it on the pull request for the team's coding agent (`@claude`, `@copilot`, `@codex`).
- **Sharing:** read-only share links with expiry, view counts and revoking; PDF and CSV exports.
- **Presets:** dark mode, language, role (test account), screens and instructions; "Re-run with a preset" in the panel, bulk runs and Automation.

## Phase 6 — Test suites from product docs

Built 16 Dec 2026 (backend 0.11.0) with the QA.tech round below. Code: backend `suites.py`, runner `explore.py`, Custom UI `suites/Suites.jsx` (the Test suites view of the TestNinja page) and `confluence/SuiteFromPage.jsx`. Decisions: suites live in TestNinja's database (`test_suites`, `suite_tests`); tests are plain-language steps with an expected result that the tester follows each run; exploring reads the documents first, then explores for up to 14 minutes; proposals arrive one by one and count only once someone keeps them. A suite run is an ordinary run whose criteria are the tests (`runs.suite_id`, `criterion_results.test_id`), so results, recordings, the live view and logs work unchanged. Each suite has a Confluence page TestNinja rewrites (Summary, Tests, Differences from the documents) and whose Testing notes the tester reads. Suites run on demand, daily, on weekdays or hourly (checked by the five-minute scheduled trigger), and on pull requests their changes reach (the blast radius below). Rovo: chat tools, three `action` modules and a `rovo:skill` (`skills/test-suites`); MCP: `list_suites`, `run_suite`, `get_suite_results`.

Today TestNinja tests one work item's acceptance criteria. This phase lets a team build lasting test suites from what they already have, in the way QA.tech does: give the agent the product's documents and the app, and it proposes the tests. A suite is a named collection of tests for a feature, a user flow or a bug; it can be run on any preview, build or environment, and on every pull request that touches it.

**Creating a suite**
- **Context:** product specs, user-flow descriptions, bug reports and help pages, as Confluence pages, Jira work items or epics, uploaded files and links. Loom recordings later (phase 9).
- **Target:** a site address, a particular build or preview, or a pull request's preview.
- **Sign-in:** a saved test account, or new credentials typed into TestNinja's own secure form (encrypted, used only by the browser, the same as test accounts today). Never pasted into Rovo chat, a comment or a document; when the agent needs a login, it answers with a link to that form.
- **Exploring:** the agent reads the documents, then explores the app in a real browser, signed in, to map pages and flows. It stays on the app's own addresses, does not do anything destructive (deleting, paying, sending to real people) unless the suite allows it, and has a time and spending limit.
- **Proposal:** a draft suite: tests grouped by feature or flow, each with plain steps and expected results, linked to the document section or work item it came from, and a list of what it could not reach and why. Someone reviews, edits and approves it before it counts.

**Running and keeping suites**
- Run a suite, a group or one test on any target; results, recording and evidence as for a work item today.
- On a pull request, run the suites linked to its work item or to the areas it changes, next to the acceptance criteria.
- On a schedule or after a release, on staging.
- When a test fails because the app changed on purpose rather than broke, the agent says so and proposes an updated test, which someone approves.

**Where it lives**
- A TestNinja page in Jira (project page) to browse, edit and run suites and see their history.
- Confluence: "Create a test suite from this page" on a spec page, and a block showing the suite's latest results (with phase 7).
- Rovo: ask the TestNinja agent "create a test suite for checkout from the spec page and test it on staging". `rovo:action` modules (create a suite, run tests, get results, list failures, test this work item) let any Rovo agent, Atlassian's own included, use TestNinja as a tool. This is also a second way to qualify for the Best Agents prize, and it does not need the assignable-agent feature.
- MCP: `list_suites`, `run_suite` and the existing results and failures tools, so a coding agent can run the suites its change affects.

**To discuss before building**
- Where suites are stored: TestNinja's own database (simplest, fastest to run), Jira work items (visible, but noisy), or Confluence pages (readable, but hard to run from).
- How tests are written: plain-language steps the agent follows each time, or steps recorded once and replayed (cheaper and steadier; Stagehand or agent-browser flows) with the agent stepping in only when a step breaks.
- How much exploring before proposing: documents first and a short exploration, or a full crawl.
- Cost per suite and per run, and limits per site.

**Done when** a product spec page in Confluence and the sample app's address produce a reviewed suite of tests grouped by flow; running it on a pull request's preview gives recorded results per test; a Rovo agent can create and run a suite through TestNinja's actions; and a coding agent can run it over MCP.

## The QA.tech round (16 Dec 2026)

Features the user picked from QA.tech and similar tools, fitted to Jira, Confluence and the code hosts:

- **Watch a run live** (`live.py` in runner and backend, `panel/LiveRun.jsx`): agent-browser streams the page it drives; a relay in the sandbox (`relay.js`) turns that into a view-only feed behind a signed Daytona link. The Jira panel shows the tester's steps in words beside the live screen (a page the backend serves, framed in the panel); `/live/{run}` is the full-screen page, linked from the pull request comment while the run goes, which becomes the recording with clickable steps afterwards. Phones send a screenshot every few seconds. Every run keeps its step log (`run_steps`).
- **Console, network and vitals** (`capture.py`): a HAR per browser session (Chrome, Edge) reduced in the sandbox, with timings and the bodies of API calls and failures; console messages at every level and page errors read after each criterion; web vitals per page. Secrets are masked before they leave the sandbox. The Evidence section has Console, Network (request detail on demand), Performance and Steps.
- **API testing** (`apitools.py`): `api_request` from the sandbox to the team's own addresses, with saved access headers and `{{password}}`; `check_response` evaluated in code (a criterion with a failed check cannot pass); values saved and reused between API calls and the app; the page's own requests checked too. Criterion rows show calls, checks and saved values.
- **Other browsers**: desktop Firefox and Microsoft Edge in their own sandboxes (image `testninja-browser-v2`), and Safari on a cloud iPhone through the phone runner, all at the same time as Chrome. Firefox is recorded from the stream (agent-browser records Chrome only). "On every browser" works in comments, Automation and MCP.
- **Blast radius** (`impact.py`, `panel/Impact.jsx`): before a pull request run, the changed files, the work item and the suites go to the model, which names the areas reached and picks the suite tests that check them; those tests join the run. The graph is drawn in the panel and as a picture in the pull request comment.
- **Doc-driven suites**: phase 6 above.
- **Closing the gaps (17 Dec 2026):** the browsers are offered everywhere a run's screens are chosen (MCP `screens`, Rovo chat, agent settings, presets); the phone tester has the same API tools as the browser tester; Jira Automation has "Run a TestNinja test suite" and "Get TestNinja test suite result" (`/forge/automation/suite-run`, `/forge/automation/suite-result`), so a rule can run a suite nightly or on a release and branch on its result.
- **UI pass (17 Dec 2026):** every view checked at the issue-panel width (760 px), the narrow issue sidebar (380 px), the full page and dark mode. Brand logos in their own colours (`components/brands.jsx`) only where a brand's name is a label: screen and browser pickers, screen tags, recording titles, the pull request's code host. Live view: the served screen page sits unframed in the panel's card (one border), its tabs carry the browser logos, the status line truncates beside the controls, and a run on several browsers lists each browser's criteria under its own heading with the criterion's own number (panel and full page alike).

## The KaneAI round (17 Dec 2026)

Features the user picked from TestMu's KaneAI: its root cause analysis and quality dashboard, pixel-level visual comparison, and accessibility audits, fitted to Jira, Confluence and the code hosts:

- **Visual changes** (runner `pages.py`, backend `pagechecks.py`, panel `panel/Visual.jsx`): after the criteria, each page the tester visited (per Chrome screen size, up to six) is opened again on the preview and on the address it is compared with: the pull request's target branch preview (`pullrequests.target_preview`, shared with the main-branch check), else the comparison address in settings, else the staging address. The browser's cookies and web storage are copied across so both sides show the same signed-in data; the tester signs in there when the app still asks. Full-page screenshots are compared row by row first (content that only moved is not a change), changed pixels are grouped into numbered boxes, and the model looks at both pictures once to say what each change is and whether the work item explains it. Reviewers accept a change as the new look or reject it. Shown side by side (zoomed to the changes, scrolling together) or with a slider.
- **Accessibility** (same pass, `panel/Accessibility.jsx`): agent-browser's axe-core audit of both sides against the team's level (WCAG 2.2 AA by default), so issues the change brings in are told apart from issues already on the target branch. Severity with shape and colour, WCAG criteria, elements with HTML and how to fix them, a prefilled Jira bug (labelled accessibility, linked), a fix prompt. Optional merge rule: new critical or serious issues need a reason to approve.
- **Failure analysis** (backend `analysis.py`, panel `panel/Analysis.jsx`): after each run, one model call per failed or unverified check with its expected/seen, steps, step log, console errors, failed requests and API checks in its window, the main-branch result, its earlier results and the pull request's full diff (`diff_text` on both hosts). The event timeline is built from the real events; the model only marks which one is the root cause and which are effects, and the code shown is cut from the real diff. Category (app bug, API error, test issue, environment, intended change, flaky), the key error, explanation, suggested fix, results over recent runs, "was this helpful". It goes into bugs, the fix prompt, the pull request comment ("Likely cause"), report pages and MCP `get_failures`.
- **Quality report** (backend `quality.py`, `jira/Report.jsx`, `components/charts.jsx`): the Report view on the TestNinja page, a "quality report" dashboard gadget, a Confluence macro with the same charts, and "Publish to Confluence", which writes a page with the macro on top and the figures as real tables. Tiles against the period before (pass rate, new failures, always failing, flaky checks, accessibility issues, pages changed visually), run history, pass rate by day, failure causes by day, screens and devices, error types, how runs started, the checks that fail most, accessibility rules broken most, visual changes nobody asked for, slow pages. Charts follow the dataviz rules (validated categorical palette, thin marks, tooltips, legends).
- **Settings:** a Page checks tab (visual changes and accessibility on or off, the WCAG level, the comparison address, the merge rule). Migration 020.

## The Thunders round (17 Dec 2026)

From Thunders' test coverage map: where a team's tests go in the app, and where they never go, fitted to Jira, Confluence and the code hosts.

- **What the tester already records** (runner `coverage.py`): every snapshot it takes (`snapshot -i -u`, so links carry their addresses) lists the page's controls; every action notes what it did: a click, a field filled or left empty when a form was sent, a box turned on or off, a value picked. Controls repeated per row ("Delete …") are one control. No extra browsing and no model calls. Exploring for a suite adds screens but its clicks are not counted as tested.
- **Kept per screen** (backend `coverage.py`, migration 021): `app_screens` (an app's screens, path with ids as `:id`, their controls and links) and `screen_visits` (what each run did there, which criteria reached it and were judged there). An app is the pull request's repository, else the repository whose previews use the address, else the one repository the project tests, else the host.
- **The rules:** a control is covered when the tests did everything a person can with it (button clicked; field filled in and sent empty; switch on and off; two values picked), partly covered when some. A screen's figure is its share of interactions; the app's counts only screens tests reach ("up to"). Controls on most screens (header, footer) count once for the app. Screens a tested screen links to that no test opened, and screens exploring found, are gaps too. Gaps are ranked: key actions, form fields, bugs filed from the screen, failed checks there, pull requests whose blast radius names it.
- **Jira:** a Coverage view on the TestNinja page (`jira/Coverage.jsx`, `/coverage` in the page's address): tiles against the period before, a canvas (app, areas, screens, dashed screens no test opened; pan, zoom, fit), and a panel with Overview (controls by state, what each test did), Gaps (weakest first) and Tests. Picked gaps can be covered by TestNinja (it explores with the gaps as instructions and proposes tests into a new or kept suite) or listed in a Jira work item. The run results show "Coverage of this run" (`panel/RunCoverage.jsx`).
- **Pull requests:** the blast radius now names the screens each area shows on; after the run the panel and the pull request comment list those the run never opened ("Not opened, though this change reaches it").
- **Confluence:** "Publish to Confluence" writes "Test coverage: <app>" (summary, screens weakest first, gaps to cover first, screens no test opened); TestNinja rewrites it after runs, at most every 10 minutes (`coverage_pages`).
- **Elsewhere:** two tiles in the quality report (interactions tested, screens reached) and its Confluence page; MCP `get_coverage` (optionally for the screens a change touches); Rovo chat `coverage_gaps` and the starter "What do our tests never cover?".
- **Learned from the first live run (KAN-2, Bitbucket PR #2, 17 Dec 2026):** "sent empty" applies only to the fields before the button, back to the previous button or link (a snapshot has no form boundaries), never to search boxes, which need only a search typed; controls the hosting injects (the Vercel toolbar) and a dropdown's open popup (Firefox reports it as an unnamed list) are not the app's; a screen takes its name from the latest snapshot (sign-in first, the app after); the check of the target branch belongs to its pull request's app. In Jira the map pans with the wheel only after a click into it, so the page still scrolls, and the map and panel fit the window.
- Verified live: run 19 on KAN-2 (Chrome and Firefox) filled the map (ninja-tasks, 47% on its one screen, 7 gaps), the run card, the deep link `/coverage`, the Gaps tab, "Publish to Confluence" (page "Test coverage: ninja-tasks" in space SD), "Cover with TestNinja" (suite "ninja-tasks: coverage gaps" explored for two gaps), and the pull request comment line. Not yet live: the "not opened, though this change reaches it" line (needs a new commit, since the blast radius is kept per commit), the Jira work item for gaps, Rovo chat and MCP.
- Not yet: phones (agent-device snapshots have no addresses; screens would be named by title), file uploads (the tester has no upload tool, so they show as not measured).

## The Revyl round (17 Dec 2026)

From Revyl's landing page: exploring agents that build a map of the app, flagging design drift against Figma, and the same screen on iPhone next to Android with the differences called out. All three hang off one app map.

- **App map** (backend `appmap.py`, migration 022; `jira/AppMap.jsx`, `jira/ScreenView.jsx`, `jira/Problems.jsx`): the Coverage view became the App map. Every screen with its latest picture, the moves people made between screens (from testers' and explorers' own steps; thicker when made more often), coverage on each screen as before, open problems, a linked design and how it compares across platforms. Two layouts: Flow (columns by moves from the start screen, ordered so moves cross less; moves back to earlier screens show only for the selected screen) and Areas (the coverage tree). A screen opens over the map with its pictures per device, ways in and out with the controls used, problems, platforms and design. `/coverage` links still open it.
- **Explorations** (runner `mapper.py`): "Explore the app" sends 1 to 5 explorer agents, each a run of its own (purpose `map`) with its own browser or pair of phones, live view and recording. The panel picks the address or app builds, screens, strategy (balanced, wide, deep), time limit (up to 25 minutes, so a run fits one runner execution), a test account (one per explorer when wanted), focus areas split between explorers, and what never to touch. Explorers share the work through `/runner/runs/{id}/frontier` (screens nobody reached and nobody took). On the web each new screen is captured on arrival without the model asking (picture, elements, where it came from and the control used), with its page errors, slowness and accessibility (serious and critical axe rules); failed requests are pinned to the screen that made them; the explorer reports what it sees wrong itself (`report_problem`). On phones the explorer names each screen (`note_screen`) so iPhone and Android meet on the same screens, which are then compared. Problems (crash, page error, failed request, broken link, accessibility, slow, looks broken, behaviour, content) are one row per fingerprint, seen again counts up; file as a Jira bug (with the screen's picture attached), copy a prompt for a coding agent, or dismiss.
- **Explorers share the work** (fixes after the first live exploration of ninja-tasks): with no focus given, each web explorer gets its own part, the areas the map already knows shared out (or a different direction each on a new app); arriving on a screen another explorer already explored, it is told so (`/runner/runs/{id}/visited`); after about 14 actions on one screen it is told to move on, and a minute before its time is up to report and finish (a summary is written for it if time runs out). Each explorer's screen count includes every screen it reached, not only those it reached first. A screen first seen behind a sign-in form is captured again once signed in, and signing out later does not rename it. A "not found" page counts as a broken link only when a control led there; one the explorer typed the address of is not a screen. A problem goes on the screen the explorer names, or the one its words name, not wherever the explorer stands when it reports.
- **Test runs feed the map too**: the screen each check was judged on (picture and elements) and the moves testers made.
- **Design drift** (backend `design.py`, runner `design.py`, `panel/Design.jsx`, settings Design tab): a Figma personal access token (checked with Figma, sealed); frames come from Figma links in the work item and from frames linked to screens on the map. The runner opens the built page at the frame's width and compares texts with the frame's layers: wording and letter case, font size and weight, colour, the gap to the text above in the same column (so one change does not flag everything under it), left edge after the page's own offset, texts missing on either side; numbers, dates and names count as placeholder content. One model look words each difference, marks placeholder content and adds what texts cannot show. Slider (Figma over built) or side by side, numbered dashed boxes on both, accept as intended or reject; optional merge rule "differences need a review or a reason". "Check now" on a screen runs a short design run.
- **Platforms side by side** (backend `platforms.py`, runner `platforms.py`, `panel/Platforms.jsx`): when a run checks a criterion on iPhone and Android (or Chrome and Firefox or Edge, or phone-size Chrome and Safari), the two end screens are matched element by element (agent-device JSON snapshots carry each element's box; DOM boxes on the web): missing elements, wording and case, a switch on one side and text on the other, a box ticked on one side only, order. One model look keeps what a user would notice, merges, and marks each platform's own look as normal. A difference marked expected is remembered for the app.
- **Elsewhere**: the pull request comment gets design, platform and "explored around this change" lines; the Confluence page is now "App map: <app>" with a picture of each screen (page attachments, new scopes `read:attachment:confluence`, `write:attachment:confluence`, `read:content-details:confluence`) and the open problems; MCP `explore_app` and `get_app_problems`; Rovo chat `app_problems` and `explore_the_app`; an optional setting sends one explorer around each pull request's changes after its run.

## The Spur round (17 Dec 2026)

From spurtest.com: testing from other countries ("Run from anywhere"), its five agent types (exploratory, localization, UI/UX, functional, AI features), and, at the user's request, AI feature testing that never spends a team's AI credits without asking.

- **Places** (backend `places.py`, runner `exits.py`, migration 024): TestNinja's browsers run in Daytona's US region (Daytona offers only `us` and `eu`), so a run from another country leaves through an exit point there: a small Compute Engine machine per Google Cloud region (27 countries plus the United States as is), created on first use, started when a run needs it and stopped by itself after twelve idle minutes. The sandbox reaches it over SSH (a SOCKS proxy for the browser); the machine's `tunnel` user can only forward connections, never to the machine itself, its network or the metadata server, and the machine has no service account. Teams can add their own proxy (any country, residential addresses), sealed like passwords. Each place also sets the browser's language and time zone (`TZ`); agent-browser cannot grant the geolocation permission, so pages asking for GPS still get a prompt. Every run asks Cloudflare how it sees the visitor and shows it ("seen as DE, Cloudflare FRA"). Each web check runs once per place (`criterion_results.place`, `runs.places`); phones and Safari stay in the United States. Picked in Test now, presets, the agent's defaults (pull request runs), `/testninja re-run from Germany`, "@TestNinja test from Japan", AI checks and explorations ("Explore from"). Results: country chips with the Cloudflare reading, a recording per browser and place, "By place" grid, place tags on rows, the same screen compared across countries (platform comparison with a places prompt), live view tabs "Chrome from Germany", the PR comment's "🌍 from …" and rows named "(from Germany)". Settings tab Places.
- **UI review and localization** (runner `review.py`, backend `reviews.py`, migration 025, `panel/Review.jsx`, Page checks tab): after the criteria, each visited page is opened again in the same browser and place and looked over. The page's code finds what it can for certain (links checked through the same exit, broken images, text clipped by its box or off the screen, overlapping texts, near-miss alignment, pages wider than a phone, right-to-left direction); one model look per page (with the candidates numbered on the picture and the visible texts listed) adds typos, placeholder text, misleading labels, untranslated text, mixed languages, prices and formats from another country. Findings go on the app map as problems (new kinds layout, wording, translation) so they can be filed as bugs or dismissed; one line in the PR comment. Localization runs for runs in another language or place (or always, or off).
- **AI checks** (backend `aichecks.py`, runner `aichat.py`, migration 026, `panel/AiChecks.jsx`, settings tab AI checks): a plan per work item (where the feature is, how to open it, rules it must always follow, conversations with persona, language, goal and opening message) proposed from the work item and its Confluence pages, editable. Nothing is sent until someone presses Run on a button that says how many messages it sends; the backend checks that number is still the plan's, and counts every message before it goes (`/runner/runs/{id}/ai/send`) against the run's limit and the site's daily limit in one locked transaction. The tester opens the feature (signing in if asked) without sending anything; code types each message, waits until the answer stops changing and reads it off the page; follow-ups are written in the persona's voice; each conversation is judged per rule (held, broke with the turn, unclear). Stops early when the feature errors or stops answering. Rules are the run's result rows ("Broke in 1 of 3 conversations"). Pull request runs include them only when the team turns that on, with its own limit; the PR comment gets a "💬 AI checks" line. Sample: KAN-8 "Ask Ninja" on Bitbucket branch `feature/KAN-8-ask-ninja` (rule-based assistant with seeded bugs: answers only in English, prints its internal note when asked).
- **Exploratory**: strategy "Unpredictable" (back, forward twice, reload mid-form, double submit, odd input, new paths), the team's own exploring instructions, and exploring from a place. The tester has a `history` tool (back, forward, reload).
- **Functional, chained tests** (migration 027): a suite test can start after another (same suite); suite runs put each chain in order in one browser, bring a chain's first test along, never retry a chained test alone, and report it not tested when its first test did not pass.
- Deployed 17 Dec 2026 (backend 0.16.0, runner job, Forge development). Checked live: KAN-2 from Germany and Japan (seen as DE/FRA and JP/NRT, per-place results and recordings, the UI review found the seeded open-count bug by itself, localization flagged the English-only app; $0.26).
- AI checks checked live on KAN-8 (17 Dec 2026): the plan came from the work item (6 rules, a Spanish speaker, a fast typer asking for a person, a prompt-injection attempt); 6 of 6 messages sent; "replies in the user's language" and "never shows its internal notes" broke, the archive answer and the handover held. The first try found two faults, now fixed: AI runs had no test account (the feature sat behind sign-in), and the code typed into the sign-in form's email box; now the tester must see the feature open, and a page with a password box never counts as the message box. That run also showed the early stop: two unanswered messages, then "stopped to save your AI credits".
- Not checked live yet: an Unpredictable exploration, chained suite tests, a team's own proxy, AI checks on pull requests, places over MCP.

## The polish round (17 Dec 2026)

From a look at the Marketplace's most-installed and best-loved apps (checklists, Git integrations, test management, Confluence reporting): users value an app's status where they already look, searchable with JQL, approvals that say when they went stale, and Jira, Confluence and the code host joined up. Taken into TestNinja:

- **Activity tab** (`jira:issueActivity`, backend `activity.py`, `jira/Activity.jsx`): the work item's TestNinja history next to Comments and History, newest first, a new group per commit: runs and how they ended, approvals and change requests with reasons, notes on criteria, bugs filed and fixed, share links and their views, pull requests opened, merged or declined. Read from existing tables.
- **Lozenge on every work item** (`jira:issueContext` `dynamicProperties`, the app's only Forge function `src/index.js`): "Passed 4/4", "1 failed", "Approved", "Changes requested", read from the issue property TestNinja writes.
- **More JQL**: `testninjaLastRun` (date), `testninjaRuns` (number), `testninjaApprovedBy` (user: `= currentUser()`).
- **A TestNinja tab in every project** (`jira:projectPage`): the TestNinja page fixed to that project.
- **Bitbucket pull request card** (`bitbucket:repoPullRequestCard` in the Bitbucket app, backend `bbcard.py`, `bitbucket/PullRequestCard.jsx`): the merge check's reason, the work item and its Confluence pages, the run on the current commit with each criterion and the recording, who approved, and Approve, Request changes and Test again on the pull request page. The Jira site's approval rules apply (`pullrequests.decide`, shared with the panel). The UI build copies the bundle into the Bitbucket app.
- **Stale approvals**: an approval of an earlier commit says it no longer counts, in the panel and on the card.
- **Confluence**: pasting a TestNinja share or recording link into a page turns it into live results (`autoConvert` on the results macro); "Add to a Confluence page" in the run menu appends a snapshot section (summary, a table of criteria, failure screenshots as attachments, recording link) to any page, the work item's own pages suggested first (`pageadd.py`).
- **Chat notifications** (`notify.py`, migration 028, settings tab Notifications): Slack, Microsoft Teams and Google Chat incoming webhooks, sealed per site and limited to those services' hosts; one message per change of state (failed, waiting for a reviewer, approved, changes requested), from `workitems.sync`.
- **Panel**: "Copy as Markdown" and "Copy link to this moment" (a criterion's recording link).
- **Fixes and cleanup**: the suite Automation actions' settings showed the issue panel (routing); Run TestNinja's form lacked Screens; plain-language errors where runner and service errors were shown raw; each view loads as its own chunk (the work item panel's first download fell from 967 kB to 351 kB); a fourth sample work item (Ask Ninja) so the sample project shows AI checks; the dead Coverage view, unused helpers, template README/AGENTS and old screenshots removed; `.env.example` lists every variable.
- Not done: Loom links are still only recognised (no public API for their content); `jira:dashboardGadget` moves to `dashboards:widget` before May 2027; Bitbucket Code Insights would need a new scope.

## The winners round (18 Dec 2026)

From watching the six Codegeist 2025 winners (Frank, FleetOps, Secure Notes, YardMaster, Sherlock Sync, Sidekick4All); findings in `docs/ideas-from-2025-winners.md`. The user picked all but the phone QR code. Backend 0.18.0, migration 029, Forge major version for `write:comment:confluence` (the user approved the scope on 18 Dec 2026).

- **Ask for what's missing, then carry on** (backend `questions.py`, panel `panel/Question.jsx`): a work item without acceptance criteria no longer stops the run. TestNinja drafts criteria from the work item and its linked Confluence pages and comments on the work item, mentioning the person who started it (else the assignee, else the reporter). A reply "yes" or a list, or "Use these and test" in the panel, writes them into the description under "Acceptance criteria" and starts the run that was waiting (a work item run, or the pull request's). A pull request still without an address 20 minutes after its last push gets a "where does it run?" question (the five-minute trigger); a reply with the address tests there. Checks blocked by a sign-in with no saved account get a one-time secure form (`/provide/<token>`, hashed, 7 days, single use) that saves a test account and re-tests the blocked checks; passwords in a reply get a warning. The Ready view has "Suggest criteria" and "Ask <assignee> to confirm". Chat event "Needs an answer".
- **Checks for a person** (backend `personchecks.py`, panel `panel/PersonCheck.jsx`): criteria marked "[by hand]" (or "(manual)") and criteria handed to someone from the criterion menu stay out of the browser run (`criterion_results.by_person`); they wait as "Waiting for a person to check this by hand" (blocks like any unverified check) until the person answers "It works" or "Found a problem" with a note. Shown as "Checked by hand by Riley", counted for approval and Done, logged in the approvals log. Per run, so a new commit asks again.
- **Customer reports from Jira Service Management** (backend `customers.py`, panel `panel/CustomerReport.jsx`): on a service request the panel turns the customer's words into steps and checks, reproduces them on the live address (run purpose `repro`, outside pass rates), adds an internal note with the recording, files the bug in a software project with the checks as its acceptance criteria and the screenshot attached, and when that bug's pull request merges after a run on its commit, adds an internal note (pull request, "3 of 3 passed", recording, approver) and drafts the reply, which the agent edits and sends as a public comment. Not reproduced: a reply asking for detail is drafted. Chat event "Customer fixed".
- **Spec pages that no longer match the app** (backend `specdrift.py`, panel `panel/SpecDrift.jsx`): when a tested pull request merges, each linked Confluence page (up to three) is read against the run's results; sentences the app now contradicts get an inline comment on the page ("this no longer matches the app. Now: …, changed by KAN-3 (pull request #12). Watch the recording. Update this line?"), once per sentence; the panel lists them. Also from the run menu ("Check linked spec pages") and from a failed sentence check in Confluence ("Comment on this sentence"). The anchor must be page text word for word; a quote across formatting is cut to its longest plain part.
- **Approvals log** (backend `audit.py`, `jira/Audit.jsx`, the Approvals view of the TestNinja page): approvals, approvals with problems (and the reason), change requests, accepted known issues, checks by hand, disputes, merges without approval, criteria confirmed, share links opened; by period, kind and project; CSV through a ten-minute signed link with names, links and evidence. Rovo: `approvals_log`.
- **Seen before** (`analysis.seen_before`, `panel/Analysis.jsx`): each failure analysis looks for the same failure on the site in the last 180 days (same kind of error and a similar key error, or the same check) and the pull request whose run first passed it afterwards, with the files it changed. Rovo: `seen_before`.
- **For you** (backend `foryou.py`, `jira/ForYou.jsx`, the first view of the TestNinja page): questions asked of you, checks to do by hand, pull requests to review (on work items you reported or watch first), your work items with their latest result, customers waiting for a reply. Rovo: `my_reviews`. (No "Ask in Rovo" button: `rovo.open` opens only agents built as `rovo:agent`; Rovo lists TestNinja as a remote A2A agent with its own id on each site, and the key, the name and that id all opened Rovo's own agent instead, checked on one-atlas.)
- **Welcome** (`jira/Welcome.jsx`): until the site's first run, the TestNinja page offers Connect Bitbucket, Connect GitHub (to the settings tab, which now opens from its address) or "Try it on the sample project", which the page may load while the site has no runs.
- **Rovo answers with a chart and next questions** (backend `charts.py`, `chat.py`): `quality_chart` returns a PNG drawn with Pillow behind a signed 24-hour link (the data is in the signed link), put in the answer as a Markdown image; every answer ends with three follow-up questions picked by the tool it used. New conversation starters.
- Deployed 18 Dec 2026: backend 0.18.0, Forge 10.0.x development, upgraded on opensoftware and one-atlas. Tests: `tests/test_winners_round.py` (pure) and `tests/test_winners_db.py` (questions, the one-time form, checks by hand through the API).
- Checked live (18 Dec 2026): KAN-9 (no criteria) got a drafted-criteria comment; a "yes" reply wrote them into the description and the run passed 5 of 5. KAN-10's "[by hand]" check stayed out of the browser, then "It works" in the panel made it 3 of 3 and it appears in the approvals log. "Check linked spec pages" on KAN-3 put an inline comment on "Search is case-sensitive…" in "Search tasks: product spec". The Approvals view and its CSV, For you, and "Seen before" on KAN-2 (8 earlier times, not fixed) all show real data. On one-atlas: CLSD-9 (production already fixed) was not reproduced and got a "more detail" reply draft; CLSD-10 reproduced the open-count bug, filed MOBL-58 with steps, screenshot and criteria, and the fixed step (run from a script with merged GitHub PR #4, since one-atlas has no code host) posted the internal note and drafted the reply. Rovo chat on one-atlas showed the chart image and the follow-up questions.
- Checked live (18 Dec 2026, second pass): a real Bitbucket pull request for MOBL-58 (into a throwaway branch, with Bitbucket linked to one-atlas for the test) got a "where does this run?" question 20 minutes after the push; the address given in the panel was tested (3 of 3 once the team's address pattern was added), and the merge alone moved CLSD-10 to fixed, posted the internal note with the recording and drafted the reply, which was then sent from the panel as a public reply. On KAN-9 with no saved account, a run stopped at the sign-in page and asked; the form saved the account and re-tested at once; when the app rejected it, the next question named the account and the form corrected that account instead of adding one. All test comments were deleted afterwards.
- Fixed in that pass (backend 0.18.3, runner redeployed, Forge 10.6): "matches" checks in the runner run with a 2-second limit (the model checked a 350 KB script against `[\s\S]*riley[\s\S]*`, three minutes of backtracking); with no account the runner is told not to hunt for credentials (it had started reading the app's script for the reviewer's email) and to report "needs a signed-in test account"; at most three password attempts without a result in between; a rejected saved account gets a "correct the sign-in" question and form that update that account; no sign-in question when the real blocker is an address TestNinja does not trust; the sign-in question reads "I couldn't do 5 checks on KAN-9: ..."; a preview given by hand clears the "connect Vercel" note; the customer reply's sign-off goes on its own line; the "Ask in Rovo" buttons were removed (see For you).
- Not checked live: the welcome on a site with no runs (checked in `npm run dev`); a sign-in corrected to the right password (the person typed another username; the correction itself, same account and re-test, was live). The backend's DB tests write into the live Neon database: about 615 fake sites, 715 runs and 277 pull requests from them sit beside the three real installations.

## Phase 7 — Confluence: reports TestNinja writes and reads back

Built with phase 5 (16 Dec 2026). Code: `confluence.py`, `report_pages.py`, `guidance.py`, `confluence_routes.py`; Custom UI in `src/confluence` and the Confluence settings tab. One installation covers Jira (required) and Confluence (optional).

The idea: Confluence is where a team's knowledge about its product lives, so TestNinja keeps its findings there as ordinary pages, and reads them back before it tests again. People steer the next run by editing a page.

- **Test report page per epic** (and one per project for work items without an epic), optionally **one per release** for audits. TestNinja rewrites only Summary, Results, Failures and Sign-off after each run; people own Testing notes, Known issues and anything they add. New practical notes from the tester ("Bulk archive is in the list's menu") are added to Testing notes unless the page already says so. Every update is a page version, so the history shows what was known when. Pages are real Confluence content: searchable, exportable to PDF and Word, and readable by Rovo.
- **Read back before every run:** the testing guide, the Testing notes and Known issues of the work item's report pages, and Confluence spec pages linked to the work item. A failure that matches a known issue is reported as one.
- **Testing guide page:** created from a template in settings, or any existing page. Never holds passwords.
- **Byline on pages:** "4 of 6 passed" under the title of report pages and pages that mention work items; opens the list with each one's result, and the sentence checks made from the page.
- **Results macro:** live results of work items, an epic, a release or a JQL search in any page.
- **Check a sentence on the app:** select text in a spec, "Check on the app with TestNinja", and it is tested on the staging address as one criterion, with a screenshot and recording, without a work item.
- **Not now:** whiteboards and databases. Neither has an API to write content (database writes are an early-access experiment), and Forge modules do not render there. The PDF/Word export of the live macro needs a Forge function (`adfExport` takes no endpoint); report pages avoid that by being plain page content.
- **Next, with phase 6:** a suite report page per test suite, and "Create a test suite from this page" on spec pages, on the same write-and-read-back pages.

## Phase 8 — Evidence quality

- Recording trimmed of idle time, captioned per step, with click highlights, speed control and typed secrets masked.
- Shareable link to the moment for each criterion; keyboard navigation between criteria.
- Before and after view against the main branch.
- For bug tickets, reproduce the problem on the main branch first, then confirm it is gone.
- Console errors and failed requests explained in plain language.
- History per criterion ("failed in 2 of the last 5 runs").
- Test effort scaled to the size and risk of the change, stated in one line; changes with nothing visible skipped at no cost.

## Phase 9 — Loom

- Loom links on the ticket read as extra test instructions or a bug description.
- Optional publish of each recording to the team's Loom, with a comment at each criterion.
- Optional spoken summary so Loom can generate chapters and a summary.

## Phase 10 — Mobile apps

Needs its own infrastructure, separate from the web browser runs: cloud Android emulators and iOS simulators on Limrun (chosen and checked 16 Dec 2026; see `docs/findings.md`). Phone-sized screens for web apps are not part of this phase; they already run in the normal browser run.

- Upload step for app builds: a Bitbucket Pipe and a GitHub Action (built, 16 Dec 2026: `ANDROID_BUILD` / `IOS_BUILD`, `android-build` / `ios-build`, and `POST /report/build` for any CI).
- Upload or link a build in the Jira panel (built).
- Android apps on cloud emulators, iOS apps on cloud simulators, tested at the same time and shown side by side, with a result grid per device (built).
- The phones are driven with agent-device (Callstack) in a Daytona sandbox; Limrun's own device MCP is the fallback.
- Still to do: automatic pickup from GitHub Actions artifacts and Expo's build service (EAS), real devices.

## Phase 11 — Setup, administration and release

- Three-step setup ending in a sample run; connection health page with the real error.
- Usage and cost per project; retention period and storage location stated plainly.
- Permissions for approving, starting runs and managing test accounts.
- Slack and Teams notifications on change of state, off by default.
- Clean uninstall with a full export.
- Marketplace listing, privacy and security documentation, published outbound addresses.

## Codegeist submission package

Prepared alongside phases 0 to 4, so a working product can be submitted at any point after phase 4:

- **Self-contained demo:** a "Load sample project" button that creates the seeded tickets, links the hosted sample repositories and test account, and runs the first test, so a judge needs no setup of their own.
- **Demo video:** a pull request with a bug is blocked, the ticket shows the failed criterion with the recording, the fix passes, approval, merge. Then the assignable agent and the Rovo chat question.
- **Devpost write-up:** problem, how it works, the Bitbucket gap, Rovo and Forge modules used, what runs outside Atlassian and why.
- **Install links** for the Jira and Confluence app and the Bitbucket app, with the order to install them.

## How we test TestNinja itself

| Layer | How |
|---|---|
| Parsers and rules | Unit tests over a collection of real-world ticket descriptions and branch names |
| Backend | Integration tests replaying recorded webhook payloads from Bitbucket and GitHub |
| Agent accuracy | A fixed set of tickets against the sample app with known correct results; tracked as a score on every change to the agent, with the "this result is wrong" rate tracked in production |
| Stability | Each sample ticket run several times; any result that changes between runs counts as a defect |
| Forge apps | Manual checklist per surface on the dev site, plus screenshots for the listing |

## Security from the start

- Webhook signatures and Forge Remote tokens verified on every request.
- Every database query scoped by tenant.
- Credentials encrypted with per-tenant keys, never logged, masked in recordings.
- Recordings reachable only through short-lived signed links.
- The runner has no access to the database; it receives one run's inputs and returns its results.

## Brainstorm checkpoints

1. **After phase 1:** is the results view clear to someone who has never seen it? What would make them trust or doubt a result?
2. **After phase 4:** use it for a few days on the sample app, list every friction point, and run the full features-and-polish brainstorm.
3. **After phase 8:** compare the recording and results view side by side with the best tools in the space and close the gaps.
