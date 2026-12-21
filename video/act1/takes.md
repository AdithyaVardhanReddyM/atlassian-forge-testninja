# Act 1 takes (screen recordings of the real apps)

How a take is made:
- Chrome is in full screen (View > Enter Full Screen, toolbar hidden). Claude drives the tab through the Claude in Chrome
  extension and records the whole screen with `tools/rec.sh start|stop <name>` (ffmpeg, avfoundation screen 4, no system
  cursor).
- `tools/process.py raw/<take>.mp4 cuts/<take>.mp4 [start end]` crops the page area to 1920x1080. It finds when Chrome's
  "started debugging this browser" bar is showing and crops below it, trims the extension's 4 px orange frame and covers
  its "Claude is working here" badge with the top bar stretched sideways.
- A drawn cursor (`tools/cursor.js`, injected per page) moves to each click target before the click and rings on click.
- While a take records, the Mac shows Chrome in front; don't use the Mac.

| Take | Beat | Where | What happens |
|---|---|---|---|
| T1 | A1 | Jira BOOK-142, then Bitbucket stayloft-web | Show the ticket and its criteria. Create a pull request from `feature/BOOK-142-flexible-cancellation`. The TestNinja card in the PR starts by itself. (PR #1 is declined first, so this is a real first open.) |
| T2 | A2 | BOOK-142 > TestNinja panel > Live view | The agent signs in as Riley, books Pine Hollow Cabin for 3 nights, picks Flexible, switches back to Standard. |
| T3 | A3 | PR comment, then panel | Type `/testninja re-run on every browser and every screen size`; later the per-browser results (Safari: "Invalid Date"). |
| T4 | A4 | PR comment, then panel | `/testninja re-run from Germany and Japan`; the localization findings (dollars and US dates). |
| T5 | A5 | Panel | Accessibility (calendar arrows have no name), visual change (price box), API check ($1,245 vs $1,290). |
| T6 | A6 | Panel | Criterion 3 failed ("still pay the $45"); the recording jumps to that moment; failure analysis names the line. |
| T7 | A7 | Bitbucket PR, then panel | Merge check failed and the PR comment's summary. The fix commit arrives; TestNinja re-tests on every browser and passes; the old approval is outdated. |
| T8 | A8 | Panel, Bitbucket, Confluence | Approve the new commit; Bitbucket check goes green; merge; the Confluence report page; the inline comment on the spec sentence. |
| T9 | B1-B4 | GitHub brindlepay PR #1, PAY-88, PAY-86 | Builds on the Checks tab; phones side by side; Android $42.99 and the hidden Request button, new in this PR; AI checks on Ask Penny; the required check blocks the merge. |
| T10 | C1-C3 | one-atlas Jira and Rovo | Assign PAY-86 to TestNinja; "@TestNinja why did PAY-88 fail?"; Rovo chat "Is the Winter release ready?". |
| T11 | Release | Board, filter, dashboard, checklist, approvals log | Quick pans. |
