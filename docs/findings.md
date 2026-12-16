# TestNinja — risk check findings

Answers to the phase 0 risk checks in [testninja-build-plan.md](testninja-build-plan.md).

## Browser in Daytona, driven from Python, recorded — passed (14 Dec 2026)

Script: `spikes/daytona_browser.py`, then `spikes/build_browser_image.py`.

- Daytona SDK 2.12 (`daytona` on PyPI). One `DAYTONA_API_KEY`; the 2.x SDK ignores `DAYTONA_API_URL`.
- A plain sandbox (Debian 13, x86_64, root) starts in about 2 s. It has no Node or Chromium.
- Installing Node, npm, ffmpeg, agent-browser and Chrome for Testing takes about 70 s, so it is
  baked into a captured image, `testninja-browser-v1` (`sandbox.capture_image`). A run sandbox
  boots from it in about 4 s and has a page open at about 6 s.
- The browser is driven by running `agent-browser` commands inside the sandbox through
  `sandbox.exec`. No browser port is exposed, so no CDP proxying or signed links are needed.
- `agent-browser record start/stop` writes a WebM (30 fps) using ffmpeg. A short TodoMVC run
  was 95 KiB. It is downloaded with `sandbox.fs.download_file`.
- Run sandboxes delete themselves after 10 minutes idle or 45 minutes total.
- Use the async client (`AsyncDaytona`) inside ADK; the sync client refuses to run inside an
  event loop.
- Daytona also has desktop recording (`computer_use.recording`) as a fallback for headed runs.

## ADK agent on Gemini tests criteria in that browser — passed (14 Dec 2026)

Script: `spikes/run_agent.py`. Code: `services/runner/src/testninja_runner/agent.py`.

- Google ADK 2.16 (Python), model `gemini-4-hydrogen` through OpenRouter via ADK's LiteLLM
  connector (`TESTNINJA_MODEL_PROVIDER=openrouter`); `vertex` switches to Vertex AI on `testninjs`.
- TodoMVC with three criteria, the third deliberately false. Results: passed, passed, failed,
  with observations quoting what was on the page. The failure was reported honestly.
- 8 model calls, 13,064 input and 852 output tokens, about $0.03; 20 browser actions; 48 s from
  sandbox creation to video downloaded.
- The first version recorded all results at the end, so they shared one timestamp. The
  instruction now asks for each result right after its criterion is tested, so the video can be
  chaptered per criterion. Not yet re-measured.

## Visible cursor and real-user gestures in recordings — passed (15 Dec 2026)

Script: `spikes/cursor_gestures.py` (no model calls).

- `agent-browser record start <file> --cursor --contact-sheet` draws an animated pointer in the
  video and saves a contact sheet: a timestamped PNG of each distinct visual change, with the
  changed area boxed. The contact sheet is good evidence for a ticket comment.
- Hover revealed a hidden caption; `drag ... --human` swapped two HTML5 drag-and-drop columns
  (a case many tools fail); page and horizontal scroll worked. 14 s for the whole check.
- The agent now has `hover`, `drag`, `double_click`, `scroll` and `select_option` tools.

## Forge Remote from Jira to the Cloud Run backend — working end to end

- Forge app `TestNinja`, id `96424488-2630-4fe7-8071-39121ca49ec1`, Developer Space "TestNinja".
  Installed (development) on opensoftware.atlassian.net. Forge CLI stays on 14.2.0: 16.x needs
  Node 24.22.1 or later (local Node is 24.11.1).
- `jira:issuePanel` (UI Kit) calls `invokeRemote` from `@forge/bridge`; manifest `remotes` points
  at `https://testninja-backend-958932356400.us-east4.run.app` with `operations: compute, storage`
  and `storage.inScopeEUD: true` (required once storage is declared). No Forge function.
- Backend: FastAPI on Cloud Run (`testninja-backend`, us-east4, project `testninjs`). Every
  `/forge/*` route checks the Forge Invocation Token against Atlassian's JWKS
  (iss `forge/invocation-token`, aud the app ARI). Unit tests sign tokens locally.
  `DATABASE_URL` comes from Secret Manager (`testninja-database-url`).
- New projects need `roles/cloudbuild.builds.builder` on the default compute service account
  before `gcloud run deploy --source` works.
