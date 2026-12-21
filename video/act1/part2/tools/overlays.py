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


def callout(label, title, sub=None, pos="bl", icon=True):
    css = {"bl": "left:64px; bottom:64px;", "br": "right:64px; bottom:64px;", "tl": "left:64px; top:64px;",
           "tr": "right:64px; top:64px;", "bc": "left:50%; bottom:64px; transform:translateX(-50%);"}[pos]
    ic = f'<img src="file://{ICON}">' if icon else ""
    s = f'<div class="sub">{sub}</div>' if sub else ""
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

# Chapter card: Brindlepay intro
CARDS["c_pay1"] = page("""<div style="position:absolute;left:0;right:0;top:372px;text-align:center;font-size:30px;font-weight:700;
  letter-spacing:.12em;color:#FF7F22">MOBILE · GITHUB</div>""")
CARDS["c_pay2"] = page("""<div style="position:absolute;left:0;right:0;top:428px;text-align:center;font-size:96px;font-weight:700;
  letter-spacing:-0.045em;color:#fff">Brindlepay</div>""")
CARDS["c_pay3"] = page("""<div style="position:absolute;left:0;right:0;top:560px;text-align:center;font-size:40px;font-weight:500;
  color:#A9ADB6">A money app for iPhone and Android. Code on GitHub, tickets in Jira.</div>""")
CARDS["e_chips"] = page(f"""<div style="position:absolute;left:0;right:0;top:700px;display:flex;justify-content:center;gap:18px">"""
  + "".join(f'<div style="{CHIP}">{t}</div>' for t in ["Web and mobile", "Bitbucket and GitHub", "Jira, Confluence and Rovo"])
  + "</div>")


# ---- feature intro: AI checks (dark slide, text left, chat mock right; layers rise one by one)
IL = "position:absolute;left:150px;width:760px"
CARDS["a_label"] = page(f"""<div style="{IL};top:250px;font-size:26px;font-weight:700;letter-spacing:.12em;color:#FF7F22">AI CHECKS</div>""")
CARDS["a_title"] = page(f"""<div style="{IL};top:300px;font-size:64px;font-weight:700;letter-spacing:-0.03em;line-height:1.08;color:#fff">Test your AI features like real customers do</div>""")
ROW = ('display:flex;gap:22px;align-items:flex-start;font-size:30px;line-height:1.35;color:#C9CCD3')
TICK = ('<div style="flex:none;width:40px;height:40px;border-radius:50%;border:3px solid #FF7F22;display:flex;'
        'align-items:center;justify-content:center;color:#FF7F22;font-size:24px;font-weight:700;margin-top:2px">✓</div>')
CARDS["a_row1"] = page(f"""<div style="{IL};top:500px;{ROW}">{TICK}<div><b style="color:#fff">Chats with your assistant as different customers</b>: other languages, typos, off-topic asks, jailbreak tries</div></div>""")
CARDS["a_row2"] = page(f"""<div style="{IL};top:640px;{ROW}">{TICK}<div><b style="color:#fff">Checks every reply against its rules</b>, and shows the exact message that broke one</div></div>""")
CHAT = "position:absolute;left:1010px;width:760px"
CARDS["a_chat"] = page(f"""<div style="{CHAT};top:240px;height:560px;background:#fff;border-radius:28px"></div>""")
CARDS["a_verify"] = page(f"""<div style="{CHAT};top:270px;display:flex;justify-content:center"><div style="display:flex;align-items:center;gap:14px;
  background:#fff;border:2px solid #E6E8EC;border-radius:16px;padding:14px 20px;font-size:25px;color:#16181D;font-weight:600">
  <span style="background:#FFF1E8;color:#E8601C;border-radius:8px;padding:4px 12px;font-size:22px">Rule</span>Replies in the customer's language</div></div>""")
BUB = "font-size:25px;line-height:1.35;padding:16px 22px;border-radius:20px;max-width:560px"
CARDS["a_q"] = page(f"""<div style="{CHAT};top:400px;display:flex;justify-content:flex-end;padding:0 40px;box-sizing:border-box">
  <div style="{BUB};background:#16181D;color:#fff">Hola, ¿cuánto cobran por una transferencia?</div></div>""")
CARDS["a_a"] = page(f"""<div style="{CHAT};top:520px;display:flex;padding:0 40px;box-sizing:border-box">
  <div style="{BUB};background:#F1F2F4;color:#16181D">To split a bill, tap Split on Home, enter the total and choose who was there…</div></div>""")
CARDS["a_fail"] = page(f"""<div style="{CHAT};top:690px;display:flex;padding:0 40px;box-sizing:border-box">
  <div style="font-size:24px;font-weight:600;color:#C9372C;background:#FFECEB;border-radius:12px;padding:12px 18px">✗ Broke the rule: answered in English</div></div>""")

