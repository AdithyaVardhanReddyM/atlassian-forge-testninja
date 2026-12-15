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
| Models | Gemini only. OpenRouter (through ADK's LiteLLM connector) while its credits last; Vertex AI on `testninjs` before submission. First pick `gemini-4-hydrogen` | One setting switches provider. The model plans, acts and judges each criterion |
| Browser | Chromium in a Daytona sandbox per run, on a virtual screen; ffmpeg records the screen inside the sandbox; the agent drives it over CDP through a signed preview link | Keeps browser compute off GCP credits; the recording does not depend on the driving tool |
| Browser actions | Vercel's `agent-browser` (accessibility snapshot with element references) as the first set of tools; Stagehand later for cached, replayable actions | Small, reliable tools for the model; cheap repeat runs later |
| Runner | Cloud Run Jobs running the agent loop; the browser lives in Daytona | A stuck browser never affects the API; runs scale on their own |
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

- **Assignable agent** in Jira through `rovo:agentConnector`, backed by the backend's A2A endpoint: assigning a ticket to TestNinja starts a run and writes the results to the ticket.
- **Workflow trigger:** moving a ticket to a chosen status (for example "Ready for testing") starts a run.
- **Steering by mention:** "re-test criterion 3 on a phone-sized screen" in a ticket comment starts a focused run.
- **Rovo chat:** a Rovo agent with actions that answer "what failed in this sprint?" and "which tickets are waiting for approval?".
- **Callable by other agents:** MCP tools `run_tests`, `get_results` and `get_failures`, so a coding agent can test its change, read the failures, fix and ask again.
- Phone-sized and tablet-sized screens in the same run.

**Done when** a ticket assigned to TestNinja gets tested and reported without anyone pressing Run; a question in Rovo chat returns the correct list; and a coding agent connected over MCP fixes the seeded bug using TestNinja's failure report.

This is the first complete product. **Stop here, use it on the sample app for a few days, and brainstorm the next round** before starting phase 5.

## Phase 5 — Jira, everywhere it helps

- Searchable fields: TestNinja status, failed criteria count, approved or not.
- Development panel entry for each run, with passed, failed and skipped counts.
- Automation actions "Run TestNinja" and "Get TestNinja result".
- Workflow rule: block Done unless the current commit is approved, with a clear message.
- Dashboard widgets: awaiting approval, failed this sprint, pass rate by sprint, merged without a run.
- Bulk re-run from a sprint, backlog or search; board card text; command palette entries.
- Approval rules: number of approvers, restrict to a group.
- Create a bug from a failed criterion, prefilled, with a similar-bug warning and a comment on the bug when a re-test passes.
- Comment on a single criterion; "this result is wrong"; accept a known issue; save a passing check as a standing check.
- Copy a fix prompt; hand a failure to a coding agent.
- Read-only share link with expiry and view log; export as PDF or CSV.
- Presets for dark mode, language and user role; "re-run with a preset".

## Phase 6 — Confluence

- Testing guide page per space, read by the agent before every run.
- Results block macro for a ticket, epic, release or filter, exporting as a real table.
- Release test report page, created and kept current automatically.
- Sign-off page with approvals by commit, exportable to PDF.
- "Tested 12 of 14" indicator on requirements pages in spaces that opt in.
- "Add to page" from a ticket.

## Phase 7 — Evidence quality

- Recording trimmed of idle time, captioned per step, with click highlights, speed control and typed secrets masked.
- Shareable link to the moment for each criterion; keyboard navigation between criteria.
- Before and after view against the main branch.
- For bug tickets, reproduce the problem on the main branch first, then confirm it is gone.
- Console errors and failed requests explained in plain language.
- History per criterion ("failed in 2 of the last 5 runs").
- Test effort scaled to the size and risk of the change, stated in one line; changes with nothing visible skipped at no cost.

## Phase 8 — Loom

- Loom links on the ticket read as extra test instructions or a bug description.
- Optional publish of each recording to the team's Loom, with a comment at each criterion.
- Optional spoken summary so Loom can generate chapters and a summary.

## Phase 9 — Mobile apps

Needs its own infrastructure, separate from the web browser runs: cloud Android emulators and iOS simulators, with the provider chosen at the start of this phase. Phone-sized screens for web apps are not part of this phase; they already run in the normal browser run.

- Upload step for app builds: a Bitbucket Pipe and a GitHub Action.
- Automatic pickup from GitHub build output and Expo's build service.
- Android apps on cloud emulators.
- iOS apps on cloud simulators, shown side by side with Android.

## Phase 10 — Setup, administration and release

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
3. **After phase 7:** compare the recording and results view side by side with the best tools in the space and close the gaps.
