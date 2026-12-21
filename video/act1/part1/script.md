# Act 1, Part 1: Stayloft (web, Bitbucket, Jira, Confluence)

Voice: ElevenLabs "Mike" (cBTYF7NiJbR8Bvmdeuse), eleven_v4: take-b (19 Dec) and take-d (20 Dec, the longer intro, ticket, live link, comment, Jira, countries and Confluence lines). Music: afro-wave, 20 bars from the groove looped on the bar line, low and ducked.

| # | Picture | Callout | Narration |
|---|---|---|---|
| 1 | Title card; feature chips pop in on their words | — | This is TestNinja, an AIQA agent that lives inside Jira, Bitbucket, and GitHub. Whenever a pull request opens, it tests the preview like a real user would, web and mobile, on every browser and device. It checks the APIs behind the page, runs AI checks for accessibility and visual changes, and tests from other countries in their language and currency. |
| 2 | Chapter card: Part 1 · Web · Stayloft | — | Meet Stayloft, a holiday rental site. |
| 3 | Jira board → open BOOK-142; boxes follow each criterion as it is named; then Show full description and scroll to Out of scope / Notes | Jira · BOOK-142 | Here's the ticket, book 142, flexible cancellation at checkout. Guests pay $45 more to cancel for free. Seven acceptance criteria spell out what done means. Two options at checkout, the price box, a readable deadline, the guests language and currency, and a quote API that must match the page. |
| 4 | Bitbucket: create the pull request | Bitbucket | A developer opens the pull request in Bitbucket. |
| 5 | PR comment “TestNinja: Testing” | Triggered automatically | That's the trigger. TestNinja reads the ticket's criteria, finds the preview deployed for this commit, and starts testing. No test scripts. |
| 6 | Click “Watch TestNinja test it live” in the comment → live run (not zoomed) | Pull request comment / Cloud sandbox | The comment links to the live run. Open it and you watch Test Ninja work in a real browser, in its own cloud sandbox, signed in as a test guest. |
| 7 | Live run: Flexible, back to Standard, total stays (not zoomed) | Bug found | It picks flexible cancellation, and the total goes up by $45. Then it switches back to standard. The $45 line disappears, but the total stays at $12 .90. |
| 8 | Finished PR comment, scrolled top to bottom (stitched, clean): table, blast radius, coverage, visual, accessibility, failure + screenshot | Pull request comment / Also in the comment | When the run ends, the comment fills in. A table of every criterion and its result. Four passed, two failed, one couldn't be checked. Then the blast radius of the change, how much of the app it covered, visual changes, accessibility, and each failure with its screenshot. |
| 9 | “2 failures are new” | New in this PR | Both failures are new in this pull request. |
| 10 | Merge dialog | Merge check | Its merge check hasn't passed, so Bitbucket warns anyone who tries to merge. |
| 11 | Click BOOK-142 in the comment → Jira → scroll down to the TestNinja panel | Report in Jira | The full report lands on the Jira ticket. Open it from the comment and scroll down to the Test Ninja panel. |
| 12 | Expected vs what happened | Per criterion | For each criterion, what was expected, and what actually happened. |
| 13 | Recording (not zoomed) | Recording | The recording jumps straight to the moment it broke. |
| 14 | Failure analysis | Failure analysis | Failure analysis traces the root cause from the run's own events. |
| 15 | API check | API checks | It calls the quote API too. The API returns $12 .45, while checkout charges $12 .90. |
| 16 | Code line | Names the line | And it points at the line. The total in pricing .js leaves out the cancellation fee. |
| 17 | Spec drift | Confluence spec | It flags sentences in the confluence spec that no longer match the app. |
| 18 | Visual changes | Visual changes | It compares every page with main, so visual changes stand out. |
| 19 | Accessibility | Accessibility | And it audits accessibility against WCAG 2 .2. |
| 20 | Comment: re-run on every browser | One comment | One comment reruns it on every browser and screen size. |
| 21 | Live tabs, every browser (not zoomed) | Real browsers | Chrome, Firefox, Edge, Safari on iPhone, a tablet, and a phone. |
| 22 | Safari result | Only on Safari | Only Safari breaks. The cancellation deadline reads invalid date. |
| 23 | Type “/testninja re-run from Germany and Japan”, post; TestNinja's reply | Run from anywhere | If your customers are all over the world, Test Ninja can run any test from another country on any deployment. One comment reruns it from Germany and Japan, real browsers in Frankfurt and Tokyo, in the local language and currency. |
| 24 | Germany and Japan live (not zoomed) | Localization | The listing shows euros and yen, but checkout still charges dollars |
| 25 | Comment links, Jira links | Connected | Everything stays linked. The ticket shows the pull request, the comment links back to Jira, and the report and the spec live in confluence. |
| 26 | Fix pushed (PR #2 take) | Fix pushed | The developer pushes a fix. |
| 27 | All clear | All clear | Test Ninja retests the new commit on its own, and every check passes. |
| 28 | Approve in Jira | Approval | A reviewer approves the tested commit right in Jira. |
| 29 | Merge | Merged | The merge check turns green, and the pull request merges, |
| 30 | Confluence test report, scrolled slowly: summary, results (BOOK-142 PASSED), failures, sign-off | Confluence | And the Confluence report updates itself. One page for the whole epic. With a summary, every work items result in checks, any failures, and a sign off log of who approved what. |
| 31 | End card | AI QA for every pull request | From ticket to merge, every step was tested, and nobody wrote a single test. |
