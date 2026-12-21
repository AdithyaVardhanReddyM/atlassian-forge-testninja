# TestNinja demo video and write-up plan

## What the 2025 winners did

| Project | Prize | Length | Format | Story device |
|---|---|---|---|---|
| Secure Notes for Jira | 1st | 2:07 | Illustrated persona intro, then a narrated walkthrough of the real app in a browser frame, then a three-point summary | "Meet Alex, a DevOps engineer" sharing AWS keys |
| FleetOps | 1st + Best Rovo | 4:58 | Live-action skit (a driver with a flat tire), green screen, burned-in captions, "without FleetOps vs with" | One incident from photo to fix |
| Frank | 1st + Best Rovo | 11:55 | Recorded team video call, conversational demo and Q&A | HR interviews, one new hire's onboarding |
| YardMaster | 2nd + Best Rovo | 5:09 | Narrated explainer slides cut with screen recordings | Follows one truck, YRD-101, gate to exit; "Jira as air-traffic control" |
| Sherlock Sync | 2nd | 5:45 | Plain screen recording: problem, architecture diagram, live Bitbucket merge, Confluence page updates | Code and docs disagree, then they match |
| Sidekick4All | 2nd + Best Rovo | 4:53 | Founder on camera over slides, then live demo | "Work is planned in Jira, but it happens in calendars" |

What they share:
- The problem comes first, in one sentence anyone gets, then **one concrete item followed end to end** (a truck, a note, an incident, a merge).
- The app is shown working **inside real Atlassian screens**, not described on slides.
- Every Best Rovo winner ends on Rovo answering a real question with the app's data.
- Polish varied a lot (Frank was a raw call recording). Clarity and product depth mattered more than effects.
- Write-ups use the standard Devpost sections, bullet feature lists, name the Forge modules, give specific challenges with how they were solved, and include **setup steps for judges** (FleetOps' install guide, Frank's "Onboarding experience (please read)" with a Loom). Sidekick4All links its Marketplace listing, Secure Notes its GitHub repo.

## Rules that bind us (Codegeist 2026)

- Video under 5 minutes; judges may stop at 5:00. Public on YouTube.
- No third-party trademarks or copyrighted music without permission: royalty-free music only, no outside logos as decoration. Brand marks that appear because the product shows them (browser and device pickers) are part of the app. The thumbnail uses Chrome, Apple, Android, Figma and GitHub marks; the rule names the video, but I can swap them for plain icons if you want no risk.
- Five equally weighted criteria: **Technological implementation** ("not just a shallow wrapper or a single hardcoded demo path"), **Design**, **Potential impact** (real problem, real audience), **Innovation**, **Presentation** (end to end; what problem, who for, why it matters; easy to follow).

## Our video: about 4:30, one ticket end to end, then depth

Cast: **Sam**, a developer, and **Riley**, who reviews (a product manager here, but anyone can approve). One ticket, KAN-3 (search), followed from pull request to merge. Narrated voiceover, real product footage, brand title cards in the thumbnail's style, burned-in captions, quiet royalty-free music.

