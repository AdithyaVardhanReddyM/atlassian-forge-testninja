"""Render Part 1's overlay layers (callout cards, title cards) as transparent 1920x1080 PNGs with headless Chrome.

Each entry in CARDS becomes overlays/<id>.png. Callouts are white cards on footage; title layers sit on the dark
cold-open black (#0b0b0c). usage: python3 tools/overlays.py [id ...]
"""
import os, subprocess, sys, html

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = f"{ROOT}/overlays"
FONT = f"{ROOT}/fonts/Inter.woff2"
ICON = f"{ROOT}/fonts/testninja-icon.svg"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

BASE = f"""
@font-face {{ font-family: Inter; src: url({FONT}); font-weight: 100 900; }}
html, body {{ margin: 0; width: 1920px; height: 1080px; background: transparent; font-family: Inter, sans-serif;
  -webkit-font-smoothing: antialiased; }}
.card {{ position: absolute; background: #fff; border-radius: 20px; padding: 24px 32px 26px;
  box-shadow: 0 1px 2px rgba(9,30,66,.10), 0 12px 32px rgba(9,30,66,.16); max-width: 820px; }}
.label {{ display: flex; align-items: center; gap: 10px; font-size: 19px; font-weight: 700; letter-spacing: .09em;
  text-transform: uppercase; color: #F94E1C; margin-bottom: 8px; }}
.label img {{ width: 26px; height: 26px; }}
.title {{ font-size: 38px; font-weight: 700; letter-spacing: -0.015em; color: #16181D; line-height: 1.18; }}
.sub {{ font-size: 25px; font-weight: 500; color: #5A6172; margin-top: 8px; line-height: 1.35; }}
.num {{ color: #F94E1C; }}
"""


def callout(label, title, sub=None, pos="bl", icon=True, narrow=False):
    css = {"bl": "left:64px; bottom:64px;", "br": "right:64px; bottom:64px;", "tl": "left:64px; top:112px;",
           "tr": "right:64px; top:64px;", "bc": "left:50%; bottom:64px; transform:translateX(-50%);"}[pos]
    ic = f'<img src="file://{ICON}">' if icon else ""
    s = f'<div class="sub">{sub}</div>' if sub else ""
    if narrow:
        css += "max-width:520px;"
    return f'<div class="card" style="{css}"><div class="label">{ic}{html.escape(label)}</div>' \
           f'<div class="title">{title}</div>{s}</div>'


def page(body, extra_css=""):
    return f"<html><head><style>{BASE}{extra_css}</style></head><body>{body}</body></html>"


DARK = "body { background: #0b0b0c; }"
CARDS = {}

# Title card layers (separate PNGs so they can animate in one by one)
CARDS["t_bg"] = page("", DARK)
CARDS["t_logo"] = page(f"""<div style="position:absolute;left:0;right:0;top:300px;display:flex;justify-content:center;
  align-items:center;gap:30px"><img src="file://{ICON}" style="width:118px;height:118px">
  <div style="font-size:112px;font-weight:700;letter-spacing:-0.05em;color:#fff">TestNinja</div></div>""")
CARDS["t_line1"] = page("""<div style="position:absolute;left:0;right:0;top:488px;text-align:center;font-size:52px;
  font-weight:700;letter-spacing:-0.02em;color:#fff">An AI QA agent inside <span style="color:#FF7F22">Jira</span>,
  <span style="color:#FF7F22">Bitbucket</span> and <span style="color:#FF7F22">GitHub</span>.</div>""")
CARDS["t_line2"] = page("""<div style="position:absolute;left:0;right:0;top:576px;text-align:center;font-size:40px;
  font-weight:500;color:#A9ADB6">It tests every pull request's preview like a real user would.</div>""")
CHIP = ('border:2px solid #34363C;color:#E6E7EA;border-radius:999px;padding:14px 26px;font-size:28px;font-weight:600')
CHIP_ROWS = [(676, ["Web and mobile apps", "Every browser and device"]),
             (766, ["API tests", "AI accessibility checks", "Visual changes", "Any country, language and currency"])]
for r, (top, chips) in enumerate(CHIP_ROWS):  # one layer per chip, laid out as its row, so each can pop in on its word
    for i in range(len(chips)):
        CARDS[f"t_chip{r}{i}"] = page(f"""<div style="position:absolute;left:0;right:0;top:{top}px;display:flex;
  justify-content:center;gap:18px">""" + "".join(
            f'<div style="{CHIP};visibility:{"visible" if j == i else "hidden"}">{t}</div>' for j, t in enumerate(chips))
            + "</div>")

CARDS["e_logo"] = page(f"""<div style="position:absolute;left:0;right:0;top:420px;display:flex;justify-content:center;
  align-items:center;gap:30px"><img src="file://{ICON}" style="width:118px;height:118px">
  <div style="font-size:112px;font-weight:700;letter-spacing:-0.05em;color:#fff">TestNinja</div></div>""")
