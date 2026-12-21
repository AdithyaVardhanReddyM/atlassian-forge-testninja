# Act 2 plan: Parts 3 and 4

Act 1 (Parts 1 and 2) showed the pull request loop. Act 2 shows every remaining strong feature in two parts, each with a fresh company chosen because it fits those features. There is no length cap: realistic examples, real flows on real Atlassian sites, and the problem we solve made bigger.

The point both parts keep making: AI writes code and opens PRs faster than anyone can test them. TestNinja tests before the PR (criteria, specs), around it (people, coding agents, workflow), and after it (the whole app, real customers).

Feature status comes from `feature-map.md`. "Deployed" features must be checked live before filming; if one doesn't work, fix it or drop it and say so.

## Part 3 · Before and around the pull request

**Company:** a fresh B2B web app on **GitHub** (Act 1 showed web on Bitbucket). The suggestion is invoicing software for small agencies, with plans, clients, recurring invoices and VAT. The session picks the name and checks it has no brand results. It has its own Jira project with a board and sprint, and its own Confluence space (spec, testing guide, test report).

Beats, in story order:
1. **No criteria yet.** The PM writes a one-line story ("Recurring invoices") that links a Confluence spec. A developer opens the PR. TestNinja drafts acceptance criteria from the spec and asks the PM in a Jira comment, mentioning them. The PM replies "yes", the criteria are written into the description, and the run starts. (Live: KAN-9)
2. **Reads Confluence first.** The testing guide says which workspace to use and "never press Delete workspace", and the run follows it. A line in the report page's Known issues gets reported as known, not failed. (Live)
3. **Needs a sign-in.** A check hits a sign-in with no saved account. TestNinja posts the single-use secure link, the account is saved there, and it re-tests. (Live)
4. **Status trigger.** Dragging a card to "Ready for QA" starts a run, and nobody presses Run. (Live)
5. **Checks by hand.** A criterion like "the invoice email arrives with the PDF [by hand]" waits on the PM's **For you** page. The PM clicks "It works", and it counts toward approval. (Live: KAN-10)
6. **A failure, worked through:** logs (the `500` from the API beside the failed check), "Seen before" (failed the same way earlier; the PR that fixed it and its files), and a one-click Jira bug with steps and a screenshot. (Live)
7. **The coding agent closes the loop over MCP.** In a plain terminal (no product logos or names), a coding agent calls `run_tests` and `get_failures`, fixes the code, pushes, and re-tests until it passes, before any human reviews. (Live)
8. **Workflow.** Dragging the unapproved story to Done is refused with TestNinja's reason. After approval it moves. The work item's TestNinja Activity tab shows the whole history by commit, and the lozenge shows status on every card. (Validator: deployed, check first)
9. **Check a sentence on the app.** In the Confluence spec, the PM selects a sentence like "The Free plan allows 3 clients" and picks "Check on the app with TestNinja". It's tested on the live app with a screenshot, and no work item is needed. The spec shows a byline like "3 of 4 passed". (Live)

## Part 4 · Beyond the pull request: the whole app and real customers (next, after Part 3)

**Company:** a fresh consumer web app with real customers and a service desk (for example a booking or subscription service). It uses Jira Service Management, so it's filmed on one-atlas.

1. **Test suite from a spec:** a Confluence PRD becomes proposed tests grouped by flow, which you review and accept. The suite gets its own Confluence page and runs nightly on three browsers. Optionally, an Automation rule runs it when a release is created (deployed, check first).
2. **Explorer agents and the app map:** five explorers with strategies and "never touch" rules spread across the app, and the map builds itself screen by screen.
3. **Problems nobody ticketed,** each filed as a Jira bug with its picture.
4. **Coverage map:** "Settings: 2 of 5 controls tested". Pick the gaps, and they become new tests.
5. **Quality report** published to Confluence; dashboard gadgets.
6. **Customer loop (JSM):** a customer's request is reproduced on the live site, with the recording as an internal note. The bug is filed in the dev project with its checks as criteria. The fix PR is tested, approved and merged. Then the support agent sends the drafted "Fixed" reply. Also a short "not reproduced" beat.
7. **Close:** setup in under a minute (Check my setup, the two-line CI step, test accounts), then the end card.

Left out: Design against Figma (blocked until the user gives a Figma token and frame).