| # | Time | On screen | Voiceover | Check before filming |
|---|---|---|---|---|
| 1 | 0:00–0:25 | Bitbucket PR approved and merged; KAN-3 moves to Done; a customer reply: searching "milk" doesn't find "Milk" | A pull request gets approved because the code looks right. The ticket moves to Done. Nobody actually opened the app and tried it. A day later, a customer finds the bug. | Seeded case bug still reproducible on the old commit |
| 2 | 0:25–0:40 | Title card: TestNinja, "AI QA for every pull request" | TestNinja is AI QA for every pull request. It tests each change on its live preview against the Jira ticket's acceptance criteria, and the merge waits until someone approves. Anyone on the team can review. | |
| 3 | 0:40–1:05 | KAN-3 with its acceptance criteria; Sam opens a PR with KAN-3 in the branch; the Bitbucket PR card and Jira panel show a run starting | Here's KAN-3: search should find tasks whatever the capitals. Sam opens a pull request in Bitbucket. TestNinja finds the preview, reads the ticket, and starts testing on its own. | Auto-trigger on PR open; PR card shows the running state |
| 4 | 1:05–1:30 | Live view: the agent typing in a real browser, steps ticking off, logs | It works like a careful tester: it opens the app in a real browser, signs in with the test account and tries each criterion, recording every step. | Live view and logs on a fresh run |
| 5 | 1:30–2:00 | Jira panel: criteria Passed and Failed, the failed step's recording and screenshot, the failure analysis; Bitbucket merge check blocked; PR comment | Results land on the Jira ticket, one line per criterion. One failed: searching "milk" misses "Milk". There's a recording of the moment it broke and a plain explanation of why. In Bitbucket, the merge check stays blocked. | Failure analysis text reads well |
| 6 | 2:00–2:25 | Fix pushed; new run; all Passed; Riley approves in Jira; merge check turns green; merge | Sam pushes a fix. TestNinja tests the new commit and everything passes. Riley watches the recording, approves from Jira, and the merge check turns green. Approval belongs to this exact commit: a new push needs a new look. | Stale approval shows on a new push |
| 7 | 2:25–2:40 | Confluence report page under "TestNinja test reports"; the Testing guide page | Every run writes a report page in Confluence, and TestNinja reads your Confluence testing guide back: test accounts, key flows, what to skip. | |
| 8 | 2:40–3:35 | Fast montage, about 6 s each with a caption: iPhone and Android runs; API checks; accessibility audit; visual changes and design against Figma; other browsers, screen sizes and countries; app map from explorer agents and the coverage map; test suites from product docs; Activity tab, JQL and Slack or Teams alerts; GitHub | And it goes well beyond one browser. The same flow runs on real iPhone and Android devices. It checks APIs, audits accessibility, spots visual changes and compares screens with your Figma designs. Explorer agents map your whole app and show what's covered and what isn't. Turn product docs into test suites, search runs with JQL, and get alerts in Slack or Teams, on Bitbucket or GitHub. | Figma token is still waiting on you; drop "Figma" if it isn't set up |
| 9 | 3:35–4:05 | @mention TestNinja on a work item; Rovo chat: "What failed on KAN-3?"; a coding agent checking its fix over MCP | TestNinja is also a Rovo agent. Mention it on a work item, or ask Rovo chat what broke and why. Coding agents can use it too, to check their own fixes before a person looks. | Film Rovo on the demo site (one-atlas), where Rovo works |
| 10 | 4:05–4:20 | Simple diagram: Forge app in Jira, Confluence and Bitbucket, connected to the testing service, cloud browsers and phones | Under the hood: a Forge app across Jira, Confluence and Bitbucket, connected to a testing service that runs real browsers and phones in the cloud. | |
| 11 | 4:20–4:35 | Three-line recap, logo, tagline, install link | Test every change. See the proof. Merge with confidence. TestNinja. | |

About 450 words of voiceover, roughly 3 minutes of speech, which leaves room for the screens to breathe.

Note: the thumbnail's results card says "KAN-3 Add a task with a priority". I'll change it to match whichever ticket we film.

## Write-up outline (Devpost)

1. **Inspiration**: the "approved because the code looked right" problem, who feels it (small teams without QA, reviewers who can't run every branch).
2. **What it does**, grouped by where people see it: Jira (issue panel, Activity tab, lozenge, JQL, project page), Bitbucket and GitHub (PR card, merge check, PR comment), Confluence (report pages, testing guide, macro), Rovo (agent, chat), plus platforms (web, iPhone, Android, API) and checks (acceptance criteria, accessibility, visual changes, design, coverage).
3. **How we built it**: Forge modules used, the testing service (Cloud Run, Google ADK agent), cloud browsers (Daytona) and phones (Limrun), Neon.
4. **Challenges**: real ones, such as finding every PR's preview on any hosting, lost clicks while recording at high pixel ratios, Rovo rollout gating, and Postgres locks behind a connection pooler.
5. **Accomplishments**, **What we learned**, **What's next**.
6. **For judges (please read)**: install link, the sample project and test account, and a five-minute path to try.
7. Gallery: 8–12 images (thumbnail, Jira panel, Bitbucket card, Confluence report, phones, coverage map, Rovo).

## How we make it

- **You record** the product clips from this shot list on opensoftware (my built-in browser can't open that site), or I drive your Chrome while you screen-record.
- **I build** the title cards, diagram, captions and voiceover, add music, and edit the whole thing together with ffmpeg into a 1080p file ready for YouTube.
