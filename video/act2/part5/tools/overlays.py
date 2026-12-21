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

# ---- chapter card
CARDS["c_1"] = page("""<div style="position:absolute;left:0;right:0;top:372px;text-align:center;font-size:30px;font-weight:700;
  letter-spacing:.12em;color:#FF7F22">BUILT INTO JIRA, CONFLUENCE AND ROVO</div>""")
CARDS["c_2"] = page("""<div style="position:absolute;left:0;right:0;top:428px;text-align:center;font-size:96px;font-weight:700;
  letter-spacing:-0.045em;color:#fff">Movelark</div>""")
CARDS["c_3"] = page("""<div style="position:absolute;left:0;right:0;top:560px;text-align:center;font-size:40px;font-weight:500;
  color:#A9ADB6">Where the team already works</div>""")
CARDS["c_4"] = page(f"""<div style="position:absolute;left:0;right:0;top:650px;display:flex;justify-content:center;gap:18px">"""
  + "".join(f'<div style="{CHIP}">{t}</div>' for t in ["Jira Automation", "Rovo", "Sprints", "Confluence", "Bitbucket"])
  + "</div>")

# ---- opening hub: TestNinja in the middle, wired to the six places this part shows
HUB_NODES = [  # (title, module chip, what it does, side, row)
    ("Jira Automation", "automation:actionProvider", "Run test suites from any rule", "l", 0),
    ("Rovo", "rovo:agent · rovo:skill", "Agents run tests and read results", "l", 1),
    ("Sprints", "jira:sprintAction", "Re-test every story at once", "l", 2),
    ("Confluence", "macro", "Live results on any page", "r", 0),
    ("Bitbucket", "bitbucket:repoPullRequestCard", "Approve on the pull request", "r", 1),
    ("Development panel", "devops:buildInfoProvider", "Every run shows as a build", "r", 2),
]
HUB_CX, HUB_CY = 960, 610
CARDS["h_label"] = page("""<div style="position:absolute;left:0;right:0;top:118px;text-align:center;font-size:26px;font-weight:700;
  letter-spacing:.12em;color:#FF7F22">BUILT INTO ATLASSIAN</div>""")
CARDS["h_title"] = page("""<div style="position:absolute;left:0;right:0;top:162px;text-align:center;font-size:60px;font-weight:700;
  letter-spacing:-0.03em;color:#fff">TestNinja works where your team does</div>""")
CARDS["h_center"] = page(f"""<div style="position:absolute;left:{HUB_CX - 150}px;top:{HUB_CY - 130}px;width:300px;height:260px;
  border-radius:32px;background:#16171a;border:2px solid #2c2e33;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px">
  <img src="file://{ICON}" style="width:110px;height:110px"><div style="font-size:40px;font-weight:700;letter-spacing:-0.03em;color:#fff">TestNinja</div></div>""")
for _i, (_t, _m, _w, _side, _row) in enumerate(HUB_NODES):
    _y = 330 + _row * 190
    _x = 110 if _side == "l" else 1330
    CARDS[f"h_n{_i}"] = page(f"""<div style="position:absolute;left:{_x}px;top:{_y}px;width:480px;box-sizing:border-box;background:#fff;
  border-radius:22px;padding:22px 26px"><div style="font-size:31px;font-weight:700;letter-spacing:-0.015em;color:#16181D">{_t}</div>
  <div style="margin-top:6px;font-size:23px;color:#5A6172">{_w}</div>
  <div style="margin-top:12px;display:inline-block;font-family:Menlo,monospace;font-size:18px;font-weight:600;color:#E8601C;background:#FFF1E8;border-radius:8px;padding:4px 10px">{_m}</div></div>""")
    # connector: from the card's inner edge to the centre tile's side
    _ey = _y + 82
    _x0, _x1 = (590, HUB_CX - 150) if _side == "l" else (HUB_CX + 150, 1330)
    _ya, _yb = (_ey, HUB_CY + (_row - 1) * 60) if _side == "l" else (HUB_CY + (_row - 1) * 60, _ey)
    CARDS[f"h_l{_i}"] = page(f"""<svg width="1920" height="1080" style="position:absolute;left:0;top:0">
  <path d="M{_x0} {_ya} C {(_x0 + _x1) / 2} {_ya}, {(_x0 + _x1) / 2} {_yb}, {_x1} {_yb}" stroke="#FF7F22" stroke-width="4" fill="none" stroke-linecap="round"/>
  <circle cx="{_x0 if _side == 'l' else _x1}" cy="{_ya if _side == 'l' else _yb}" r="7" fill="#FF7F22"/></svg>""")


