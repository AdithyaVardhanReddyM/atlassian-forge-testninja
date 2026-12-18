# Ideas from the Codegeist 2025 winners

Watched and listened to all six winning videos and read their Devpost pages (18 Dec 2026), then checked each idea against what TestNinja already does. The demo-video lessons are already in `docs/submission/demo-video-plan.md`; this page is about features, flows and UI.

## What the six do well

| App | Prize | The good part |
|---|---|---|
| FleetOps | 1st + Best Rovo | The driver never opens Jira: photos by email become a JSM request. The app reads the photo, fills the request, links the vehicle in Assets, and **asks the reporter by itself when the plate is missing**, then finishes once they reply. Its analysis sits in the description, labelled "by FleetOps app"; next steps go in an internal note. Rovo answers with charts and offers three follow-up questions. |
| Frank | 1st + Best Rovo | "Lean on what Atlassian already has": employees are work items, onboarding is a **Confluence template the team already owns, created by a Jira Automation rule on a status change**, and the page's task list shows as a progress bar back in Jira. Home page opens with "Let's take care of your people today" and Rovo docked beside it. Rovo answers are **personal** (your manager, your role) plus company pages. Setup creates the project, the space and sample people for you. |
| Secure Notes | 1st | Small and complete. One-time secrets with expiry, a clear "shown once" warning, a toast that says what to do next ("send it over Slack"), and an **audit history by me, by work item, by project and per user for admins, with CSV export**, without ever showing the secret. |
| YardMaster | 2nd + Best Rovo | Follows one truck end to end. **QR codes** link the physical truck to its work item. A Confluence log page is created at a workflow stage. For a blocked dock, **Rovo searches past JSM incidents and offers the fix that worked before**. Five products, each with one clear job. |
| Sherlock Sync | 2nd | When code merges, the Confluence page for that service is updated (only the changed sections, with sequence diagrams), and Slack says whether it worked or why it failed. Set up from the Bitbucket repository settings. |
| Sidekick4All | 2nd + Best Rovo | Drag a work item onto the calendar and a focus block appears in Google or Outlook, linked back to the work item with a link history; time is logged for you. Welcome screen: connect Google, connect Microsoft, or "continue with time tracking only". Live on the Marketplace, "takes about 2 minutes". |

What they share: each puts its output in Jira's own places (description, internal notes, fields, Assets, Confluence pages) rather than only its own panel; each uses more than one Atlassian product, with a clear job for each; the Rovo winners end on Rovo answering a real question from the app's data; setup is automatic or two minutes.

## What to take into TestNinja

Built on 18 Dec 2026, all but 8 (the user's pick); see "The winners round" in `docs/testninja-build-plan.md` for the code and what was checked live.

Ordered by how much it adds for teams and judges. Sizes are rough.

1. **Ask for what's missing, then carry on** (FleetOps asking for the plate; Secure Notes for passing secrets). Today a work item without acceptance criteria just stops the run ("has no acceptance criteria to test"), and "Could not verify" for a missing role or test data waits for someone to notice. Instead TestNinja comments on the work item (or pull request) and mentions the right person with one specific question: for missing criteria it proposes a draft list to confirm or edit; for a missing sign-in it links a one-time form (never credentials in a comment); for an unclear criterion it asks which of two readings is meant. When the answer arrives, the run continues by itself. *Medium.*

2. **Customer bugs from Jira Service Management** (FleetOps and YardMaster both made JSM part of the story). On a JSM request, "Reproduce with TestNinja" tries the customer's steps on production or staging, attaches the recording, and creates or links the development bug with the steps. When the fix's pull request passes, is approved and merges, TestNinja adds an internal note to the request (pull request, recording) and drafts the reply to the customer for the agent to send. Support, development and testing joined in one loop. *Medium.* Needs JSM on the judge's site; the sample project could add a small service project.

3. **Spec pages that no longer match the app** (Sherlock Sync's out-of-date docs). When a criterion taken from a Confluence spec page fails as an intended change, or the app does something other than a sentence on that page, TestNinja leaves an inline comment on that sentence with the screenshot: "The app now shows X (pull request #12, merged 18 Dec). Update this line?" *Small to medium.*

4. **Checks for a person** (Frank's checklist from a Confluence template, progress back in Jira). Some checks a browser cannot do: the email arrived, the payment shows in Stripe, it works on the real device in the warehouse. Mark a criterion "check by hand" (or hand over a "Could not verify" one) to a named person; they tick it with a note or screenshot, it shows as "Checked by Riley", and the merge check counts it. Teams with a Confluence test-plan template get a Jira Automation action that creates the page from it, and its task list becomes these checks. *Small to medium.*

5. **Approvals and overrides log** (Secure Notes' audit pages). The spec already lists "History of approvals and overrides"; it is not built. One page for admins: every approval and request for changes, "approve anyway" with its reason, accepted known issues, merges without a run or approval, share links and who viewed them; by project, person and release; CSV export. Pitch it as change-management evidence for SOC 2 and ISO 27001 audits ("was this change tested and approved before release?"). Rovo can answer "Who approved changes in release 2.3 without a passing run?" *Small.*

6. **"Seen before" in failure analysis** (YardMaster's "fix that worked before"). When a check fails, look for the same error in earlier runs across the site and show the pull request that made it pass last time, with the files it changed. Also a Rovo question: "Has this failure happened before?" Builds on `analysis.py` and run history. *Small.*

7. **Your reviews today** (Frank's home and personal Rovo answers). A personal view on the TestNinja page: what waits for your approval (oldest first, how long), your pull requests' latest runs, and the questions TestNinja asked you (item 1), with Rovo docked beside it. Rovo answers tailored to who asks: the author gets the failed checks and the fix prompt, the approver gets what to watch in the recording. *Small.*

8. **Open the preview on your phone** (YardMaster's QR codes). A QR code in the panel and on the Bitbucket card opens the pull request's preview on the reviewer's own phone, at the page a criterion was checked on. For Android builds, a QR that installs the build. *Small.*

9. **A welcome screen with a quick path** (Sidekick's welcome; Frank and FleetOps setting everything up for you). On first open: Connect Bitbucket, Connect GitHub, or "Try it on the sample project", with three lines on what you get. The sample project already exists in settings; this puts it in front of a judge on the first screen. *Small.*

10. **Rovo answers with a chart and next questions** (FleetOps). "How is our pass rate this sprint?" comes back with a small chart and three follow-up questions. *Small*, but check first that our Rovo agent type can show images.

## Small UI touches

- A toast that says what to do next, not only what happened: "Link copied. Paste it in a comment or in Slack." (Secure Notes)
- One plain warning where something can't be undone, said once (Secure Notes' "shown once").
- Label what TestNinja wrote into Jira as written by TestNinja, and put suggested next steps in internal notes on JSM requests (FleetOps).
- Count tiles that filter the list when clicked (YardMaster's dashboard).

## Not taking

- **Calendar sync** (Sidekick4All): not part of testing a change.
- **Modelling things as work items** (Frank's employees, YardMaster's trucks): TestNinja deliberately adds no work types.
- **Jira Assets** (FleetOps): no testing use worth the setup.
- **Browser-side encryption** (Secure Notes): test accounts are already sealed and used only by the tester.
- **Their looks**: purple header bands and emoji tiles go against TestNinja's calm cards.