- The home router's DNS (192.168.29.1) refuses `*.neon.tech` lookups. Locally, append
  `&hostaddr=<ip>` to `DATABASE_URL` (resolve with `dig @1.1.1.1`) or switch the Mac to public DNS.
  Cloud Run resolves Neon normally.
- Sample ticket KAN-1 holds the TodoMVC criteria used in the agent check.
- Endpoint module keys are limited to 23 characters (`^[a-zA-Z0-9_-]+$`); `forge lint` does
  not catch a longer one. Our first key (26 characters) left the panel on Jira's loading
  skeleton with no request reaching the backend. Renamed to `testninja-remote`.
- The panel still stayed on the skeleton after the rename. Cause: the home router's DNS
  (192.168.29.1) also answers REFUSED for the Forge app CDN hosts
  (`<random>.cdn.prod.atlassian-dev.net`), so the hidden UI Kit frame never loads and Jira waits
  forever. Public DNS (1.1.1.1) resolves them. Fix on this Mac: public DNS for the Mac, or
  Chrome's Secure DNS. Before blaming app code for a stuck Forge panel, run
  `dig <frame host>` against the local resolver.
- Moved `@forge/react` and `@forge/bridge` off the template's `-next` prereleases to the stable
  12.6.1 and 7.5.0.
- The issue panel icon comes from the app's own resources: `icon: resource:icon;testninja-icon.svg`
  with a resource `icon` at `static/icon` holding only the SVG (copied from `assets/icon/`, where
  `build_icon.py` generates it). Shows in the issue's Apps menu after a plain deploy (3.2.0), no
  reinstall.
- With Chrome on Secure DNS (Cloudflare), KAN-1 shows "Not tested" and "Service connected,
  backend 0.1.0, development"; Cloud Run logged `POST /forge/jira/issue-panel` 200 and Neon
  `installations` holds the opensoftware.atlassian.net row.

## Phase 1 testing loop on a Jira ticket — first run end to end (15 Dec 2026)

- KAN-1 run from the Custom UI panel: criteria and preview read from the real ADF description;
  Cloud Run Job `testninja-runner` (us-east4, 1 vCPU, 1 GiB, 30 min task timeout, no retries)
  tested 3 criteria in 68 s for about $0.09 (27 browser actions). Results: passed, passed,
  failed (the deliberately false criterion), retried once before being reported. Recording
  65 s, chaptered per criterion, opened at the failure; screenshot per criterion.
- The backend starts each run with the Cloud Run Admin API (`jobs:run` with env overrides:
  run id, per-run HMAC token, backend URL). The runner never touches the database; it reads
  its inputs from `/runner/runs/{id}` and reports to `/runner/runs/{id}/events`.
- Evidence lives in `gs://testninja-evidence-testninjs` (uniform access, public access
  prevented) under `<installation>/runs/<run>/`. The panel gets 60-minute V4 signed links,
  signed through the IAM signBlob API (the compute service account has Token Creator on itself).
- Forge Remote sends the app's Jira token when the endpoint module has
  `auth.appSystemToken.enabled: true`; the backend reads the ticket with it from
  `api.atlassian.com/ex/jira/<cloudId>`. Adding `read:jira-work` and the media and image
  egress made this a major version; `forge install --upgrade` went through without a prompt.
- Custom UI plays a WebM from a signed Cloud Storage link inline once
  `permissions.external.media` lists `https://storage.googleapis.com` (risk check answered).
- Live progress by polling every 3 s works; Forge Realtime not needed yet.

## Phase 1 done: three seeded tickets, three identical runs each (15 Dec 2026)