CARDS["e_line"] = page("""<div style="position:absolute;left:0;right:0;top:600px;text-align:center;font-size:46px;
  font-weight:700;letter-spacing:-0.02em;color:#FF7F22">AI QA for every pull request</div>""")


# Chapter card: Tillvane intro
CARDS["c_till1"] = page("""<div style="position:absolute;left:0;right:0;top:372px;text-align:center;font-size:30px;font-weight:700;
  letter-spacing:.12em;color:#FF7F22">B2B WEB APP · GITHUB</div>""")
CARDS["c_till2"] = page("""<div style="position:absolute;left:0;right:0;top:428px;text-align:center;font-size:96px;font-weight:700;
  letter-spacing:-0.045em;color:#fff">Tillvane</div>""")
CARDS["c_till3"] = page("""<div style="position:absolute;left:0;right:0;top:560px;text-align:center;font-size:40px;font-weight:500;
  color:#A9ADB6">Invoicing for small agencies. Code on GitHub, specs in Confluence, work in Jira.</div>""")
CARDS["e_chips"] = page(f"""<div style="position:absolute;left:0;right:0;top:700px;display:flex;justify-content:center;gap:18px">"""
  + "".join(f'<div style="{CHIP}">{t}</div>' for t in ["Criteria from your spec", "Coding agents over MCP", "Workflow rules in Jira", "Checks in Confluence"])
  + "</div>")
CARDS["e_line"] = page("""<div style="position:absolute;left:0;right:0;top:600px;text-align:center;font-size:46px;
  font-weight:700;letter-spacing:-0.02em;color:#FF7F22">Before the pull request, and all around it</div>""")

# ---- feature intro slides (dark): text left, a mock on the right; layers rise one by one
IL = "position:absolute;left:150px;width:760px"
ROW = ('display:flex;gap:22px;align-items:flex-start;font-size:30px;line-height:1.35;color:#C9CCD3')
TICK = ('<div style="flex:none;width:40px;height:40px;border-radius:50%;border:3px solid #FF7F22;display:flex;'
        'align-items:center;justify-content:center;color:#FF7F22;font-size:24px;font-weight:700;margin-top:2px">✓</div>')
MOCK = "position:absolute;left:1010px;width:760px"


def intro(p, label, title, rows):
    CARDS[f"{p}_label"] = page(f"""<div style="{IL};top:250px;font-size:26px;font-weight:700;letter-spacing:.12em;color:#FF7F22">{label}</div>""")
    CARDS[f"{p}_title"] = page(f"""<div style="{IL};top:300px;font-size:64px;font-weight:700;letter-spacing:-0.03em;line-height:1.08;color:#fff">{title}</div>""")
    for i, (b, rest) in enumerate(rows):
        CARDS[f"{p}_row{i}"] = page(f"""<div style="{IL};top:{500 + i * 120}px;{ROW}">{TICK}<div><b style="color:#fff">{b}</b>{rest}</div></div>""")


intro("a", "BEFORE THE PULL REQUEST", "No acceptance criteria? It asks.",
      [("Reads the work item", " and the Confluence pages linked to it"),
       ("Drafts the criteria", " and asks the person who wrote the ticket"),
       ("Writes them in on “yes”", ", then tests the pull request")])
CARDS["a_mock"] = page(f"""<div style="{MOCK};top:250px;background:#fff;border-radius:28px;padding:34px 38px;box-sizing:border-box;font-size:25px;line-height:1.4;color:#16181D">
  <div style="display:flex;align-items:center;gap:12px;font-weight:700"><span style="width:38px;height:38px;border-radius:50%;background:#16181D;display:inline-block"></span>TestNinja</div>
  <div style="margin-top:14px"><span style="background:#E9F2FF;color:#0C66E4;border-radius:6px;padding:2px 8px;font-weight:600">@Product manager</span> No acceptance criteria yet. From the spec, I would test:</div>
  <div style="margin-top:12px;color:#44474F">1. Make recurring shows the next three invoices<br>2. Each invoice uses the client's VAT rule<br>3. Pausing stops new invoices</div>
  <div style="margin-top:14px;color:#5A6172">Reply <b style="color:#16181D">yes</b> to test these.</div></div>""")
CARDS["a_reply"] = page(f"""<div style="{MOCK};top:700px;display:flex;justify-content:flex-end"><div style="font-size:26px;font-weight:600;color:#fff;background:#E8601C;border-radius:18px;padding:16px 24px">Yes, test these.</div></div>""")

intro("f", "WHEN A CHECK FAILS", "The first hour of debugging, done",
      [("The run's own logs", ": every request, response and console error"),
       ("Seen before", ": the earlier failure, and the PR that fixed it"),
       ("The likely line", ", and a Jira bug in one click")])
