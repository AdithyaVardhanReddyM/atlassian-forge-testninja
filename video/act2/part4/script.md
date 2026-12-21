# Act 2 · Part 4: Beyond the pull request (Movelark)

App: **Movelark**, a made-up studio-booking site (Vite + React on Vercel). Code is on Bitbucket (`testninja1/movelark-web`). Jira projects: MOVE (dev) and LARK (JSM "Movelark Support"). Confluence space: Movelark. Everything runs on the one-atlas site.

Voice: ElevenLabs "Mike", eleven_v4, one take (`audio/take-a.mp3`), cut into lines with pauses capped at 0.22 s and breaths turned down, at 1.2x. Music: afro-wave, bars 13.76–59.47 s looped on the bar line and ducked under the voice; the mix is levelled with one fixed gain, not loudnorm.

**v2 (tight, 3:48, was 5:22):** same footage and voice, with dead stretches sped up, holds shortened, a step tracker (Step 1–9) top left, and no end card. New app map take T8b (the rebuilt Flow canvas, Problems, the new Gaps tab with "TestNinja is writing a test for it"); in T4b and T14 the old canvas is swapped for the new one (`tools/patchmap.py` → T4p, T14p). The pause problem filed on camera is now MOVE-10. "For the retro," was cut from the report line. The quality report and dashboard were refilmed on 21 Dec (T16c, T17d) after the Pass rate card fix; those numbers are live, so the report, Confluence page and dashboard now all read 62%. Final file is played at 1.07x (`tools/speedup.py`), 3:33.