Sample app Ninja Tasks (`demo/sample-app`, https://ninja-tasks.vercel.app) with a login; tickets
created by Settings > Load sample project, signed in with the saved test account.

| Ticket | Expected | Runs 1-3 (after the fixes below) | Time | Cost |
|---|---|---|---|---|
| KAN-2 Add tasks with a priority | passes | 3 of 3 passed, all three runs | 54-82 s | $0.07-0.09 |
| KAN-3 Search tasks by title | seeded bug | criterion 2 (case-insensitive) failed after 2 attempts, all three | 82-148 s | $0.12-0.22 |
| KAN-4 Bulk-archive completed tasks | flag off | nothing could be verified (feature flag bulk-archive is off), all three | 51-89 s | $0.08-0.09 |

What the first runs taught, and the fixes:
- The agent only saw the criteria, so a feature described as flagged looked like a failure.
  Runs now carry the ticket summary and the rest of the description as context (the criteria
  section, which may hold reviewer notes, stays out).
- Strikethrough and other visual states are not in the accessibility tree; the agent marked
  them could-not-verify. A `computed_style` tool now reads computed CSS.
- ADK runs parallel tool calls concurrently: a click landed before the form was filled. Browser
  actions now go through a lock, in the order the model asked for them.
- Issue panels appear only on tickets where someone added them. A `jira:issueContext` module now
  shows TestNinja, collapsed, on every work item.
- Neon closes idle connections; the pool now checks connections before use.
- Sign-in with a saved account works; the password never reaches the model or any log.

## Previews on any hosting (15 Dec 2026)

- How others find the app to test: QA.tech detects Vercel and Netlify previews on GitHub and
  offers an SSH tunnel; Spur reads Vercel (with the bypass secret) or deploy-bot links, or takes
  `override_urls` from a workflow; QA Wolf reads GitHub deployment records or a "notify on
  deploy" Action; TestMu's Kane CLI takes `--url`; Revyl uploads a build tagged with commit and
  PR. None detects previews on Bitbucket, and none runs the pull request itself.
- Bitbucket Pipelines' proxy (localhost:29418) reportedly refuses build-status writes, so the
  TestNinja step cannot skip its key that way. It uses a key per Jira site.
- agent-browser `open <url> --headers <json>` keeps the headers for later navigations on that
  origin and never sends them to other origins (checked against httpbin and postman-echo). The
  runner sends preview access this way.
- The browser sandbox image `testninja-browser-v1` runs Debian 13 with Node 20, curl and
  agent-browser 0.45, so the readiness check runs in the sandbox with Node's fetch.

## GitHub (phase 3, 15 Dec 2026)

- Neon's pooled connection string is PgBouncer in transaction mode: each statement may run on a
  different server session. The per-pull-request lock was a session-level advisory lock, so it
  could be taken on one server session and "released" on another and stay held; two test runs
  at once deadlocked on it. The lock is now `pg_advisory_xact_lock` inside a transaction held
  open on its own connection, and the work runs on a second connection.
- Lower-case branch names are upper-cased to find keys (`feature/kan-3-search` is KAN-3), so a
  Dependabot branch `dependabot/npm/vite-6.1` named VITE-6. On GitHub that would have blocked
  every dependency update with "Could not read VITE-6". Keys now count only when their project
  exists on the Jira site (the list is kept for ten minutes).
- Vercel puts every branch's previews in one GitHub environment ("Preview – <project>"), and
  GitHub marks earlier deployments in an environment inactive when a new one succeeds, so a
  pull request's own deployment can be "inactive" while its address still serves that commit.
  Inactive deployments of the commit are used.
- A new Vercel project has Vercel Authentication on for every deployment
  (`ssoProtection: all_except_custom_domains`); the Bitbucket sample project has it off. The
  GitHub sample keeps it on, with a Protection Bypass for Automation key saved as preview access
  for `ninja-tasks-gh*.vercel.app`.
- New Vercel projects no longer create GitHub deployment records
  (`gitProviderOptions.createDeployments: disabled`); they post only a commit status linking the
  dashboard. TestNinja then needs a Vercel token that can read the project (the site's token was
  scoped to the Bitbucket project), or the project's "Create deployments" Git setting turned on,
  which the GitHub sample now has.
- Jira and GitHub are often signed in to in different browsers. The Connect GitHub card shows
  the install link to copy into the other browser; the link is signed for the Jira site and the
  admin, and works for 30 minutes.

- The main-branch check must not excuse a failure in a feature the pull request adds. The tester on `main` now records "not on this branch" as could not verify, stored as `absent`, and that failure counts as new. Only the same wrong behaviour on `main` excuses a failure.
- The runner reads the OpenRouter key from Secret Manager (`testninja-openrouter-api-key`, latest version), not from `.env`. A new key has to be added there as a new version.

## The agent (phase 4, 15 Dec 2026)

- `rovo:agentConnector` (Forge CLI 14.2.0 accepts it) sends A2A 1.0 JSON-RPC to an `endpoint`
  module: `SendMessage`, `GetTask`, `CancelTask` (PascalCase; enums such as `ROLE_AGENT`,
  `TASK_STATE_WORKING`). Parts are `{"text": ...}` and `{"data": ...}`, with no `kind`.
  `SendMessage` answers `result.task`; `GetTask` answers the bare task in `result`. Jira polls
  `GetTask` (non-streaming) and shows `status.message`; nothing is posted on the work item, so
  the backend writes the results comment itself (reports.py).
- A work item request carries a data part: `invocationType` (`ISSUE_ASSIGNMENT`,
  `ISSUE_COMMENT_MENTION`, `ISSUE_WORKFLOW_ASSIGNMENT`, `ISSUE_MANUAL_TRIGGER`, `AUTOMATION`),
  `issue.fields.key`, `userAccountId`, and for mentions `comment.body` as plain text. There is
  no cloud id in the payload; it comes from the invocation token's installation contexts.
  Rovo chat messages have a text part only, and `contextId` on follow-ups.
- Adding the connector makes the app's system user non-mentionable in that environment
  (`forge lint` asks for approval); people mention the TestNinja agent user instead. In
  development, people who are not app contributors get "technical problem" errors.
- Jira has no "transitioned" product event: a status change is `avi:jira:updated:issue` with a
  `changelog` item for `status` (`to` is the status id, `toString` its name). Comment events
  fire on edits too, and carry the body as ADF.
- Several screens in one run: agent-browser's recording keeps the frame size it started with
  and stretches the page when the viewport changes (a phone view came out 1440 wide). Each
  screen is now recorded on its own and the parts are joined with ffmpeg, each fitted into the
  desktop frame. A 10.8 s three-screen check joined to 10.8 s.
- `agent-browser set device` knows iPhone 15, 16, 16 Pro, 17, iPad, iPad Pro, Pixel 9 and Galaxy
  S25 (others fail). "iPhone 16" is 393 x 852 at pixel ratio 3 with touch and an iPhone user
  agent; "iPad" is 820 x 1180 at ratio 2. The device applies from the next navigation.
- **While agent-browser records, clicks are lost at any pixel ratio above 1** (the click lands
  on the right element, but no submit or other effect follows). Desktop at ratio 2 fails too;
  every size at ratio 1 works. The first phone runs failed to sign in or add a task because of
  it. Phones and tablets now take the device (user agent), then `set viewport <w> <h> 1`, which
  also drops touch emulation. Recheck when agent-browser is updated.
- The password tool checked the page address and typed the password as two separate browser
  actions. When the model asked for "fill email, type password, click Sign in" in one turn, the
  click ran between them and sign-in failed. The password tool now holds the browser for both.

## Rovo on a real site (phase 4, 16 Dec 2026)

- Rovo is turned on per organisation in a scheduled rollout, and a Teamwork Collection trial does
  not bring it forward: our dev site's organisation allowed Rovo but its site had no Rovo, Studio
  or agents, before and after the trial. Atlassian's KB: "You can't manually enable Rovo or request
  activation outside the scheduled rollout."
- A Forge demo site has Rovo: `forge site provision` (Forge CLI 14.2.0 has it), then
  `forge install --demo-site --product jira -e development`. One per developer, 90 days. Ours is
  one-atlas-zfhl.atlassian.net, until 15 Mar 2027.
- There TestNinja appeared in Rovo's agent directory with our icon, description and conversation
  starters, and in every work item's **Agents** picker as the first recommended agent. No Studio
  "Work item" surface switch was needed for a Forge agent. Assigning work through the app's own
  system user (the earlier attempt on the dev site) does nothing.
- Picking TestNinja in the Agents picker on CLSD-7 sent SendMessage, then GetTask about every
  3 s until the run finished (about 2 minutes); Jira showed "Working" with our status message, then
  "Finished". The results comment was posted by the TestNinja app user and mentions the person.
- @TestNinja in a software project's comment works; in a service desk project's internal note the
  agent is not offered. "what failed?" got an answer at once (task completed, no run).
- Rovo chat with TestNinja (new chat from the agent directory) called the chat agent and rendered
  its Markdown, turning work item keys and preview links into smart links.
- A follow-up typed into the agent session panel of a mention whose task had already completed
  failed in Jira with "Something went wrong" without any request reaching the backend.

## Jira everywhere and Confluence (phases 5 and 7, 16 Dec 2026)

- One Forge app now covers Jira (required) and Confluence (optional) through `app.compatibility`;
  Forge CLI 14.2.0 accepts it. `forge install --upgrade` on Jira, then
  `forge install -p Confluence -s <site> -e development`. Jira and Confluence share one
  installation id.
- Confluence calls work with the system token from a Jira invocation too, at the Confluence
  `tenantApiBaseUrl` (`https://<site>/gateway/api/ex/confluence/<cloudId>`) found in the
  token's installation contexts. The community-reported 401 did not happen here.
- Confluence spaces come as `global`, `onboarding`, `collaboration`, `knowledge_base` and
  `personal`; listing only `type=global` hid the dev site's only team space.
- Forge custom fields are not in `/rest/api/3/field`, and the app token sees nothing in
  `/rest/api/3/field/search` (it needs admin rights). Writing works with the field key
  `<app id>__<ENVIRONMENT>__<module key>` in `POST /rest/api/3/app/field/value` (204).
  JQL `"TestNinja status" = Passed` and the property alias `testninjaGate = block` both work.
- Builds sent to `/rest/builds/0.1/bulk` with `associations` show in the development panel
  (`successfulBuildCount` 1 after a passing run).
- The byline's text comes from a content property (`contentPropertyKey`) the backend writes:
  "1 of 4 passed" with no Forge function. A fixed `viewportSize` on the byline cut its popup
  short; without it the popup fits its content.
- The context menu ("Check on the app") opens as a small popup in view mode, from the
  selection toolbar's ⋯ menu under Apps.
- A full loop on KAN-3: the run wrote the issue property, the build and the KAN report page;
  the tester's note ("clearing the search box with Backspace updates the list at once") was
  added to Testing notes, and a sentence checked from the report page passed on
  ninja-tasks.vercel.app.

## Android emulator and iOS simulator on Limrun, driven over MCP, recorded — passed (16 Dec 2026)

Script: `spikes/limrun_devices.py` (`discover`, `drive`, `act`, `cleanup`). Output in
`recordings/limrun/` (gitignored), including `side-by-side.mp4`.

- Provider: Limrun (Y Combinator). One organization API key in `LIM_API_KEY`; the trial is
  2,000 free minutes once, then $0.10/min iOS and $0.05/min Android. This whole check used
  about 10 device minutes.
- `limrun_api` (Python) creates, lists and deletes instances. It has no device control: taps,
  screenshots and recordings go through each instance's own MCP server (`status.mcpUrl`,
  `Authorization: Bearer <status.token>`), which an ADK agent can use as an MCP toolset. The
  API key never reaches the device side.
