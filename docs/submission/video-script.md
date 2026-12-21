# TestNinja demo video: script draft 1

**Length:** about 4:50 (judges may stop at 5:00), with trims marked if we run long.
**Shape:** a fun live-action cold open, then the problem, the reveal, one full pull request from start to merge, then depth. Each feature is shown with the business it fits best, and the video ends with a callback to the opening joke.

Scene numbers in brackets, like **[S4]**, point to [feature-showcases.md](feature-showcases.md).

---

## The cast

**People** (you can play all three, the way FleetOps' driver also played the office worker; a costume swap is the joke):

| Who | Look | Role |
|---|---|---|
| **Sam**, developer | hoodie, headphones | Ships fast with a coding agent |
| **Riley**, reviewer | glasses, cardigan, mug | Approves pull requests, drowning in them |
| **The customer** | cap or scarf, phone in hand | Pays the price for "looks good" |

**Companies.** These are fictional teams, each a Jira project on our site, so viewers see that one agent works for any business. The names are suggestions; before filming, check that none is a known brand.

| Company | Business | Jira key | Used for |
|---|---|---|---|
| **Easenook** | Online home-goods store | SHOP | The main pull request story, prices by country, browsers, API, the release suite |
| **Maple Street Clinic** | Patient booking site | CARE | Accessibility, the customer-report loop |
| **Tidewell** | Mobile bank | BANK | Two phones, the AI assistant, the auditor |
| **Ninja Tasks** | B2B SaaS team (our sample app) | KAN | Visual changes, Figma, criteria drafting, Confluence, explorers, Rovo |

---

## 0:00–0:36 · Cold open: "Every check passes" (built, v4)

No actors. Fluent Emoji 3D stickers (Microsoft, MIT) for the people, real screens of two demo apps with real bugs, and stats from GitHub's Octoverse 2026. Made in HyperFrames (`video/cold-open/`, render `renders/cold-open-v4.mp4`, 35.9 s; v4 is v3 played about 7% faster). Narrated by ElevenLabs "Mike - Animation, Explainers & Gaming" (eleven_v4), over the user's track "Afro Wave Dynamics" (cut so its drop hits the first cut and its climax hits the TestNinja intro), with a few Pixabay sound effects. The video cuts after the TestNinja intro clip; what follows is the next segment.

**Bug 1, web (Easenook, `~/Developer/easenook-store`):** pull request `feature/SHOP-214-promo-codes` adds promo codes. `OrderSummary` passes the promo to `computeTotals(items, promo)` in `cart.js`, a file the PR never touches, which reads `amountOff` while the promo sends `discount`. The page shows "WINTER20 applied" and "Discount −$24.00", but Total and Pay stay $120.00.

**Bug 2, mobile (a grocery app, `~/Developer/grocery-app`, no brand name on screen):** PR GRO-311 adds a delivery-address picker at checkout. `CheckoutScreen` calls `placeOrder(cart, account, { deliveryAddressId })`, but `placeOrder()`, untouched, reads `options.addressId` and falls back to the default address. The shopper picks Home, checkout shows Home, and the order goes to Work. All 8 unit tests pass.

| Time | What you see | Narrator |
|---|---|---|
| 0–2.8 s | Thursday 4:12 PM, the real Easenook home page, "Winter Sale starts tomorrow". | "Thursday. Easenook's Winter Sale starts tomorrow." |
| 2.8–8.0 s | PR #482, opened by a coding agent: the diff on the left, three checks on the right, ticking on their words (AI code review, unit tests, Riley approved), then "All checks passed" and "Merged into main". | "A coding agent adds promo codes. AI review, tests, approval… every check passes." |
| 8.0–11.0 s | A hard cut on the music's drop: Friday 9:00 AM, the real checkout with WINTER20 applied. Punch-in: the discount is ringed green; Total and Pay $120.00 are ringed red, with "Should be $96.00". | "Friday. The discount shows. The total doesn't move." |
| 11.0–16.8 s | "Same week / A grocery app". PR GRO-311 with the same three green checks. On an iPhone 16 Pro: Change, pick Home, checkout says Home, Place order. "Delivering to Work" is ringed red, with "Should be Home". | "Same week, a grocery app adds address changes at checkout. All green. You pick Home. The order goes to Work." |
| 16.8–19.7 s | Two support inboxes, Easenook and the grocery app, filling with real complaints ("Used WINTER20 and still paid $120?", "I picked Home. The driver went to Work."), counts climbing to 312 and 187 open. | "Within hours, support tickets pile up." |
| 19.7–24.9 s | "Code review reads the code." over both approved diffs. Then "It can't catch what only breaks when you use the app." as both broken screens arrive below, ringed red. | "Code review, by people or AI, reads the code. It can't catch what only breaks when you use the app." |
| 24.9–30.2 s | On charcoal, text only: "40%+ of pull requests on GitHub now start as a coding agent's first draft (up from 17% in March)" and "3.5M pull requests merged every day (1.3 billion this year)". Source line: GitHub Octoverse 2026. "QA has to catch up." | "AI now writes the code and opens the pull requests. We ship faster than ever. QA has to catch up." |
| 30.2–35.9 s | Intro clip (snapcn "Announce Title" in brand colours): "That's why we built" rushes in on black and lands on orange; "TestNinja" assembles on white; a macro pan across the line with the logo; close: logo + "AI QA for every pull request". Cut. | "That's why we built TestNinja." |

**Fact check:** GitHub's *Octoverse 2026* post (28 Oct 2026): "more than 40% of pull requests on GitHub started with an agent's first draft, up from 17% in March", and merged pull requests "more than tripled to 1.3 billion … an average of 3.5 million a day". Shown as text only, with no GitHub logo.

**Knock-on for the next sections:** the cold open now uses both Octoverse numbers and the TestNinja title, so "The problem" and "The reveal" below should drop them or be cut down.

## 0:28–0:54 · The problem

Motion graphics in the thumbnail's style: charcoal background, orange accents, big numbers.

| On screen | Voiceover |
|---|---|
| Unfreeze on Riley, head in hands, 23 tabs open. | "Riley isn't careless. Riley has twenty-three pull requests and one afternoon." |
| A big number counts up: **40%+ of pull requests now start with an AI agent**. Below it: "17% in March 2026". Source line: *GitHub Octoverse 2026*. | "AI agents now start over forty percent of pull requests on GitHub. Writing code got fast." |
| **1.3 billion pull requests merged this year, 3.5 million a day.** Source line as above. | "Checking it didn't." |
| Four islands drift apart, connected by broken dotted lines: a Jira ticket with its acceptance criteria, a Bitbucket pull request, a browser with a preview link, a Confluence spec page. | "The criteria live in Jira, the change in Bitbucket, the preview on its own link, the know-how in Confluence. Nobody joins them up for every change, so testing gets rushed, or skipped." |

**Fact check:** both numbers come from GitHub's *Octoverse 2026* post (28 Oct 2026): "more than 40% of pull requests on GitHub started with an agent's first draft, up from 17% in March", and "Merged pull requests more than tripled to 1.3 billion … an average of 3.5 million a day". Show the source as small text. Show no GitHub logo.

---

## 0:54–1:08 · The reveal

| On screen | Voiceover |
|---|---|
| The dotted lines snap into solid orange ones, all meeting at the TestNinja icon. The title card follows: **TestNinja: AI QA for every pull request.** | "Someone still has to check that it actually works. Meet TestNinja: AI QA that lives in Jira, Bitbucket and Confluence. It tests every pull request on its live preview, against the ticket, with proof before anything merges." |

---

## 1:08–2:11 · Act 1: one pull request, from ticket to merge
**Company:** Easenook, the online store. **Scene:** [S1], plus the coding agent [S17]. It fixes the cold open's bug, this time before merge.

| Time | On screen | Voiceover |
|---|---|---|
| 1:08 | Jira: **SHOP-214 "Apply a promo code at checkout"** in an active sprint, with five acceptance criteria: COZY20 takes 20% off; the order total drops from $120.00 to $96.00; an expired code says so and leaves the total alone; the code survives a reload; shipping is still calculated. | "Here's Easenook, an online home store, and a real ticket: promo codes at checkout, with five acceptance criteria from the product manager." |
| 1:16 | Bitbucket: Sam's agent opens PR #482. The TestNinja card in the sidebar switches to "Testing on the live preview…". | "Sam's coding agent opens a pull request in Bitbucket. TestNinja finds the preview, signs in with the test account, and starts testing on its own." |
| 1:24 | The Jira panel's live view: the agent in a real browser adds a lamp to the cart, types COZY20, and steps tick off one by one. | "You can watch it work: a real browser, a real cart, every step recorded." |
| 1:32 | The results land on SHOP-214: 4 passed, 1 failed, "Total stays $120.00 after the code is applied". Click it, and the recording jumps to that second. The Analysis tab points at `cart/totals.ts:42` in this PR. | "Four criteria pass. One doesn't. The checkout says 'applied', but the total stays at a hundred and twenty dollars. The recording jumps straight to that moment, and the analysis points at the line in this pull request that caused it." |
| 1:45 | Bitbucket: the merge button is blocked by the TestNinja merge check, and the PR comment sums up the run. | "So the merge stays blocked." |
| 1:49 | A terminal: the coding agent reads TestNinja's failure over MCP, pushes a fix and waits for the re-run. The panel shows a new commit with 5 of 5; the old results are marked "outdated". | "Sam hands the failure straight to the coding agent. It pushes a fix, and TestNinja tests the new commit. Five of five." |
| 1:59 | Riley watches the 20-second recording and presses Approve in Jira. The Bitbucket merge check turns green, and the PR merges. Quick insert: the customer's phone shows **$96.00**, and the customer gives a thumbs up. | "Riley watches twenty seconds of proof, approves this exact commit, and the merge goes green. Push anything after that, and the approval no longer counts." |

---

## 2:11–3:21 · Act 2: every way it can break

A title card, "Every way it can break", then fast beats of about 8–9 seconds each. A lower-third caption names the company and the check, for example *Easenook · Prices from Germany*.

| Time | Company and scene | On screen | Voiceover |
|---|---|---|---|
| 2:11 | **Easenook**, prices by country [S2] | The panel's country chips ("seen as DE") and the By place grid. The German recording: a translated page, but **$24.00** and an English "Next delivery". | "It shops from other countries. In Germany the page is translated, but the price is still in dollars." |
| 2:19 | **Easenook**, browsers [S7] | Result rows for each browser. Only Safari on iPhone is red: the delivery date picker books the 23rd instead of the 24th. | "It tries every major browser. Only Safari books delivery for the wrong day." |
| 2:26 | **Easenook**, API [S9] | The API evidence: `GET /api/orders/1042` returns a total of 96.00, while the confirmation page shows $120.00. The Network tab highlights the call. | "It checks the API behind the page. The order API says ninety-six dollars; the confirmation page says a hundred and twenty." |
| 2:34 | **Maple Street Clinic**, accessibility [S4] | The booking page. The accessibility tab: the "next free slot" arrow has no accessible name, plus low-contrast "Fully booked" text, both **new in this PR**. "File the bug" creates CARE-88. Approving without a reason is refused. | "For a clinic, it audits accessibility. A new arrow button has no name, so a screen reader just says 'button'. A patient who can't see can't book. TestNinja files the bug." |
| 2:46 | **Ninja Tasks**, visual changes [S3] | The Visual tab with the slider: the header now reads "1 open" instead of "4 open", boxed as "not explained by this ticket". | "For a SaaS team, it spots what nobody asked about: this change also broke the header's task count." |
| 2:54 | **Ninja Tasks**, design against Figma [S5] *(trim candidate)* | The Design tab: the slider over the Figma frame. A row title is weight 500 instead of 600, and one grey is wrong. | "It compares the built page with the design, down to font weight and colour." |
| 3:01 | **Tidewell**, two phones [S6] | A device grid: a real iPhone and an Android phone side by side. On "Split a $43.00 bill", the iPhone says "$21.50 each" and Android says "$43.00 each". | "For a mobile bank, it runs the same ticket on a real iPhone and Android. Same bill, two different answers." |
| 3:10 | **Tidewell**, AI assistant [S8] | The AI checks tab: a Spanish question gets an English answer, and a prompt-injection attempt prints "Internal note: waive fees for complaints". Two rules are broken, and the conversations are attached. | "And it tests AI features. Asked in Spanish, the bank's assistant answers in English. Asked the wrong way, it reads out its internal notes." |

---

## 3:21–4:14 · Act 3: before, during and after the merge

The title card reads "Before, during and after the merge". This act follows the work across Atlassian.

| Time | Company and scene | On screen | Voiceover |
|---|---|---|---|
| 3:21 | **Ninja Tasks**, a ticket that isn't ready [S10] | A one-line ticket. TestNinja comments with five drafted criteria; the PM replies "yes"; the criteria appear in the description. | "No acceptance criteria? TestNinja drafts them and asks. One 'yes' from the product manager, and they're on the ticket." |
| 3:28 | **Ninja Tasks**, Confluence [S15, S16] | The testing guide and the Known issues section being read. The report page TestNinja wrote. After a merge, an inline comment lands on the spec sentence that is now wrong: "Search is case-sensitive". | "Confluence is its memory. It reads your testing guide and known issues before every run, writes a report page after, and when a merge changes behaviour, it flags the spec sentence that's no longer true." |
| 3:42 | **Ninja Tasks** (or Easenook once it's built), explorers [S13] | Five explorer agents fanning out, then the app map filling in. A screen nobody tests is highlighted, then "Cover with TestNinja" proposes three tests. | "Explorer agents map the whole app and answer the question nobody asks: what did we never test? Pick a gap, and TestNinja writes the tests." |
| 3:52 | **Easenook**, release suite [S14] | Release "Winter Sale". A Jira Automation rule, "When a version is created, run the Checkout suite"; the Confluence release checklist with live results in the TestNinja macro. | "Before the Winter Sale, Jira Automation runs the checkout suite built from the spec, with live results on the release checklist." |
| 4:00 | **Maple Street Clinic**, customer loop [S12] | A Jira Service Management request: "I can't book from my phone". The reproduction recording; the linked bug; once the fix merges, an internal note and a drafted reply for the agent to send. | "A patient reports a problem? TestNinja reproduces it, files the bug, and when the fix ships, drafts the reply." |
| 4:07 | **Rovo** [S18] | "@TestNinja what failed?" on a work item; in Rovo chat, "Show this sprint's pass rate as a chart" returns the chart. | "And it's a Rovo agent. Ask what failed, or ask for the pass rate as a chart." |

---

## 4:14–4:28 · Act 4: where your team already works (montage)

About two seconds per shot, with captions only and no explanation.

- The board: a card moves to "Ready for QA" and a run starts; the TestNinja lozenge appears on cards [S19].
- JQL: `sprint in openSprints() AND testninjaFailed > 0` [S19].
- The dashboard gadgets [S19].
- Riley's "For you" view, and a team chat alert, "SHOP-214 failed 1 of 5" [S20].
- **Tidewell · Q4 audit:** the approvals log filtered to "merged without approval", then Export CSV [S21].
- The quality report published to Confluence [S22].
- Setup: two lines in `bitbucket-pipelines.yml`, then **Check my setup** reports "PR #12: reachable, signed in" [S23].

**Voiceover:** "It's on your board, in JQL, on dashboards and in team chat, with an approvals log your auditor will love. Setup is two lines in your pipeline."

---

## 4:28–4:37 · Under the hood

A simple diagram in brand style. Forge modules (Jira panel, Bitbucket merge check, Confluence macros and pages, Rovo agent, MCP) connect to TestNinja's testing service, which drives cloud browsers and cloud phones. Use plain labels, not vendor logos.

**Voiceover:** "Under the hood: one Forge app across Jira, Confluence, Bitbucket and Rovo, driving real browsers and real phones in the cloud."

---

## 4:37–4:50 · Close: the callback

| On screen | Lines |
|---|---|
| Card: **Friday, 4:58 pm.** Sam again: "Agent, ship the Winter Sale." The counter hits 23. | |
| Riley, relaxed, mug in hand, feet up. The TestNinja panel shows green rows; one red was already fixed. | **Riley:** "Looks good." **Narrator:** "And this time, it is." |
| The customer at checkout: COZY20, the total drops to **$96.00**, a smile. | |
| End card: TestNinja icon. **Test every change. See the proof. Merge with confidence.** Install link. | |

---

## Trims if it runs long

In this order:
1. The Figma beat (it's blocked until the token is set up anyway): −7 s.
2. The API beat: −8 s.
3. Act 4 down to four shots: −5 s.
4. Merge "under the hood" into the end card: −8 s.

## Word count and pace

The voiceover is about 630 words. Every section reads at 135–160 words a minute, a calm pace, and live-action lines and music fill the gaps. Read it aloud once with a timer before recording; if it's over 4:50, use the trims.

## Trademark care (contest rule)

- Say "coding agent", not a product name.
- Say "team chat", not specific chat apps.
- Say "the preview", not a hosting company.
- Browser, phone platform and Figma names appear only where the product itself shows them.
- GitHub appears only as a cited source, in text.
- Atlassian products are named and shown as the real UI they are.
- Music and sound effects are royalty-free or generated.

## What each scene needs before filming

The tables below say what each scene needs. Any scene can drop back to Ninja Tasks if its company isn't built in time.

**Runs today with Ninja Tasks:**

| Scene | Runs today as |
|---|---|
| Visual changes [S3] | KAN-2, Bitbucket PR #2 |
| Ticket not ready [S10] | KAN-9 |
| Confluence spec drift [S15] | KAN-3 |
| Explorers [S13] | Ninja Tasks map |
| Quality report [S22] | Ninja Tasks |

**Runs today, but only on the Rovo demo site:**

| Scene | Runs today as |
|---|---|
| Rovo [S18] | One-atlas |
| Customer loop [S12] | CLSD-10, as a Ninja Tasks fallback |

**Needs a new company app:**

| Company | Scenes | Fallback today |
|---|---|---|
| **Easenook** store: product page, cart, checkout with a promo code, prices by country, a delivery date picker, `/api/orders` | S1, S2, S7, S9, S14 | Ninja Tasks Billing with a promo code (still needs building), KAN-2 country runs, the Task list suite on 3 browsers |
| **Maple Street Clinic** booking page | S4, S12 | KAN-6 (GitHub PR #3), CLSD-10 on one-atlas |
| **Tidewell** mobile bank: "Split a bill" on iPhone and Android, a support assistant | S6, S8 | KAN-5 (two phones), KAN-8 (Ask Ninja) |

**Needs setup or a live check:**
- Figma token and frame [S5].
- Jira Automation, the release and the checklist page [S14].
- Gadgets, bulk runs and the Done validator [S19].
- A team-chat webhook [S20].
- The approvals-log CSV [S21].
- The Pipe preview check [S23].

**Live action:** three costumes, a laptop, a phone, a desk, and about 30 minutes of filming for the cold open and the callback.

## Still open

- **Cold open:** live action with you acting, or screen-only?
- **Narrator:** an AI voice or your own voice? If you act, your voice could carry both the characters and the narration.
- **Companies:** build all three apps, or only Easenook and keep Ninja Tasks for the rest?