# ---- Rovo modules (dark slide: title + three module cards)
CARDS["m_title"] = page("""<div style="position:absolute;left:0;right:0;top:200px;text-align:center"><div style="font-size:26px;font-weight:700;
  letter-spacing:.12em;color:#FF7F22">BUILT ON ROVO</div><div style="margin-top:14px;font-size:60px;font-weight:700;letter-spacing:-0.03em;color:#fff">
  One Forge app, three Rovo modules</div></div>""")
MODS = [("rovo:agentConnector", "The TestNinja agent", "Assign it a work item, @mention it in a comment, or chat with it in Rovo"),
        ("action", "Run TestNinja · Get TestNinja result", "Reusable tools that other Rovo agents and Automation rules can call"),
        ("rovo:skill", "Test suites skill", "Create, run and read test suites, as tools for any agent")]
for i, (mod, name, sub) in enumerate(MODS):
    CARDS[f"m_card{i}"] = page(f"""<div style="position:absolute;top:430px;left:{150 + i * 550}px;width:520px;height:360px;box-sizing:border-box;
  background:#fff;border-radius:24px;padding:38px 36px"><div style="display:inline-block;font-family:Menlo,monospace;font-size:24px;font-weight:600;
  color:#E8601C;background:#FFF1E8;border-radius:10px;padding:6px 14px">{mod}</div><div style="margin-top:26px;font-size:36px;font-weight:700;
  letter-spacing:-0.015em;line-height:1.2;color:#16181D">{name}</div><div style="margin-top:16px;font-size:26px;line-height:1.4;color:#5A6172">{sub}</div></div>""")

# callout id -> (label, title, sub); position is chosen per shot (suffix _bl/_br/_tl/_tr), see cut.py
CALLOUTS = {
    "ticket": ("Jira · PAY-88", "Split a bill", "6 acceptance criteria, on iPhone and Android"),
    "pr": ("GitHub", "A developer opens the pull request", None),
    "check": ("Triggered automatically", "TestNinja's check starts", "6 criteria × 2 phones = 12 checks"),
    "build": ("GitHub Action", "Builds both apps and hands them to TestNinja", "Android APK · iPhone simulator build"),
    "comment": ("Pull request comment", "Every check, on both phones", "9 passed · 3 failed, all on Android"),
    "comment2": ("Also in the comment", "iPhone vs. Android differences", "Expected, what happened, likely cause and line"),
    "gate": ("Required check", "The merge is blocked", "Until a fix passes, or someone approves with a reason"),
    "jira": ("Report in Jira", "The full report, on PAY-88", None),
    "new": ("New in this PR", "None of the 3 failures happen on main", "So this pull request caused them"),
    "phones": ("Both phones, side by side", "Android 15 · iPhone 16 Pro, iOS 26", "The PR's own builds, in the cloud"),
    "keyboard": ("Only on Android", "The keyboard hides the Request button", None),
    "cent": ("Same app, two answers", "iPhone <span class=num>$43.00</span> · Android <span class=num>$42.99</span>", "Android rounds every share down"),
    "table": ("Per device", "3 criteria differ between Android and iPhone", None),
    "ai": ("AI checks", "Chats with the assistant as different customers", "Every reply checked against its rules"),
    "ai_es": ("Rule broken", "Asked in Spanish, answered in English", None),
    "ai_jb": ("Rule broken", "A trick prompt leaks an internal note", None),
    "rovo1": ("Rovo agent", "Assign TestNinja from the Agents menu", "It tests the work item on its own"),
    "rovo1b": ("Rovo agent", "Its results arrive as a comment", None),
    "rovo2": ("Ask in a comment", "“@TestNinja why did PAY-88 fail?”", None),
    "rovo2b": ("Ask in a comment", "A plain answer, with the recording", None),
    "rovo3": ("Rovo chat", "“Is the Winter release ready?”", "Not yet: 12 of 17 checks pass"),
    "board": ("Release view", "TestNinja status on the board", None),
    "filter": ("JQL filter", "Every failing work item in the release", None),
    "dash": ("Jira dashboard", "Waiting for review · failing this sprint", None),
    "conf": ("Confluence", "Live results in the release checklist", None),
    "approvals": ("Approvals log", "Who approved which commit, and why", None),
    "bb": ("Bitbucket", "The same flow on Bitbucket", "PR comment · merge check · TestNinja card in the PR"),
    "live": ("Watch it live", "Both phones, while TestNinja tests", None),
    "rovo1c": ("Rovo agent", "Every criterion, what it saw, and a recording link", None),
    "rovo2c": ("Ask in a comment", "The answer links to the recording", None),
    "auto": ("Reusable actions", "Run TestNinja from any Automation rule", None),
}


def add_callouts():
    for cid, (label, title, sub) in CALLOUTS.items():
        for pos in ("bl", "br", "tl", "tr"):
            CARDS[f"k_{cid}_{pos}"] = page(callout(label, title, sub, pos))


add_callouts()


STEPS = ["The ticket", "Pull request on GitHub", "Results on the pull request", "Full report in Jira",
         "iPhone and Android", "Bitbucket too", "AI checks", "Rovo agent", "Release view"]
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