- Both devices were ready about 1 s after the create call (`wait=True`). Without a region they
  were placed in `eu-north1`; Cloud Run is in `us-east4`, so pass a US region from the runner.
- Tools: iOS has `ios-use`, `ios-app`, `ios-logs`, `ios-open-url`,
  `ios-screenshot-and-element-tree`; Android has `android-use`, `android-open-url`,
  `android-screenshot-and-element-tree`. `*-use` takes a list of actions, each with a `kind`
  (`tap`, `type`/`setText`, `scroll`/`scrollScreen`, `wait` in ms, `startRecording`,
  `stopRecording`, and more). Schemas are saved in `recordings/limrun/*-mcp-tools.json`.
- Screenshot and element tree come back in one call. iOS returns the accessibility tree, and
  Safari exposes web page fields in it (labels and generated ids such as `textfield-email`).
  Taps by generated id use `{"kind": "tap", "axUniqueId": ...}`; `selector.AXUniqueId` only
  matches a real accessibility identifier.
- Android returns UIAutomator XML. Chrome does not expose web page content in it, so web pages
  on Android are driven by screen coordinates; native apps are expected to expose their views.
  Opening the keyboard moves the page, so the agent must look again after every tap.
- Recording: `startRecording` / `stopRecording` actions. Without a URL, stop returns a
  download link on the instance (token in the link); with `presignedUrl` the device uploads the
  video itself, which suits a Cloud Storage signed upload link. Both runs gave 15 s H.264 MP4s
  (Android 360×808, iPhone 602×1310, about 1.3 MB each).