FC = "background:#fff;border-radius:20px;padding:22px 28px;font-size:25px;line-height:1.35;color:#16181D"
CARDS["f_m0"] = page(f"""<div style="{MOCK};top:260px"><div style="{FC}"><span style="font-family:Menlo,monospace;font-weight:600">POST /api/invoices/preview</span>
  <span style="float:right;color:#C9372C;font-weight:700">500</span><div style="color:#5A6172;font-size:22px;margin-top:6px">TypeError: Cannot read properties of null</div></div></div>""")
CARDS["f_m1"] = page(f"""<div style="{MOCK};top:430px"><div style="{FC}"><b>Seen before</b> · TILL-7<div style="color:#5A6172;font-size:22px;margin-top:6px">Fixed by pull request #3 · vat.js</div></div></div>""")
CARDS["f_m2"] = page(f"""<div style="{MOCK};top:600px"><div style="{FC}"><span style="font-family:Menlo,monospace">recurring.js:37</span><span style="float:right;background:#FFF1E8;color:#E8601C;border-radius:8px;padding:2px 12px;font-size:21px;font-weight:600">Create bug</span>
  <div style="color:#5A6172;font-size:22px;margin-top:6px">client.vatNumber.replace(…)</div></div></div>""")

intro("p", "MCP SERVER", "Your coding agent gets the results too",
      [("run_tests · get_results · get_failures", ""),
       ("Works with any MCP client", ", with a key per site"),
       ("Fix, push, re-test", ", before anyone reviews")])
CARDS["p_term"] = page(f"""<div style="{MOCK};top:300px;background:#1b1d21;border-radius:24px;padding:30px 34px;box-sizing:border-box;
  font-family:Menlo,monospace;font-size:23px;line-height:1.55;color:#d7dae0">
  <div><span style="color:#6cc7e8;font-weight:700">▸ testninja.get_failures</span>(TILL-12)</div>
  <div style="color:#ff7b72">&nbsp;&nbsp;500 · recurring.js:37</div>
  <div style="color:#7d838c">edit api/_lib/recurring.js</div>
  <div style="color:#e5c07b">$ git commit · git push</div>
  <div><span style="color:#6cc7e8;font-weight:700">▸ testninja.run_tests</span>(TILL-12)</div>
  <div style="color:#7ccf8a">&nbsp;&nbsp;3. [Passed] VAT rule</div></div>""")

# ---- Built on Atlassian: the modules (dark slide, 4 x 2 grid)
CARDS["m_title"] = page("""<div style="position:absolute;left:0;right:0;top:150px;text-align:center"><div style="font-size:26px;font-weight:700;
  letter-spacing:.12em;color:#FF7F22">BUILT ON ATLASSIAN</div><div style="margin-top:14px;font-size:58px;font-weight:700;letter-spacing:-0.03em;color:#fff">
  One Forge app across Jira and Confluence</div></div>""")
MODS = [("jira:issuePanel", "Results panel"), ("jira:issueActivity", "TestNinja activity tab"),
        ("jira:issueContext", "Status lozenge"), ("jira:workflowValidator", "Approved before Done"),
        ("rovo:agentConnector", "Agent on the board"), ("jira:globalPage", "For you page"),
        ("confluence:contextMenu", "Check on the app"), ("confluence:contentBylineItem", "Page byline")]
