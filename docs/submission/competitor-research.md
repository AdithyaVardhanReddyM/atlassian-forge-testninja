# Competitor research for the demo video

Five AI testing companies, read on 18 Dec 2026: home pages, use-case and industry pages, case studies, customer stories, product images and demo animations, and their blogs. The point was to see which **scenarios** they use to show their products and **how they pitch**, so TestNinja's video uses real, production-style scenarios and a pitch judges recognise.

Everything below is summarised in our own words; quotes are kept to a few short phrases. Fuller notes per company (pages read, every example) are in the shared notes folder for this group of sessions, under `competitor-notes/`. Section numbers like **§5** point to [feature-map.md](feature-map.md).

## At a glance

| | Spur | QA.tech | Thunders | KaneAI (TestMu) | Revyl |
|---|---|---|---|---|---|
| Sells mainly to | Retail and e-commerce brands | B2B SaaS, healthcare, HR | Product and QA teams, SAP shops | Enterprises (fintech, gov, life sciences) | Mobile teams using coding agents |
| Pull request testing | GitHub only | GitHub; GitLab for one customer | CI trigger only, no PR view | GitHub only; ends in a recommendation comment | GitHub and GitLab "proof" comment |
| Blocks the merge | GitHub required check | GitHub check | No | No | No |
| Jira | Bugs filed there; tests from criteria through their MCP | Reads the description only, posts a "Tested by" link | Tickets pulled in, bugs filed | Beta app that replies with a link to their dashboard | A tool inside their chat |
| Results inside Jira | No | No | No | No | No |
| Confluence | Not shown | No (customers copy docs in by hand) | No | No | No |
| Bitbucket | Not shown (CI docs name GitHub Actions only) | Not shown | Trigger only | No | No |
| Native phones | Yes | Android | Yes | Yes | Yes (their core) |
| Other countries | Yes | Not shown | Location picker | Yes (60+ countries, telecom story) | Not shown |
| Accessibility | Not featured (a customer's "next phase") | Yes (axe) | Blog only | Yes, strong | Not shown |
| AI chat features | Yes | Voice (paid plan) | Personas | No | No |
| Explorers and app map | Exploratory agent | Crawl + coverage gaps | Coverage map | 20 agents, criteria "proven" gauges | Atlas map, explorers |
| Figma comparison | No | No | No | No | Yes |
| Coding agents (MCP) | Yes | Yes ("Fix in Cursor") | Yes | Yes (CLI) | Yes (their focus) |

**The gap every one of them leaves** (on every page we read): results live in their own dashboard. None puts a verdict per acceptance criterion and a recording on the Jira work item, none writes to or reads from Confluence, none blocks a Bitbucket merge, and none closes a Jira Service Management loop. That is TestNinja's whole position, and the video should make it visible in the first minute.

---

## Spur (spurtest.com)

**Scenarios they use**
- **Docusign (e-signature SaaS):** the self-serve revenue path (sign up, trial, upgrade, downgrade, checkout) in every locale, plan and payment method. They caught a P0 in trial sign-up, a raw `{{name}}` template string on a checkout button, a post-upgrade modal with no plan name in German, and an untranslated line item. A Sunday hotfix with no QA online was confirmed in under an hour.
- **Abercrombie & Fitch (6 regions, 40+ languages):** a 4 AM smoke run gates daily deploys. They caught the Qatar store showing imperial units, untranslated German pages, and a config flag that would have switched off checkout on one German store.
- **Bombas (Shopify Plus):** 1,400+ checks before 9 AM on launch day. They found broken add-to-cart on 8 live products and alt text naming the wrong product. Tests are made from Jira acceptance criteria through Spur's MCP; a Slack bot reproduces bugs reported in support channels.
- **Bug Book**, real production bugs, each with the bad element outlined on a screenshot and what the catch saved:
  - a travel company's AI concierge going silent;
  - a chatbot answering French users in English;
  - a £ sign on the German cart;
  - "undefined" instead of a delivery date;
  - a product page showing reviews for a different product, credited with $400k of prevented lost sales.

**How they pitch**
- Problem: code ships at AI speed and testing is the bottleneck.
- Home page order:
  1. A hero line, with two buttons: start, and "see what we caught".
  2. Four stage tabs, each tied to a team: pre-merge (engineering), pre-release (QA), launch days (business), always-on (SRE).
  3. Infrastructure, then one big number per customer.
  4. Five agent types, then the Bug Book with dollar impact.
- Wording: before→after arrows ("3 days → a few hours"), titles framed by time of day (runs at 4 AM, done before the team logs on), and a closing line asking you not to make your users test your product.

**Visuals:** a GitHub PR with a bot comment (7 of 9 passed, file and line notes) and the merge blocked; a run page with plain-English steps, the agent's actions nested under each, and a video replay with step markers and Console and Network tabs.

## QA.tech (qa.tech)

**Scenarios they use**
- **Pricer (shelf labels, 28,000+ stores):** after a restructuring the QA team went from 8 to 2; agents check every GitHub PR.
- **Upsales (sales CRM):** 70 user journeys replaced 320 hours a month of manual regression. The agent stopped at least one release that would have been catastrophic: a mass mailing that reached no users.
- **Smartlinx (healthcare workforce), Bizbrains, 4C Strategies:** all three generate tests from **Confluence** feature docs, user guides and PDF manuals, which they copy into QA.tech by hand. 4C also checks that an action in one product shows up in another.
- **Healthcare page:** the same goal run as patient, caregiver, clinician and admin, with checks on what each role must not see (a receptionist opening a patient record); a regulatory test record as evidence.
- **Product demos, all on one made-up CRM:**
  - PR "Add dark/light theme toggle" with a Vercel preview, 7 of 7 passing, and the merge going green;
  - PR "Checkout: saved cards" linked to ticket ENG-214: 23 of 24 passed, "saved card declined", with **Fix in Cursor** and **Send to Linear** buttons;
  - an admin panel 38 PRs changed but nobody could sign in to test.
- **Black Friday study (72 European stores):** 46% had a confirmed bug. Examples: free delivery over £80 still charging £10.99 on a £98 order, a different price in the cart than on the product page, a 9,999 quantity accepted.
- **Blog:** a coupon message hidden only on mobile, caught on a Cursor-built PR and re-tested after the fix. The same blog gives four verdicts per PR against the ticket's acceptance criteria: fully verified, partly verified, bugs found, can't verify.

**How they pitch**
- Product first: a four-tab product film, then logos, then four role tabs (QA, developers, CTO, DevOps), then the pipeline, then case-study quotes.
- The headline keeps one stem and swaps its ending per audience ("The verification layer for…").
- Proof is people and hours: 8 to 2 testers, 320 hours a month, 4 weeks to hours.
- They are open about limits: they say "unable to verify", support Jira Cloud only, and read only the description field.

**Visuals:** animated HTML scenes rather than video. The app is chat-first, with the test list on the right. The run view looks like browser dev tools. GitHub screens are copied closely. Jira and Linear appear only as logos and buttons.

## Thunders (thunders.ai)

**Scenarios they use**
- **Customer stories** are about who writes tests, not bugs:
  - Agorapulse (social media SaaS): PMs write tests; coverage went from 0 to 80% in 6 weeks.
  - Clarrio (clinical data): 120 tests in 6 weeks; caught a critical login bug.
  - Infopro Digital and LegalPlace: product owners automate their own stories.
- **Demo flows:**
  - A guest applies a promo code at checkout. On a step-by-browser grid, one red cell shows the code accepted on Safari 18 while the total stays €390.
  - Order to fulfilment across web, API, an iPhone app and SAP, on a made-up store.
  - A coverage map listing screens no test visits: Forgot password, Gift cards, API tokens.
  - A failed login step filed to Jira.
- **Blog:**
  - A Jira ticket had 6 acceptance criteria, but its test covered only the happy path. Claude plus two connectors marked each criterion and produced a Word report.
  - A testing contest on an expense app with planted bugs: a manager approving her own claim, a claim still "Submitted" while one of its expenses was rejected, a button with no accessible role. Only 1 of 5 accessibility bugs was found.

**How they pitch**
- Order: product demo and four stat tiles come before the problem line ("Building got faster. Testing didn't.").
- Every use-case page has the same four parts:
  1. without and with Thunders;
  2. four steps;
  3. a comparison table;
  4. an honest "what we don't cover" list.
- They often use short two-beat or three-beat lines.

**Visuals:** a looping walkthrough inside their app. A numbered step list tagged Web, API, Mobile or SAP sits next to the live screen. Calm white diagram cards. No PR or merge-check visuals, and no Confluence.

## KaneAI (TestMu AI, formerly LambdaTest)

**Scenarios they use**
- **FyscalTech (fintech, 150M+ users):** bill payment, onboarding, transfers; regression from 6–10 hours to under 1. The CTO values being told *why* a test failed.
- **Digital-wallet fintech:**
  - "Add a Visa ending 4242 and see it in saved methods";
  - a compliance rule: a payment over $5,000 asks for extra ID checks and writes an audit entry.
- **Manufacturer on Salesforce and SAP:** quote to cash, UI steps mixed with API checks; regression from 40 hours to 8.
- **Life-sciences patient app:** a sign-up surge broke photo uploads and forms on phones nobody had tested; accessibility added; user-reported issues down 92%.
- **Government digital ID (India):** 218 WCAG 2.1 AA issues found across Android and iOS.
- **Retail bank:** reported 87% coverage, then found 41% of its 4,200 tests checked nothing. Coverage was rebuilt as requirement → acceptance criterion → test → evidence, which internal audit now opens.
- **Product demos:**
  - A PR "Add Madrid to the list of cities" on a holiday-rental app: 10 of 13 tests failing, each with a root-cause block.
  - Exploration agents on a bank-and-shop demo: "Pay button does nothing after a declined card", and gauges like "44 of 89 acceptance criteria proven".

**How they pitch**
- Stories open with metric tiles, then follow a "How [company] cut X from A to B" pattern.
- Newer pages lean on pull requests delivering "proof, not just code".
- Enterprise reassurance comes next: SSO, roles, audit logs, SOC 2, HIPAA, and human approval of the agent's plan.

**Visuals:** cropped UI fragments, emoji-heavy GitHub comments with failure tables, and an animated swarm of agents. The Jira app answers an @mention with a link out to their dashboard.

## Revyl (revyl.com)

**Scenarios they use**
- **Studocu (education, 35M students a month):**
  - A bug filed in Linear goes to a Cursor cloud agent, which fixes it on a cloud phone and opens a PR.
  - Revyl checks the PR on a device and posts proof.
  - Median PR-to-merge went from 48 hours to 5, and bug-fix time from 70 hours to 3.
- **Quiet (consumer apps):** a Slack bot on cloud phones found a real 2FA bug (a typed secret key went into the account name), then turned it into a regression test.
- **Demos, all on one made-up expense app:**
  - a receipt-scanning PR checked on an iPhone;
  - an overnight run where the monthly total misses a new $250 expense;
  - "Keep receipt photo" present on iOS and web but missing on Android;
  - a Figma frame vs the real screen;
  - explorer agents mapping the app;
  - a ship-or-hold release grid.
- **Public app maps** of real apps (DoorDash: 98 screens, paths such as group order with split payment).

**How they pitch**
- A category claim aimed at coding agents first, with the line that the unit of work is now a verified behaviour change.
- Numbers live only on customer pages.
- Calls to action include "Copy setup prompt", to paste into your coding agent.
- No accessibility, no testing from other countries, no API testing, no Confluence, and no Bitbucket appeared on any page we read.

**Visuals:** scripted HTML "videos" with chapter tabs, iPhone and Pixel frames side by side with a pass or fail tick per column, a canvas of screen thumbnails joined by lines, and a numbered Figma-difference list.

---

## What they all do (and what we should copy)

1. **One made-up but realistic product runs through every scene.** QA.tech uses a CRM, Revyl an expense app, Thunders an online store, KaneAI a bank and a holiday-rental site. Nobody shows a to-do list.
2. **The scenarios are where money and trust are at stake:**
   - checkout and payments (coupons, saved cards, declined cards, delivery thresholds);
   - the SaaS self-serve path (trial, upgrade, plan names);
   - prices and languages by country;
   - accessibility;
   - an AI assistant misbehaving;
   - iPhone and Android disagreeing;
   - role rules (who may see or approve what).
3. **Each bug is concrete and slightly embarrassing:** a raw `{{name}}` on a button, a £ sign for German shoppers, free delivery that still charges, a total that ignores the coupon. One sentence and you see it.
4. **Proof is numbers of time or people,** told as before→after.
5. **The PR is shown with the merge blocked, then green.**
6. **Coverage is framed as "what did nobody test?",** not as a percentage to brag about.

---

## Shortlist: scenarios that make TestNinja look best

Ranked for the video. Each is a scenario competitors use (so judges recognise it as real), told the way only TestNinja can tell it: inside Jira, Confluence and Bitbucket. "Today" says whether it runs on opensoftware or one-atlas now; "Needs" is what has to exist first.

### 1. The plan upgrade that charges the wrong amount (the golden journey)
- **Scenario:** a SaaS team ships "Upgrade to the Team plan" on the Billing page:
  - per-seat price;
  - annual discount;
  - a coupon;
  - euros with VAT for EU workspaces;
  - a confirmation naming the plan.

  The PR has a bug: the coupon says "applied" but the total doesn't change. A second defect, which only the German run shows: the confirmation reads `{{plan_name}}`.
- **Why it's credible:**
  - Spur: Docusign's revenue path and the `{{name}}` button.
  - QA.tech: "Checkout: saved cards" and coupon recalculation.
  - Thunders: the promo code that keeps €390.
  - KaneAI: the declined card.
- **Shows:**
  - the PR trigger and finding the preview (§1, §2);
  - a verdict per criterion with the recording (§3);
  - only new failures block (§3);
  - failure analysis pointing at the line in the diff (§5);
  - visual changes (§5);
  - a run from Germany with the localization review (§4, §5);
  - Safari on an iPhone next to Chrome (§4);
  - the Bitbucket merge check and approval for this commit (§7);
  - a stale approval after the fix push (§7);
  - the report page and spec drift on the Billing PRD (§8);
  - the Activity tab and approvals log (§6).
- **Today:** not runnable. ninja-tasks has a Billing screen (Team plan, $8 per member a month, invoices) but no upgrade flow.
- **Needs:**
  - an upgrade flow in both ninja-tasks repos (seats, coupon, currency by the browser's locale, confirmation);
  - a bug branch;
  - a Jira story with 5–6 criteria;
  - a Billing PRD page.
- **Fallback that runs today:** KAN-3 search on the open GitHub PR #2 branch. It works, but it reads as a toy.

### 2. A new button a screen reader can't name
- **Scenario:** a PR adds an icon-only "Clear search" button with no accessible name and a low-contrast hint. TestNinja flags both as *new* serious issues, the merge rule asks for a reason to approve, and the bug is filed with the element and the fix.
- **Why it's credible:**
  - KaneAI: the government ID app (218 WCAG issues) and the patient app.
  - Spur: Bombas' wrong alt text.
  - Thunders: only 1 of 5 accessibility bugs found by humans.
  - QA.tech: the healthcare WCAG checks.
- **Shows:** the accessibility audit, new vs existing, the bug, the merge rule (§5), plus the GitHub check run (§7).
- **Today:** yes. KAN-6 with GitHub PR #3, and bug KAN-7.
- **Needs:** nothing.

### 3. The help assistant that leaks its notes
- **Scenario:** a PR ships "Ask Ninja", the in-app help assistant. TestNinja plans conversations from the work item and its Confluence rules page:
  - a Spanish speaker;
  - an impatient user asking for a person;
  - a prompt-injection attempt.

  It asks before spending AI credits. Two rules break: the assistant answers Spanish in English, and it prints its internal note.
- **Why it's credible:** Spur's AI-feature agent and Bug Book (the silent concierge, the chatbot answering French users in English).
- **Shows:** AI checks, the credit guard, rules as result rows (§5).
- **Today:** yes. KAN-8 on Bitbucket branch `feature/KAN-8-ask-ninja`.
- **Needs:** a Confluence page "Ask Ninja: behaviour rules" linked from KAN-8, if not already there.

### 4. Works on iPhone, wrong on Android (or the other way round)
- **Scenario:** a mobile PR adds "Duplicate" to a task's long-press menu. CI uploads both builds and both phones test the same criteria. The iPhone names the copy "Copy of…" instead of "(copy)", and the side-by-side view boxes the difference. Main's iPhone build passes, so the failure is new in this PR.
- **Why it's credible:**
  - Revyl: "Keep receipt photo" missing on Android.
  - Spur: Abercrombie's week of iOS regression.
  - QA.tech: the coupon message hidden on mobile.
  - KaneAI: the patient app on untested phones.
- **Shows:** native iOS and Android, platforms side by side, build upload from CI, only new failures block (§1, §3, §4).
- **Today:** yes. KAN-5 with ninja-tasks-mobile PR #1.
- **Needs:** nothing.

### 5. A customer reports it, support proves it, the fix ships, the customer hears back
- **Scenario:**
  1. A customer writes in: "search doesn't find my task 'Q4 Budget' when I type 'budget'".
  2. On the service request, TestNinja reproduces it with a recording, files the bug with criteria, and tests the fix PR.
  3. On merge, it adds an internal note and drafts the reply, which the support agent sends.
- **Why it's credible:**
  - Spur: Bombas' Slack bot reproduces support-channel bugs.
  - QA.tech: Upsales testers stopped watching users' bug videos.
  - None of the five closes the loop back to the customer.
- **Shows:** the Jira Service Management loop end to end (§9).
- **Today:** yes, on one-atlas (CLSD-10 → MOBL-58).
- **Needs:** a JSM project on the filming site (opensoftware has none), or film on one-atlas.

### 6. What did nobody test?
- **Scenario:** before a release, five explorer agents map the app in ten minutes. The App map shows every screen. Explorers find a "Show archived" switch that does nothing and an Add button that ignores an empty title, and those are filed as bugs with pictures. The coverage view shows Billing and Settings, which no test has opened, and "Cover with TestNinja" proposes the missing tests. Rovo answers "What do our tests never cover?".
- **Why it's credible:**
  - Thunders: the coverage map with untested screens.
  - KaneAI: "44 of 89 criteria proven", and the bank whose coverage proved nothing.
  - Revyl: Atlas and its explorers.
  - QA.tech: the admin panel nobody could test.
- **Shows:** the app map, explorers, problems → bugs, coverage gaps, the App map page in Confluence, Rovo chat (§8, §10, §11).
- **Today:** yes. ninja-tasks was explored (6 screens) and the two problems above are real findings.
- **Needs:** a fresh exploration on the filming day; Rovo only on one-atlas.

### 7. A regression suite from the spec, run before the release
- **Scenario:**
  1. On the Billing PRD in Confluence, "Create a test suite with TestNinja" proposes tests grouped by flow.
  2. The team keeps them.
  3. A Jira Automation rule runs the suite on staging when release 2.4 is created, on Chrome, Edge and Safari.
  4. The release checklist page shows the live results macro, and the quality report goes to leadership.
- **Why it's credible:**
  - QA.tech: Smartlinx, Bizbrains and 4C copy Confluence docs in by hand.
  - Spur: the 4 AM run that gates deploys.
  - Revyl: the ship-or-hold grid.
- **Shows:** suites from Confluence, other browsers, Automation, the results macro, the quality report (§1, §4, §6, §8, §11).
- **Today:** partly. The "Task list" suite exists and ran 21 of 21. The Confluence "Create a test suite" action and the Automation actions are deployed but never seen live.
- **Needs:** a live check of those two, a release (version) in Jira, a release checklist page.

### 8. The coding agent fixes its own PR
- **Scenario:** after the failure in scenario 1, the reviewer presses "Ask Claude on the PR", or a coding agent calls TestNinja over MCP. It reads the failure analysis, pushes a fix, and waits until TestNinja passes before asking a person.
- **Why it's credible:**
  - Revyl: Studocu's Cursor loop, 48 hours to 5.
  - Spur and Thunders: their MCP loops.
  - QA.tech: "Fix in Cursor".
- **Shows:** MCP, the fix prompt, posting on the PR for a coding agent (§6, §10).
- **Today:** yes over MCP (GitHub PR #2). Posting on the PR for `@claude` is deployed but not seen live.
- **Needs:** a quick live check of "post on the PR" if we film it.

### 9. Show the auditor
- **Scenario:** the auditor asks: "Which changes in Q4 were released without a passing run or an approval?" The approvals log answers with a CSV of names, commits, reasons and recording links, and each work item's Activity tab and the Confluence sign-off sections back it up.
- **Why it's credible:**
  - KaneAI: the bank's evidence chain from criterion to test to evidence.
  - QA.tech: the healthcare regulatory test record.
  - Thunders and KaneAI: audit-trail claims.
- **Shows:** the approvals log, the Activity tab, report pages' Sign-off, checks by hand (§3, §6, §8).
- **Today:** yes.
- **Needs:** nothing; a short beat near the end for "impact".

### 10. Role rules: who may see what (optional)
- **Scenario:** a viewer must not see Billing or delete tasks, and the API must refuse too. One run signs in as admin and as viewer and checks the page and the API call.
- **Why it's credible:**
  - QA.tech: the receptionist opening a patient record.
  - Thunders: a manager approving her own claim.
  - KaneAI: the $5,000 rule.
- **Shows:** test accounts per role, API checks, presets (§2, §4).
- **Today:** no.
- **Needs:** roles in ninja-tasks. Lower priority.

**Fold-ins rather than scenes:** testing from Germany and Japan (inside scenario 1), checks by hand (the invoice email in scenario 1), design against Figma (only if the token is set up; the Billing screen is the natural frame), Slack or Teams alerts (one shot).

---

## Pitch lessons to borrow

1. **Open on one concrete, costly bug, not on "testing is hard".** Spur leads with what it caught. Our opener should be one bad charge: a customer billed full price after the coupon said "applied". Use one sentence and one screenshot.
2. **Use one realistic product all the way through.** Every competitor does. Keep the Ninja Tasks name, but show it as a real team product: Billing, plans, an assistant, a phone app. Not a to-do list.
3. **Show the product where the team already works.** No competitor shows its results inside Jira, Confluence or Bitbucket. Say it in the first minute and then prove it: the verdict per criterion is *on the ticket*, the report is *a Confluence page*, the merge is *held in Bitbucket*.
4. **Frame the journey by stage and by person,** as Spur's four tabs do:
   - before merge: the developer and reviewer;
   - before release: QA and the release manager;
   - after release: support and the customer;
   - always on: explorers.

   The Atlassian product changes with the stage: Bitbucket, then Jira, then Confluence, then JSM. That matches the judges' "fits how people already work" advice.
5. **Show the blocked merge, then the green one.** Every competitor that tests PRs shows this beat; ours has the Jira approval in between, which is our difference.
6. **Turn honesty into a feature.** QA.tech says "unable to verify" and Thunders lists what it doesn't cover. Our "Could not verify", with the named blocker, and "only new failures block" make results trustworthy. That also answers the judges' warning against "a single hardcoded demo path": show one failure, one could-not-verify, and one fix.
7. **Use before→after only with numbers we really measured.** We have no customers, so we won't invent them. We can use real ones:
   - minutes from push to result;
   - cost per run (about $0.03 to $0.44 in our runs);
   - "7 of 8 passed in 159 seconds on two phones";
   - "8 earlier failures of the same kind".
8. **Ask "what did nobody test?" rather than quoting a coverage percentage.** KaneAI's bank story and Thunders' gap list both make that point.
9. **Write short headline lines in our own words,** two beats or three, and avoid their slogans ("proof, not just code", "verification layer"), which are already taken. Our core line can stay close to the thumbnail: every acceptance criterion, tested on the real app, with the recording on the ticket.
10. **End on an easy next step.** Competitors end on "Book a demo"; ours is the install link plus "Try it on the sample project" (the welcome screen), with setup notes for judges.

---

## Jira and Confluence content each scenario needs

The demo workspace is not being built in this step; this is the list for setting it up later, one piece at a time. Existing items are reused where they already work.

| Scenario | Jira | Confluence | Exists today |
|---|---|---|---|
| 1. Plan upgrade | Epic "Self-serve billing"; story "Upgrade to the Team plan from Billing", with criteria for: seat price, annual discount, coupon recalculates the total, EU workspaces see euros with VAT, the confirmation names the plan, and the receipt email `[by hand]`; a bug branch PR in Bitbucket | "Billing and plans: product spec" (linked from the story; spec drift lands here); "Testing guide" gets the billing test account and the coupon code | No: needs the upgrade flow in ninja-tasks |
| 2. Accessibility | Story "Clear the search with one click" (KAN-6) with a WCAG criterion; bug KAN-7 | "Accessibility standard: WCAG 2.2 AA" (optional, linked from the Testing guide) | Yes (KAN-6, GitHub PR #3, KAN-7) |
| 3. Help assistant | Story "Ask Ninja: a help assistant on the Help page" (KAN-8) with behaviour rules as criteria | "Ask Ninja: behaviour rules" linked from KAN-8 | Story and branch yes; page to check |
| 4. Phones | Task "Mobile: duplicate tasks from the long-press menu" (KAN-5) | Mobile section in the release checklist (optional) | Yes (KAN-5, ninja-tasks-mobile PR #1) |
| 5. Customer loop | A JSM project with a customer request; a linked bug in the software project | None | On one-atlas only (CLSD-10, MOBL-58) |
| 6. Nobody tested | Bugs filed from the map's problems ("Show archived does nothing", "Add task ignores an empty title") | "App map: ninja-tasks" (exists) | Yes; run a fresh exploration on the day |
| 7. Release suite | Release "2.4" with the scenario 1–4 stories; an Automation rule "when version created, run the Billing suite" | "Release 2.4 checklist" with the TestNinja results macro; "Test suite: Billing" (TestNinja writes it); "TestNinja quality report" (exists, republish) | Partly |
| 8. Coding agent | Same story as scenario 1 | None | Yes over MCP |
| 9. Auditor | Nothing new (the approvals log reads existing runs) | Sign-off sections of the report pages (exist) | Yes |

A realistic shape for the project once it is built:
- Epics: Self-serve billing, Search and filters, Ask Ninja assistant, Mobile app, Accessibility.
- One active sprint holding scenarios 1–4.
- A backlog with a few unrelated, plausible stories.
- One release.

The Confluence space would hold a product spec per epic, the testing guide, a release checklist, and TestNinja's own pages (reports, suites, app map, quality report) under "TestNinja test reports".