- Android Chrome showed a Gemini toolbar tip on first open; the agent has to dismiss pop-ups
  like it.
- Not tried yet: installing an app build (`initial_assets` at create, from Asset Storage or a
  signed URL), Expo Go, private tunnels to a preview backend, and an ADK agent run end to end.

## Gestures on Limrun, and the tool layer for mobile — partly checked (16 Dec 2026)

Scripts in the session scratchpad; screenshots `recordings/limrun/g*.jpg` and `h*.jpg`.

- iPhone through the instance's MCP server (`ios-use` raw touches): long press (`touchDown`,
  `wait` 1.2 s, `touchUp`) opened the home-screen icon menu; a two-finger spread (`x2`/`y2` on
  every touch step) zoomed a Safari page about 2×; a slow one-finger drag panned it. Moves need
  short `wait`s between them (16–30 ms); a burst of moves with no waits did nothing.
- iPhone extras: hardware buttons (`home`, `lock`, `side`), orientation, accessibility actions
  (`cancel` dismisses a sheet, a row's custom actions run swipe-to-delete without a touch).
- Android through MCP has only tap, text, keys, scroll and find. Raw touches (drag, long press,
  two-finger) exist on Limrun's Android device client (TypeScript SDK, `lim android perform`)
  and over the ADB tunnel, not over MCP.
- System alerts and first-run sheets (Maps asked for location, notifications and contacts)
  sit over the app and swallow gestures; the agent must clear them first.
- Tool layer candidate: `agent-device` (Callstack, MIT), the mobile counterpart of
  agent-browser: accessibility snapshots with `@e` refs and `--settle` diffs, `press`, `fill`,
  `longpress`, `swipe`, `gesture pan|fling|pinch|rotate|drag|path|tap` (two-finger on Android
  and iOS app sessions), `back`, `orientation`, alerts, `record`, app logs, network capture,
  and replayable `.ad` scripts. A Limrun plugin attaches it to an instance we create, with only
  that instance's URL and token (`LIM_IOS_INSTANCE_URL`/`_TOKEN`, plus
  `LIM_ANDROID_INSTANCE_ADB_URL` on Android), so the API key stays with the runner.