for i, (mod, name) in enumerate(MODS):
    x, y = 150 + (i % 4) * 412, 380 + (i // 4) * 250
    CARDS[f"m_card{i}"] = page(f"""<div style="position:absolute;top:{y}px;left:{x}px;width:388px;height:220px;box-sizing:border-box;
  background:#fff;border-radius:22px;padding:30px 28px"><div style="display:inline-block;font-family:Menlo,monospace;font-size:19px;font-weight:600;
  color:#E8601C;background:#FFF1E8;border-radius:9px;padding:5px 11px">{mod}</div><div style="margin-top:24px;font-size:32px;font-weight:700;
  letter-spacing:-0.015em;line-height:1.2;color:#16181D">{name}</div></div>""")
CARDS["m_mcp"] = page("""<div style="position:absolute;left:0;right:0;top:900px;text-align:center;font-size:30px;font-weight:600;color:#A9ADB6">
  + an <span style="color:#FF7F22">MCP server</span> for coding agents</div>""")

# callout id -> (label, title, sub[, narrow]); position is chosen per shot (suffix _bl/_br/_tl/_tr), see cut.py
CALLOUTS = {
    "ticket": ("Jira · TILL-12", "Recurring invoices", "One line and a linked spec. No acceptance criteria"),
    "pr": ("GitHub", "A developer opens pull request #2", None),
    "pr2": ("Pull request comment", "No criteria yet, so TestNinja asked on the work item", None),
    "ask": ("Asks for missing criteria", "6 criteria drafted from the Confluence spec", "It mentions the PM to confirm"),
    "yes": ("Jira comment", "The PM replies “Yes, test these.”", None),
    "written": ("Written into the description", "Acceptance criteria, then testing starts", None),
    "guide": ("Confluence · Testing guide", "Read before every run", "Workspace, test data, what never to touch"),
    "signin": ("Needs a sign-in", "A one-time secure link, no passwords in comments", None),
    "signin2": ("One-time secure form", "Used once, stored encrypted", None, True),
    "signin3": ("Account saved", "TestNinja re-tests right away", None),
    "agentcol": ("Jira · Agents on the board", "Add TestNinja to a column", "Picked like any coding agent"),
    "agentcol2": ("Rovo agent connector", "Every card moved in gets tested", "Nobody pressed Run"),
    "fail": ("Results in Jira", "3 pass, the VAT check fails", "New in this pull request"),
    "logs": ("Network log", "POST /api/invoices/preview answered 500", "TypeError, beside the failed check"),
    "seen": ("Seen before", "The same failure on TILL-7", "Fixed by pull request #3, in vat.js"),
    "code": ("Likely cause", "The new line in recurring.js", None),
    "bug": ("One-click bug", "TILL-16, with steps and the screenshot", None),
    "known": ("Confluence · Known issues", "Month-end dates: known issue TILL-15", "Flagged as known, not a new failure"),
    "agent": ("Coding agent · MCP", "Reads the failures, fixes, pushes, re-tests", None),
    "agent3": ("Re-tested over MCP", "The VAT check passes", None),
    "accept": ("Accepted as a known issue", "With its ticket and a reason", None),
    "byhand": ("TestNinja · For you", "A check by hand waits for the PM", None),
    "byhand2": ("Check by hand", "“It works” counts toward approval", None),
    "validator": ("Jira workflow validator", "Done is refused until it's approved", None),
    "approve": ("Approval", "The tested commit is approved", "Now Done is allowed"),
    "activity": ("Jira issue activity", "TestNinja tab: the history by commit", None),
    "lozenge": ("Jira issue context", "Status at a glance", None),
    "check": ("Confluence selection menu", "Check on the app with TestNinja", "No work item needed"),
    "checkres": ("Spec and app disagree", "The Free plan let a 4th client in", "With the screenshot"),
    "byline": ("Confluence byline", "2 of 4 passed", "Plus every sentence checked from the page", True),
}


def add_callouts():
    for cid, (label, title, sub, *nar) in CALLOUTS.items():
        for pos in ("bl", "br", "tl", "tr"):
            CARDS[f"k_{cid}_{pos}"] = page(callout(label, title, sub, pos, narrow=bool(nar)))


add_callouts()


STEPS = ["Criteria from the spec", "Testing guide", "Secure sign-in", "Agent on the board", "When a check fails",
         "Known issues", "Coding agent over MCP", "Ready for approval", "Approved before Done", "History in Jira",
         "Check the spec"]
for _i, _name in enumerate(STEPS, 1):
    CARDS[f"s_{_i}"] = page(f"""<div style="position:absolute;left:24px;top:20px;display:flex;align-items:center;gap:14px;
  background:#fff;border-radius:14px;padding:10px 20px 10px 12px;box-shadow:0 1px 2px rgba(9,30,66,.10),0 8px 24px rgba(9,30,66,.16)">
  <div style="width:36px;height:36px;border-radius:10px;background:#F94E1C;color:#fff;font-size:20px;font-weight:800;
    display:flex;align-items:center;justify-content:center">{_i}</div>
  <div style="display:flex;flex-direction:column;line-height:1.1">
    <div style="font-size:13px;font-weight:700;letter-spacing:.09em;color:#F94E1C;text-transform:uppercase">Step {_i} of {len(STEPS)}</div>
    <div style="font-size:22px;font-weight:700;color:#16181D;letter-spacing:-0.01em">{_name}</div></div></div>""")


def render(cid):
    os.makedirs(OUT, exist_ok=True)
    src = f"{OUT}/{cid}.html"
    open(src, "w").write(CARDS[cid])
    subprocess.run([CHROME, "--headless=new", f"--user-data-dir={OUT}/.chrome", "--disable-gpu", "--hide-scrollbars",
                    "--default-background-color=00000000", "--window-size=1920,1080", "--force-device-scale-factor=1",
                    "--virtual-time-budget=1500", f"--screenshot={OUT}/{cid}.png", f"file://{src}"],
                   check=True, capture_output=True)
    os.remove(src)


if __name__ == "__main__":
    ids = sys.argv[1:] or list(CARDS)
    for cid in ids:
        render(cid)
    print(len(ids), "overlays")