| # | Picture (take) | Callout / boxes | Narration |
|---|---|---|---|
| 0 | Chapter card | CONSUMER WEB APP · BITBUCKET · SERVICE DESK / Movelark | Movelark lets people book fitness classes at studios across the city, with one membership. Its code is on Bitbucket, its specs live in Confluence, and members write to a support desk in Jira Service Management. |
| 0b | Card: BEYOND THE PULL REQUEST | three rows, three mock cards | AI writes code faster than anyone can test it. So testing each pull request isn't enough. TestNinja also tests the whole app, and what real customers report. |
| 1 | T1: spec page → ••• → Apps → "Create a test suite with TestNinja" → dialog filled → Create and explore | Confluence page action; box on the menu item and the button | It starts from the spec. On the Confluence page, one action creates a test suite. Name it, point it at the app, and pick the test account. |
| 1a | T1: Open in Jira → Test suites → live exploring; T2 proposals in the log | It uses the app like a tester | TestNinja reads the spec, then uses the app like a tester would. You can watch it live, and every test it proposes is grouped by flow. |
| 1b | T3b: suite list → suite → kept tests by flow (scroll) | Kept tests, grouped by flow | You keep the tests you want. Grouped by flow, each marked with its latest result. *("Here, twenty-four tests" was cut from the take: the suite now holds 28.)* |
| 1c | T3b: "What exploring found", box on the gift-cards line | Spec vs app | Where the app and the spec disagree, it says so. The spec says gift cards come next quarter, but every page already links to them, and the link is a dead end. |
| 1d | T3b: click the suite run → 58/72, Desktop · Firefox · Edge | Every day: Chrome, Firefox and Edge | The suite runs every day, on Chrome, Firefox and Edge. Fifty-eight of seventy-two checks passed, and one failed. |
| 1e | T15: "Suite page in Confluence" → the page | The suite's own page | And the suite keeps its own page in Confluence, next to the spec, brought up to date after every run. |
| 2 | Card: EXPLORER AGENTS | rows + explorer chips, never-touch lines | Suites cover what the spec says. For the rest of the app, TestNinja sends explorer agents. |
| 2a | T4b: Explore the app → never touch → Launch 5 explorers → they start | Launch up to five explorers; box on Never touch | From the app map, you launch up to five explorers. Each one takes its own part of the app. And you tell them what never to touch, like payments, messages to real people, or the Change plan button. |
| 2b | T4b: Explorer 4 live on Membership, pause fails | Explorer 4 · live; box on the problem line | Here, explorer four is on the membership page. It tries to pause the membership, and the app shows an error. That goes straight onto the list of problems. |
| 2c | T4b counts → T8b: the new Flow canvas, then Interactions tested | 55 screens, 25 problems | When they finish, the app map shows every screen they reached, and how much of it your tests cover. |
| 3 | T8b: Problems: buttons with no name, pausing fails (500) → evidence → File a bug in MOVE → open problems 25 → 24 | Problems nobody ticketed | They also find problems nobody wrote a ticket for. Buttons a screen reader can't name. Pausing a membership answers five hundred. Each one comes with its evidence, and one click files it as a Jira bug. |
| 3a | T14: gift-cards problem → MOVE-9 | Jira · MOVE-9 | The same for a gift cards link that leads nowhere. |
| 4 | T8b: Settings on the canvas → Gaps tab → tick 4 → Write tests into "Booking and membership" → "TestNinja is writing a test for it" | Controls no test has touched | The map also knows what no test touches. On Settings, the reminder switches, the home studio and the language were never changed. Pick the gaps, and TestNinja writes tests for them. |
| 4a | T12: 4 proposed tests → Keep all → Run suite, Settings group | 4 new tests for the gaps | You review the new tests, keep them, and run just the Settings group. |
| 5 | T16: Report → Publish to Confluence → the page | Quality report | There's the quality report. Pass rate, new failures, flaky checks, accessibility issues, and why checks failed. One click publishes it to Confluence. |
| 5a | T17: dashboard "Movelark: quality" | TestNinja gadgets | And the same numbers sit on the team's Jira dashboard, as gadgets. |
| 6 | Card: REAL CUSTOMERS | four steps | TestNinja also listens to customers. |
| 6a | T5: queue → LARK-1 → Plan a reproduction → steps and checks | A customer's request | A member writes to support. She cancelled a class two days ahead, and her credit never came back. In the request, TestNinja turns her words into steps and checks. |
| 6b | T5: Reproduce → live | Reproducing what she did | Then it reproduces it on the live site, signed in as a test member. |
| 6c | T6b: 1 of 4 → the recording plays from the failure | Reproduced | Reproduced. One of four checks passed. The recording starts right at the failure. The app says it's less than twelve hours before class, and keeps her credit. |
| 6d | T6b: MOVE-7 description, recording link, acceptance criteria | Jira · MOVE-7 | The bug lands in the developers' backlog, with her steps, what happened, the recording, and her checks as acceptance criteria. |
| 6e | T7: create PR #1 (one-line fix) → TestNinja "Testing" comment | Bitbucket | A developer opens the fix on Bitbucket. TestNinja tests the pull request against her checks. |
| 6f | T9b: merged PR, 6 of 6 table, blast radius, Ready to merge card | 6 of 6 passed | Six of six passed. Her four checks, plus two suite tests it picked, because the change touches cancelling and credits. Then it's approved and merged. |
| 6g | T10: drafted reply → edited → sent | Drafted reply | Back on the request, TestNinja has drafted the reply. The agent edits it, and sends it. |
| 6h | T10: internal notes | Internal notes | Every step is on the request as an internal note. Reproduced, bug filed, fixed and tested, and who approved it. |
| 6i | T11: customer portal | Customer portal | And Maya sees the answer in the portal. |
| 6j | T13: LARK-2 not reproduced, drafted reply | Not reproduced | When TestNinja can't reproduce a report, it says so, and drafts a reply asking for what's missing. |
| 7 | Card: SET UP IN UNDER A MINUTE | the real pipeline step (curl to /report/deployment) | Setting it up takes under a minute. |
| 7a | T18: test accounts → Check my setup → previews → pipeline step | A test account / Check my setup / One pipeline step | Add a test account. Check my setup shows how each pull request will be reached. And one step in your pipeline tells TestNinja where each preview is. |

Dropped from the pitch: the Jira Automation rule (time), Safari (the run used Chrome, Firefox and Edge), "pictures" on explorer bugs (MOVE-8 and MOVE-9 have none), and "the language test fails" (the Settings run passed 4 of 6, 2 could not be verified, none failed).

Pipeline: `tools/lines.py` → `tools/overlays.py` → `tools/cut.py` → `tools/mix.py`; check with `tools/review.py`.