- agent-device 0.22.4 with `@agent-device/limrun` on a Limrun iPhone: `connect limrun`, then
  `open com.apple.mobilesafari <url>` (about 22 s the first time while it sets up its runner,
  then 1–3 s per command). The snapshot is a short `@eN [role] "label"` list. `gesture pinch 2.0`
  and `0.5`, `gesture pan`, `gesture fling` all worked first time with no timing tuning
  (`recordings/limrun/ad-*.png`); `record start/stop` saved a 31 s MP4. A ref used after the
  page moved was refused as expired and not sent, instead of tapping the wrong place.
- The daemon keeps the instance credentials it started with; restart it (`daemon stop`) when
  switching instances, or run one daemon per run. Android needs `adb` on the host (not on this
  Mac yet), so Android through agent-device is not checked.
- Appium (XCUITest fork for iOS, UiAutomator2 over the ADB tunnel) and Maestro also work on
  Limrun. They suit teams that already have suites, not the agent's own driving.


## The phone runner end to end, and the mobile feature — built (16 Dec 2026)

Spikes: `spikes/mobile_runner.py` (runner phone part without the backend),
`spikes/build_device_image.py` (Daytona image `testninja-devices-v1`: Node 22.21, agent-device
0.22.4 with `@agent-device/limrun`, adb, ffmpeg; a sandbox boots from it in about 3 s).

- The runner creates the devices over Limrun's REST API (`POST /v1/{android,ios}_instances?wait=true`)
  with `spec.model`, an `OSVersion` clue, `jurisdiction: us` and the build in `initialAssets`, so
  the app is installed and open when the device is ready (1 to 3 s). The Python SDK cannot set
  the model, so REST is used directly. The API key stays in the runner.
