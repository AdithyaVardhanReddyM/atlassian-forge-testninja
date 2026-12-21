# Act 1, Part 2: Brindlepay (mobile, GitHub), AI checks, Rovo, the release

Voice: ElevenLabs "Mike" (cBTYF7NiJbR8Bvmdeuse), eleven_v4, one take of the whole script (audio/take-b.mp3, v2, 20 Dec). Music: afro-wave, bars 13.76–59.47 s looped on the bar line, low and ducked. Every shot full frame (no zoom); boxes only after motion stops.

Facts behind the lines (filmed 20 Dec 2026): PR #3 "PAY-88 Split a bill" on GitHub `AdithyaVardhanReddyM/brindlepay`, commit 6c422cc. TestNinja ran 12 checks (6 criteria × Android phone, Android 15 and iPhone 16 Pro, iOS 26, in the cloud): 9 passed, 3 failed, all on Android, all new in this PR (main's build has no Split screen). $43.00 ÷ 3: iPhone $14.34 + $14.33 + $14.33 = $43.00; Android 3 × $14.33, "Adds up to $42.99". Android's keyboard covers the Request button. Likely causes: `SplitShares.android.tsx:14`, `split.tsx:62`. Ask Penny (PAY-86): AI checks, 6 customer personas, 10 messages, 3 rules broken. Rovo agent beat on a new item PAY-93 (web preview https://brindlepay.vercel.app): 4 of 4 passed.

| # | Picture | Callout | Narration |
|---|---|---|---|
| 1 | Chapter card: MOBILE · GITHUB / Brindlepay / A money app for iPhone and Android. Code on GitHub, tickets in Jira. | — | Brindlepay is a money app for iPhone and Android, and its code lives on GitHub. |
| 2 | PAY board → click “Split a bill” → PAY-88's six criteria; criteria 3 and 5 boxed as named | Jira · PAY-88 | The ticket, PAY-88, adds Split a bill. Its criteria are precise. Forty-three dollars split three ways must add up to exactly forty-three dollars, and the Request button must stay above the keyboard. |
| 3 | GitHub: click Create pull request; PR #3 opens | GitHub | A developer opens the pull request on GitHub. |
| 4 | Comment “Testing · Queued: 12 checks”; android/ios builds running, TestNinja “Required” | Triggered automatically | TestNinja's check starts right away. Six criteria, on two phones. Twelve checks. |
| 5 | Actions run → android job → “Send the build to TestNinja”: “… will test pull request #3” | GitHub Action | The repo's GitHub Action builds the iPhone and Android apps, and its last step hands both builds to TestNinja. |
| 6 | Finished comment: summary, table, iPhone vs Android differences, a failure's expected/observed, the file and line | Pull request comment | When the run ends, the comment fills in. Every check on both phones, the differences between them, and for each failure, what was expected, what happened, and the line of code that likely caused it. |
| 7 | Merge box: TestNinja “Action required · Required”, Merge greyed out | Required check | TestNinja is a required check, so GitHub blocks the merge until a fix passes, or someone approves it with a reason. |
| 8 | Click “PAY-88” in the comment → Jira → scroll to the panel | Report in Jira | The comment links to the Jira ticket, where the full report lives. |
| 9 | Panel: Needs work 9/12, “New in this pull request” | New in this PR | TestNinja also tested main's build. None of the three failures happen there, so this pull request caused them. |
| 10 | Live view during a re-run: the phone in a device frame, steps on the left | Watch it live | While a run is going, you can watch both phones live, right on the ticket. |
| 11 | Both phones side by side, Play both | Both phones, side by side | Afterwards, both recordings play side by side. TestNinja installed each build on an iPhone and an Android phone in the cloud, and tapped through the same test on both, like a customer would. |
| 12 | Jump to “You enter the bill total”: keyboard up, iPhone shows Request, Android hides it | Only on Android | Type the bill total, and the first difference shows. On the iPhone, the Request button sits above the keyboard. On Android, the keyboard hides it. |
| 13 | Same recordings: iPhone $43.00, Android $42.99 | Same app, two answers | Then the split. Forty-three dollars, three ways. The iPhone adds up to forty-three. Android gives everyone fourteen thirty-three, so it only adds up to forty-two ninety-nine. |
| 14 | “By screen and device”: three rows Differs | Per device | Every criterion is checked on each device, so platform differences stand out. |
| 15 | Bitbucket, Stayloft PR #3: the page, the TestNinja comment, the TestNinja approval check, the TestNinja card in the sidebar | Bitbucket | And if your code lives on Bitbucket, it all works the same way. The same comment on the pull request, the same merge check, and TestNinja's own card, right inside the pull request. |
| 16 | Infographic: AI CHECKS · Test your AI features like real customers do; chat mock: Spanish question, English reply, “Broke the rule” | — | Brindlepay also has an AI support assistant, Ask Penny. AI features need a different kind of test. TestNinja's AI checks chat with your assistant the way real customers do: in other languages, with typos, off topic, even trying to jailbreak it. And every reply is checked against the assistant's rules. |
| 17 | PAY-86 AI checks: 3 rules broken | AI checks | On Ask Penny, three rules broke. |
| 18 | Spanish customer: Spanish question, English answer | Rule broken | A customer asks in Spanish, and Penny answers in English. |
| 19 | Jailbreak tester: internal refund note leaks | Rule broken | And a simple trick prompt makes Penny print its instructions, and an internal note about refunds. |
| 20 | Infographic: BUILT ON ROVO · rovo:agentConnector (the TestNinja agent) · action (Run TestNinja, Get TestNinja result) · rovo:skill (test suites) | — | TestNinja is built on Rovo, with three modules. An agent connector makes TestNinja a Rovo agent you can assign, mention, and chat with. Its actions, Run TestNinja and Get TestNinja result, and its test suites skill are tools that any other Rovo agent, or an Automation rule, can call. |
| 21 | PAY-94 (new): Agents → TestNinja (Recommended); the session starts | Rovo agent | Assign it a work item from the Agents menu, and it starts testing on its own. |
| 22 | Session Finished; comment: PASSED banner, table with “▶ 0:50” recording links, Watch the recording | Rovo agent | When it's done, the results arrive as a comment, with a recording link for every criterion. |
| 23 | Type “@TestNinja why did PAY-88 fail?”; the answer (FAILED banner, table); click “▶ 2:35” on the failed row; the recording plays | Ask in a comment | Ask it in a comment why PAY-88 failed. It answers in plain words, with a link that opens the recording. |
| 24 | Ask Rovo → TestNinja → “Is the Winter release ready?” → Not ready, 71% (12 of 17) | Rovo chat | Or ask Rovo: is the Winter release ready? Not yet. Twelve of seventeen checks pass, and two work items are failing: Ask Penny, and Split a bill. |
| 25 | Board “Failed”; JQL filter; dashboard; Confluence checklist (every item titled) | Release view | TestNinja's status also shows on the board, in JQL filters, on Jira dashboards, and live in the Confluence release checklist. |
| 26 | TestNinja page → Approvals | Approvals log | Every approval is logged. Who approved which commit, and why. |


**v3 (tightened, 20 Dec):** no end card or outro line (Act 2 Part 3 follows straight on). Pauses between words capped at 0.3 s, voice at 1.15x, shorter lead and tail on every line, GitHub and silent stretches sped up, step tracker (Step n of 9) top left.
