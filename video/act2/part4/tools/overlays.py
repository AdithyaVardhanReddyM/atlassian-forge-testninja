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
    css = {"bl": "left:64px; bottom:64px;", "br": "right:64px; bottom:64px;", "tl": "left:64px; top:64px;",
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


DARK = "body { background: #0b0b0c; }"
CARDS = {}
CHIP = ('border:2px solid #34363C;color:#E6E7EA;border-radius:999px;padding:14px 26px;font-size:28px;font-weight:600')

# ---- chapter card: Movelark
CARDS["c_1"] = page("""<div style="position:absolute;left:0;right:0;top:372px;text-align:center;font-size:30px;font-weight:700;
  letter-spacing:.12em;color:#FF7F22">CONSUMER WEB APP · BITBUCKET · SERVICE DESK</div>""")
CARDS["c_2"] = page("""<div style="position:absolute;left:0;right:0;top:428px;text-align:center;font-size:96px;font-weight:700;
  letter-spacing:-0.045em;color:#fff">Movelark</div>""")
CARDS["c_3"] = page("""<div style="position:absolute;left:0;right:0;top:560px;text-align:center;font-size:40px;font-weight:500;
  color:#A9ADB6">Fitness classes at local studios, with one membership.</div>""")
CARDS["c_4"] = page("""<div style="position:absolute;left:0;right:0;top:640px;text-align:center;font-size:30px;font-weight:500;
  color:#7D828C">Code on Bitbucket · specs in Confluence · members on a support desk in Jira Service Management</div>""")

# ---- feature intro slides (dark): text left, a mock on the right; layers rise one by one
IL = "position:absolute;left:150px;width:760px"
ROW = ('display:flex;gap:22px;align-items:flex-start;font-size:30px;line-height:1.35;color:#C9CCD3')
TICK = ('<div style="flex:none;width:40px;height:40px;border-radius:50%;border:3px solid #FF7F22;display:flex;'
        'align-items:center;justify-content:center;color:#FF7F22;font-size:24px;font-weight:700;margin-top:2px">✓</div>')
MOCK = "position:absolute;left:1010px;width:760px"
FC = "background:#fff;border-radius:20px;padding:22px 28px;font-size:25px;line-height:1.35;color:#16181D"
SUB = "color:#5A6172;font-size:22px;margin-top:6px"
PILL = "float:right;border-radius:8px;padding:2px 12px;font-size:21px;font-weight:600"


def intro(p, label, title, rows, top=250):
    CARDS[f"{p}_label"] = page(f"""<div style="{IL};top:{top}px;font-size:26px;font-weight:700;letter-spacing:.12em;color:#FF7F22">{label}</div>""")
    CARDS[f"{p}_title"] = page(f"""<div style="{IL};top:{top + 50}px;font-size:64px;font-weight:700;letter-spacing:-0.03em;line-height:1.08;color:#fff">{title}</div>""")
    for i, (b, rest) in enumerate(rows):
        CARDS[f"{p}_row{i}"] = page(f"""<div style="{IL};top:{top + 250 + i * 120}px;{ROW}">{TICK}<div><b style="color:#fff">{b}</b>{rest}</div></div>""")


def mock_cards(p, items, top=260, step=170):
    for i, (title, right, sub, color) in enumerate(items):
        pill = f'<span style="{PILL};background:{color[0]};color:{color[1]}">{right}</span>' if right else ""
        CARDS[f"{p}_m{i}"] = page(f"""<div style="{MOCK};top:{top + i * step}px"><div style="{FC}"><b>{title}</b>{pill}<div style="{SUB}">{sub}</div></div></div>""")


ORANGE_P = ("#FFF1E8", "#E8601C")
GREEN_P = ("#DCFFF1", "#216E4E")
RED_P = ("#FFECEB", "#AE2E24")

# 1. Beyond the pull request
intro("b", "BEYOND THE PULL REQUEST", "AI writes code faster than anyone can test it",
      [("Suites from your specs", ", run every day"),
       ("Explorer agents", " map the whole app and find what nobody ticketed"),
       ("Customers' reports", " reproduced, fixed and answered")])
mock_cards("b", [("Test suite · Booking and membership", "Daily", "28 tests kept · Chrome, Firefox, Edge", ORANGE_P),
                 ("App map · movelark-web", "5 explorers", "55 screens · 25 problems found", ORANGE_P),
                 ("Support request · LARK-1", "Reproduced", "“I cancelled two days ahead and lost my credit”", RED_P)])

# 2. Explorer agents
intro("x", "EXPLORER AGENTS", "Up to five testers, spread across the app",
      [("Each takes a part of the app", ", signed in as your test account"),
       ("Never touch", ": payments, real messages, Change plan"),
       ("The map builds itself", ", screen by screen, problems included")])
XCHIP = "display:inline-block;margin:0 14px 16px 0;background:#fff;color:#16181D;border-radius:16px;padding:16px 22px;font-size:25px;font-weight:600"
CARDS["x_mock"] = page(f"""<div style="{MOCK};top:280px">""" + "".join(
    f'<div style="{XCHIP}"><span style="color:#E8601C">Explorer {i + 1}</span> · {s}</div>'
    for i, s in enumerate(["Schedule and classes", "My bookings and cancelling", "Membership", "Plans and pausing"])) +
    f"""<div style="margin-top:18px;{FC};background:#1b1d21;color:#d7dae0;font-family:Menlo,monospace;font-size:23px">
    <span style="color:#ff7b72">never touch</span> · payments and purchases<br><span style="color:#ff7b72">never touch</span> · messages to real people<br><span style="color:#ff7b72">never touch</span> · the Change plan button</div></div>""")

# 3. Real customers
intro("j", "REAL CUSTOMERS", "From a support request to a tested fix",
      [("Reproduced on the live site", ", with the recording"),
       ("Filed for developers", ", with the customer's checks"),
       ("The fix is tested", ", then support replies “fixed”")])
mock_cards("j", [("1 · Maya writes to support", None, "“I cancelled two days ahead and lost my credit”", ORANGE_P),
                 ("2 · Reproduced", "Recording", "Internal note on the request", RED_P),
                 ("3 · Bug for developers", "MOVE-7", "Her checks are its acceptance criteria", ORANGE_P),
                 ("4 · Fix tested and merged", "6 of 6 passed", "Drafted reply: “It's fixed”", GREEN_P)], top=230, step=160)

# 4. Setup
intro("s", "SET UP IN UNDER A MINUTE", "An account, a check, one step",
      [("A test account", " the browser signs in as"),
       ("Check my setup", ": how each pull request's app is reached"),
       ("One pipeline step", " that reports each preview")])
CARDS["s_mock"] = page(f"""<div style="{MOCK};top:330px;background:#1b1d21;border-radius:24px;padding:30px 34px;box-sizing:border-box;
  font-family:Menlo,monospace;font-size:23px;line-height:1.6;color:#d7dae0">
  <div style="color:#7d838c"># bitbucket-pipelines.yml, after your deploy</div>
  <div>- curl -X POST <span style="color:#e5c07b">$TESTNINJA_URL</span>/report/deployment \\</div>
  <div>&nbsp;&nbsp;-H "Authorization: Bearer <span style="color:#7ccf8a">$TESTNINJA_KEY</span>" \\</div>
  <div>&nbsp;&nbsp;-d '{{"url": "<span style="color:#7ccf8a">$PREVIEW_URL</span>", "commit": ...}}'</div></div>""")

# ---- Built on Atlassian (Part 4 modules)
CARDS["m_title"] = page("""<div style="position:absolute;left:0;right:0;top:150px;text-align:center"><div style="font-size:26px;font-weight:700;
  letter-spacing:.12em;color:#FF7F22">BUILT ON ATLASSIAN</div><div style="margin-top:14px;font-size:58px;font-weight:700;letter-spacing:-0.03em;color:#fff">
  Jira, Confluence and Jira Service Management</div></div>""")
MODS = [("confluence:contentAction", "Suite from a spec page"), ("jira:globalPage", "App map and suites"),
        ("jira:issuePanel", "Customer request panel"), ("jira:dashboardGadget", "Quality gadgets"),
        ("automation:actionProvider", "Run a suite from Automation"), ("macro", "Quality report in Confluence"),
        ("jira:projectPage", "TestNinja in every project"), ("Bitbucket merge check", "Gate on the tested commit")]
for i, (mod, name) in enumerate(MODS):
    x, y = 150 + (i % 4) * 412, 380 + (i // 4) * 250
    CARDS[f"m_card{i}"] = page(f"""<div style="position:absolute;top:{y}px;left:{x}px;width:388px;height:220px;box-sizing:border-box;
  background:#fff;border-radius:22px;padding:30px 28px"><div style="display:inline-block;font-family:Menlo,monospace;font-size:19px;font-weight:600;
  color:#E8601C;background:#FFF1E8;border-radius:9px;padding:5px 11px">{mod}</div><div style="margin-top:24px;font-size:32px;font-weight:700;
  letter-spacing:-0.015em;line-height:1.2;color:#16181D">{name}</div></div>""")

# ---- end card
CARDS["e_logo"] = page(f"""<div style="position:absolute;left:0;right:0;top:380px;display:flex;justify-content:center;
  align-items:center;gap:30px"><img src="file://{ICON}" style="width:118px;height:118px">
  <div style="font-size:112px;font-weight:700;letter-spacing:-0.05em;color:#fff">TestNinja</div></div>""")
CARDS["e_line"] = page("""<div style="position:absolute;left:0;right:0;top:560px;text-align:center;font-size:46px;
  font-weight:700;letter-spacing:-0.02em;color:#FF7F22">Every pull request, the whole app, every customer</div>""")
CARDS["e_chips"] = page(f"""<div style="position:absolute;left:0;right:0;top:680px;display:flex;justify-content:center;gap:18px">"""
  + "".join(f'<div style="{CHIP}">{t}</div>' for t in ["Jira", "Confluence", "Jira Service Management", "Bitbucket", "GitHub", "Rovo"])
  + "</div>")

# callout id -> (label, title, sub[, narrow]); filled in once the takes are in
CALLOUTS = {
    "spec": ("CONFLUENCE · PAGE ACTION", "Create a test suite from the spec", None),
    "explore": ("TEST SUITE", "It uses the app like a tester", "Watch it live, step by step"),
    "diff": ("SPEC VS APP", "Differences are flagged", "Gift cards: “next quarter” in the spec, a dead link in the app"),
    "kept": ("TEST SUITE", "Kept tests, grouped by flow", "Each marked with its latest result"),
    "run3": ("EVERY DAY", "Chrome, Firefox and Edge", "58 of 72 checks passed, 1 failed"),
    "suitepage": ("CONFLUENCE", "The suite's own page", "Brought up to date after every run"),
    "explorers": ("APP MAP", "Launch up to five explorers", "With things they never touch"),
    "live": ("EXPLORER 4 · LIVE", "Pausing a membership fails", None),
    "map": ("APP MAP", "55 screens, 25 problems", "And how much your tests cover"),
    "problems": ("PROBLEMS NOBODY TICKETED", "One click files a Jira bug", "With the evidence attached"),
    "giftbug": ("JIRA · MOVE-9", "Filed from the app map", None),
    "gaps": ("GAPS", "Controls no test has touched", "Pick them, and TestNinja writes the tests"),
    "covtests": ("TEST SUITE", "4 new tests for the gaps", "Kept, then run on their own"),
    "report": ("QUALITY REPORT", "Pass rate, failures, flaky checks", "Published to Confluence in one click"),
    "dash": ("JIRA DASHBOARD", "TestNinja gadgets", None),
    "request": ("JIRA SERVICE MANAGEMENT", "A customer's request", "Turned into steps and checks"),
    "repro": ("LIVE SITE", "Reproducing what she did", "Signed in as a test member"),
    "reproduced": ("REPRODUCED", "1 of 4 checks passed", "The recording starts at the failure"),
    "bug": ("JIRA · MOVE-7", "Her checks are the acceptance criteria", None),
    "fixpr": ("BITBUCKET", "The fix, tested against her checks", None),
    "fixres": ("TESTED AND MERGED", "6 of 6 passed", "Her 4 checks + 2 suite tests"),
    "reply": ("DRAFTED REPLY", "Edited and sent by the agent", None),
    "notes": ("INTERNAL NOTES", "Every step, on the request", None),
    "portal": ("CUSTOMER PORTAL", "Maya sees the answer", None),
    "notrepro": ("NOT REPRODUCED", "A reply asking for details", None),
    "acct": ("SETTINGS", "A test account", None),
    "check": ("CHECK MY SETUP", "How each pull request is reached", None),
    "ci": ("ONE PIPELINE STEP", "Reports each preview to TestNinja", None),
}


def add_callouts():
    for cid, (label, title, sub, *nar) in CALLOUTS.items():
        for pos in ("bl", "br", "tl", "tr"):
            CARDS[f"k_{cid}_{pos}"] = page(callout(label, title, sub, pos, narrow=True))


add_callouts()

# step tracker (overlays st_1..st_9, top left): rises in on the first shot of each step, then stays put
STEPS = ["Suite from the spec", "Explorer agents", "Problems nobody ticketed", "Coverage gaps", "Quality report",
         "A customer's request", "Bug, fix and test", "Reply to the customer", "Setup"]
for _i, _name in enumerate(STEPS, 1):
    CARDS[f"st_{_i}"] = page(f"""<div style="position:absolute;left:24px;top:20px;display:flex;align-items:center;gap:14px;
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