# ---- feature intro slides (dark): text left, a mock on the right; layers rise one by one
IL = "position:absolute;left:150px;width:760px"
ROW = ('display:flex;gap:22px;align-items:flex-start;font-size:30px;line-height:1.35;color:#C9CCD3')
TICK = ('<div style="flex:none;width:40px;height:40px;border-radius:50%;border:3px solid #FF7F22;display:flex;'
        'align-items:center;justify-content:center;color:#FF7F22;font-size:24px;font-weight:700;margin-top:2px">✓</div>')
MOCK = "position:absolute;left:1010px;width:760px"
FC = "background:#fff;border-radius:20px;padding:22px 28px;font-size:25px;line-height:1.35;color:#16181D"
SUB = "color:#5A6172;font-size:22px;margin-top:6px"
PILL = "float:right;border-radius:8px;padding:2px 12px;font-size:21px;font-weight:600;font-family:Menlo,monospace"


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
GREY_P = ("#F1F2F4", "#44546F")

# Rovo: a skill and three actions any Rovo agent can call
intro("r", "ROVO", "Rovo agents can test with TestNinja",
      [("A skill", " that tells an agent when and how to test"),
       ("Three actions", ": create a suite, run it, read its results"),
       ("Rovo's own model", " picks the suite and calls them")])
mock_cards("r", [("Skill · test-suites", None, "Create, run and read test suites; test a work item", ORANGE_P),
                 ("Create a test suite", "CREATE", "From spec pages, work items and links", GREY_P),
                 ("Run a test suite", "TRIGGER", "On its own address, or staging or a preview", GREY_P),
                 ("Get test suite results", "GET", "Passed, failed, and what TestNinja saw", GREY_P)], top=230, step=160)

# callout id -> (label, title, sub)
CALLOUTS = {
    "auto": ("JIRA AUTOMATION", "A release gate in two steps", "Release created → run the smoke test on staging"),
    "release": ("JIRA RELEASES", "Create a release, the gate runs", None),
    "post": ("WHEN IT FINISHES", "TestNinja posts to the release", "One optional field in the same action"),
    "relpage": ("RELEASE 1.5", "The release says how staging did", "3 of 5 passed, failures named, report linked"),
    "rovo": ("ROVO · RELEASE TESTER", "Rovo picks the suite and runs it", "Through TestNinja's skill and actions"),
    "rovo2": ("ROVO", "Every test, read back by Rovo", "With the recording and what to fix"),
    "sprint": ("WHOLE SPRINT", "Every story, re-tested at once", "From the sprint's own menu"),
    "conf": ("CONFLUENCE MACRO", "Live results for a release", "Previewed before you insert"),
    "paste": ("PASTED LINK", "A recording link becomes live results", None),
    "preset": ("PRESETS", "Dark mode, German, signed-out viewer", "The same checks, another setup"),
    "approve": ("BITBUCKET", "Approve from the pull request card", "With a note, no trip to Jira"),
    "stale": ("NEW COMMIT", "Earlier approval no longer counts", "The new commit is tested again"),
    "dev": ("DEVELOPMENT PANEL", "Every run is a build", "With its test results"),
}


def add_callouts():
    for cid, (label, title, sub, *nar) in CALLOUTS.items():
        for pos in ("bl", "br", "tl", "tr"):
            CARDS[f"k_{cid}_{pos}"] = page(callout(label, title, sub, pos, narrow=True))


add_callouts()

# step tracker (overlays st_1..st_8, top left): rises in on the first shot of each step, then stays put
STEPS = ["Jira Automation", "Rovo agents", "Test the whole sprint", "Confluence", "Run presets",
         "Approve on the pull request", "A new push", "Development panel"]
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
