# Act 1: "Same week. With TestNinja." (approved by the user, 19 Dec 2026)

This comes after the cold open (`video/cold-open/`, about 38 s). It uses two fresh fictional companies, both Bitbucket and GitHub, and a full Rovo section. About 2:00 in total.

## Stayloft: holiday-rental booking site (web, Bitbucket)
Inspired by KaneAI's holiday-rental story and Thunders' and Spur's checkout examples. The name was checked: no brand uses it.

| # | On screen | Features | Narrator |
|---|---|---|---|
| A1 | Jira BOOK-142 "Flexible cancellation at checkout" with acceptance criteria. A coding agent opens a Bitbucket PR, and the TestNinja card in the PR sidebar starts by itself. | Starts on PR open, finds the preview, reads the ticket | "Stayloft adds flexible cancellation. The moment the pull request opens, TestNinja reads the ticket and starts testing." |
| A2 | Live view: the agent books a cabin for 3 nights, picks Flexible (+$45), then switches back to Standard. | Live view, logs | "It books a stay like a real guest, on the PR's live preview." |
| A3 | A grid of Chrome, Firefox, Edge, Safari on iPhone and an iPad-size screen. Only Safari shows "Free cancellation until Invalid Date" (`new Date("2026-12-24 14:00")` is invalid in Safari). | Other browsers, screen sizes | "Every browser and screen size. Only Safari breaks the cancellation date." |
| A4 | The same booking run from Germany and Japan: prices still in dollars and dates in US format, caught by the localization review. | Runs from other countries | "From Germany, the price is still in dollars." |
| A5 | Quick beats: calendar arrows with no accessible name (WCAG 2.2, new in this PR), a layout shift in the price box (visual changes), and the quote API saying $1,245 while the page says $1,290. | Accessibility, visual changes, API checks | "It also audits accessibility, spots visual changes and checks the API behind the page." |
| A6 | The Jira panel: the main bug fails ("Switch back to Standard and you still pay the $45"). The recording jumps to that moment, and the failure analysis names the line. | Results in Jira, recording, failure analysis | "Results land on the ticket, with the moment it broke and why." |
| A7 | Bitbucket: the merge check blocks and the PR comment has a summary. The coding agent reads the failure over MCP and pushes a fix. TestNinja re-tests every browser green; the old approval is marked outdated. | Merge check, coding-agent loop, approval per commit | "The merge stays blocked until a fix passes." |
| A8 | Riley approves the new commit and Bitbucket goes green. In Confluence, the test report page appears, and the booking spec gets an inline comment on a sentence that's no longer true. | Approval, Confluence report, spec drift | "Riley approves, the merge goes green, and the report lands in Confluence." |

## Brindlepay: money app (iPhone and Android, GitHub)
Inspired by Revyl's expense-app story and Spur's AI-feature tests. Checked: no brand uses the name.

| # | On screen | Features | Narrator |
|---|---|---|---|
| B1 | GitHub PR for PAY-88 "Split a bill". The GitHub Action uploads the iPhone and Android builds; TestNinja runs on a real iPhone and a real Android phone side by side. | Build upload, real phones, side by side | "Brindlepay ships on GitHub. Each build goes straight to a real iPhone and a real Android phone." |
| B2 | Splitting $43.00 three ways: the iPhone adds up to $43.00, Android loses a cent ($42.99). Android also hides the Request button under the keyboard. Both are marked new in this PR versus main's build. | Platform differences, new-versus-existing failures | "Same app, two answers. Android loses a cent." |
| B3 | AI checks on the "Ask Penny" support assistant: a Spanish question gets an English answer, and a trick prompt makes it read out an internal note. | AI feature tests, personas, prompt-injection attempts | "It even tests the AI assistant. Two rules broken." |
| B4 | The GitHub check fails and the required check blocks the merge. The same results show on Jira PAY-88. | GitHub check, Jira | "Same proof and same gate, on GitHub." |

## Rovo (about 20 s, on the Rovo demo site one-atlas; Rovo doesn't work on opensoftware)
| # | On screen | Narrator |
|---|---|---|
| C1 | A work item is assigned to the TestNinja agent from Jira's Agents picker, and its results comment arrives. | "TestNinja is a Rovo agent too. Assign it a ticket, and it tests it." |
| C2 | "@TestNinja why did PAY-88 fail?" gets a plain answer with the recording link. | "Ask it what failed and why." |
| C3 | Rovo chat: "Is the Summer release ready?" returns a pass-rate chart, the failing items and follow-ups like "Has this failed before?". | "Or ask Rovo if the release is ready." |

## Release view (about 10 s)
Board cards with TestNinja badges, a JQL filter, a pass-rate dashboard gadget, a Confluence release checklist with live results (the TestNinja macro), and the approvals log.