- agent-device runs in the sandbox with one daemon for both phones (every device's
  `LIM_*_INSTANCE_URL/TOKEN` in each command's environment, one `--session` per platform).
- Both phones run at the same time. API Demos on Android (drag a dot onto another: "Dropped!";
  long-press a name: "Sample action" menu) and Settings on iPhone: 4 of 4 passed, 142 s, 23 model
  calls, $0.18. A stale reference was refused ("Not dispatched") and the agent looked again.
- `record start/stop` gives one MP4 per phone; ffmpeg puts them side by side.
- `logs read` does not exist in 0.22.4: read `logs path` and tail the file.
- A 2019 demo APK with only 32-bit ARM code fails with `INSTALL_FAILED_NO_MATCHING_ABIS`; the run
  reports could_not_verify with that reason.
- Backend: `app_builds` table and `/report/build` (signed PUT to Cloud Storage, then complete);
  the backend reads the package name and version from the APK's binary manifest and the bundle
  id from the simulator app's Info.plist, and turns away `.aab`, `.ipa` and device builds with
  what to do instead. Tests: `tests/test_builds.py`, `tests/test_mobile.py`.
- Sample mobile app: `demo/mobile-app` (Expo SDK 58, React Native 0.88), with swipe to delete,
  pull to refresh and a long-press menu, built only from React Native's own components.
  CocoaPods under Homebrew Ruby 4.0 needs `LANG=en_US.UTF-8`.
- Our own app (`demo/mobile-app`, Release simulator build made locally with Xcode 27.1) on a
  Limrun iPhone, through `spikes/mobile_app_e2e.py` (build in Limrun asset storage): swipe to
  delete and pull to refresh (`scroll refresh`) passed. The long-press menu failed at first:
  the sample app wrapped its menu in a labelled Pressable, which hid Edit and Duplicate from
  the iOS accessibility tree. With `look_at_screen` (a Gemini vision call on a screenshot) and
  `tap_what_you_see` (the model gives the spot as fractions of the screen; agent-device's
  `screenshot` prints the size in tap units, e.g. 402x874), the agent saw the menu, tapped
  Duplicate, passed the criterion and named the accessibility gap: 8 model calls, $0.06.
  The sample app's menu is fixed since.
- On iPhone, `keyboard dismiss` is often refused; `keyboard enter` closes it. A ref from a
  settled diff must be used with its suffix (`@e8-s384843`).
- Cost: three gesture criteria with retries took 43 model calls ($0.57) without vision and
  repeated full snapshots; one criterion with vision took 8 calls ($0.06).

## Mobile pull request demo, deployed — passed (16 Dec 2026)

Backend 0.10.0 (revision 00035), runner with `LIM_API_KEY` from Secret Manager
(`testninja-limrun-api-key`), Forge app 7.0.0 upgraded on opensoftware, evidence bucket CORS
open for signed PUTs. Public sample repo AdithyaVardhanReddyM/ninja-tasks-mobile (Expo app from
`demo/mobile-app`, workflow builds the APK on Ubuntu and the simulator app on macOS in about
9.5 minutes and sends them with `.github/testninja-upload.sh`). The site key for the step was
created for opensoftware (hint `Nm5_`; GitHub secret TESTNINJA_KEY, copy in `.env`).

- KAN-5 (four criteria: swipe to delete, pull to refresh, long-press menu, Duplicate names the
  copy "<title> (copy)") and PR #1, where the iPhone names copies "Copy of …".
- The real builds were read correctly: APK 67 MB `com.ninjatasks.mobile` 1.0.0 (binary
  manifest parser), simulator app 17 MB.
- The first build to arrive (Android) started a run on Android alone: 4 of 4 passed, 149 s,
  $0.19. Fixed: a pull request now waits up to 25 minutes for every platform the repository
  sends (`APP_BUILD_WAIT_MINUTES`), "(iOS still building)".
- `/testninja re-run on both platforms` first answered with web-preview advice. Fixed: a
  re-run needs a preview only when there is no app build; preview notes are hidden for
  repositories that send builds.
- The two-phone run: 7 of 8 passed, the iPhone Duplicate check failed with "named 'Copy of Call
  the bank' instead of 'Call the bank (copy)'", 159 s, 39 model calls, $0.44, both recordings
  and the side-by-side video. The baseline on main's iPhone build passed, so the PR comment says
  "Failed, passes on `main`" and "1 failure is new in this pull request".
- Jira panel (Chrome, issue context): Needs work 7/8, Devices Android, iPhone, both build chips,
  "New in this pull request", the merge gate, and the phone recordings playing.
- Confluence report page: "7 of 8 passed on Android, iPhone", the failure titled "(iPhone)"
  and "in the iPhone build Ninja Tasks 1.0.0 (1)".
- An APK's display name is in compiled resources; TestNinja now takes it from the same app's
  other builds.

- Bitbucket Pipe image `us-docker.pkg.dev/testninjs/public/testninja-report:2` published
  (16 Dec 2026). The `public` Artifact Registry repository (multi-region us) did not exist, so
  version 1 had never been published; it was created with `allUsers` as reader. Built with Cloud
  Build (no local Docker needed). Checked: an anonymous registry token pulls the manifest (200),
  and a Cloud Build step running the image with a wrong key reported TestNinja's 401 reason
  and ended successfully, so a TestNinja problem never fails a team's pipeline.

## Model: DeepSeek V4.1 Flash instead of Gemini 4 Hydrogen (16 Dec 2026)

Artificial Analysis (16 Dec 2026): Gemini 4 Hydrogen 54 on the Intelligence Index and 76.1% on
AutomationBench (agentic SaaS workflows); DeepSeek V4.1 Flash 1214 41 and 73.4%; Kimi K3.1 Pro
47 and 73.3%; Qwen4 Max 43 and 72.6%; MiniMax-M4 47 and 70.6%; GLM-5.4 42 and 69.4%; Grok 4.7 35
and 65.6% at $12.43 per task; Gemini 3.8 Flash 31; DeepSeek V4 Pro 23 and text only.
OpenRouter: DeepSeek V4.1 Flash 1214 reads images, has tools, $0.30 / $1.20 per million tokens
(Gemini 4 Hydrogen $1.50 / $7.50).

- `TESTNINJA_MODEL` takes any OpenRouter id (default `deepseek/deepseek-v4.1-flash-1214`); a bare
  Gemini name still means Google's. Prices per model for the spending limit live in
  `agent.PRICES`. Requests ask OpenRouter for providers with `data_collection: deny`.
- Same checks on DeepSeek: TodoMVC web run passed, passed, failed (correct), 20 calls, $0.03.
  The sample app on a cloud iPhone, with its menu hidden from accessibility: 3 of 3 passed using
  `look_at_screen` and `tap_what_you_see` (DeepSeek's own vision), 15 calls, $0.03, 98 s; on
  Gemini the same three criteria took 43 calls and $0.57.


## QA.tech round (16 Dec 2026)

- agent-browser 0.45 streams the page over a WebSocket (`AGENT_BROWSER_STREAM_PORT`), bound to
  127.0.0.1 only, so Daytona's preview proxy answers 502 until something listens on 0.0.0.0. The
  stream also accepts mouse and keyboard input, so the relay (`relay.js`) is view-only by design:
  server-sent events and a latest-frame JPEG. Through a signed preview link
  (`sandbox.ports.signed_preview_link`, token in the host name, `*.daytonaproxy03.net`) browsers
  get the feed with no warning page and CORS open; the first frame arrives in about a second.
- Streaming and `record start` work at the same time on Chrome.
- `--engine firefox` works with Debian's firefox-esr: snapshots, refs, fill, press, network
  requests and console. Not on Firefox: `record` ("Chrome-only"), `vitals`, `set device`, launch
  flags (`--args`). Firefox still streams frames, so its recording is made from them.
- Microsoft Edge (Linux .deb) runs through `AGENT_BROWSER_EXECUTABLE_PATH`, with recording.
- `network requests --json` has no timings; `network har start --content text` (before the first
  page load) has timings, sizes and bodies; `network request <id>` returns one body.
- The first v2 image capture failed ("the sandbox snapshot could not be captured"); after cleaning
  apt caches and the older Chrome build it captured (2 s sandbox start).
- Forge: `permissions.external.frames` lets Custom UI frame the live page; `rovo:skill` takes a
  folder with SKILL.md whose `name` must equal the folder name; the linter warns that `app.rovo`
  becomes required for skills from 5 Jan 2027.
