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

# Chapter card: "Stayloft" intro
CARDS["c_stay1"] = page("""<div style="position:absolute;left:0;right:0;top:372px;text-align:center;font-size:30px;font-weight:700;
  letter-spacing:.12em;color:#FF7F22">PART 1 · WEB</div>""")
CARDS["c_stay2"] = page("""<div style="position:absolute;left:0;right:0;top:428px;text-align:center;font-size:96px;font-weight:700;
  letter-spacing:-0.045em;color:#fff">Stayloft</div>""")
CARDS["c_stay3"] = page("""<div style="position:absolute;left:0;right:0;top:560px;text-align:center;font-size:40px;font-weight:500;
  color:#A9ADB6">A holiday-rental site. Tickets in Jira, code in Bitbucket, docs in Confluence.</div>""")


def add_callouts():
    C = CARDS
    C["k_ticket"] = page(callout("Jira · BOOK-142", "Flexible cancellation at checkout",
                                 "7 acceptance criteria: what “done” means", "br"))
    C["k_pr"] = page(callout("Bitbucket", "A developer opens the pull request", None, "br"))
    C["k_trigger"] = page(callout("Triggered automatically", "Reads BOOK-142, finds the preview, starts testing",
                                  "No clicks, no test scripts", "br"))
    C["k_sandbox"] = page(callout("Cloud sandbox", "A real browser, signed in as a test guest",
                                  "Watch it live while it tests", "br"))
    C["k_bug"] = page(callout("Bug found", "Back on Standard, the total is still <span class=num>$1,290</span>",
                              "The $45 line is gone. The price isn't.", "br"))
    C["k_comment"] = page(callout("Pull request comment", "Every criterion, passed or failed",
                                  "4 passed · 2 failed · 1 couldn't be checked", "tr"))
    C["k_new"] = page(callout("New in this PR", "Neither failure happens on main",
                              "So this pull request caused them", "tr"))
    C["k_gate"] = page(callout("Merge check", "TestNinja approval: not passed",
                               "Bitbucket warns before anyone merges", "bl"))
    C["k_jira"] = page(callout("Report in Jira", "The full report, on the ticket itself", None, "br"))
    C["k_expected"] = page(callout("Per criterion", "Expected vs. what actually happened", None, "br"))
    C["k_recording"] = page(callout("Recording", "Jumps straight to the failing moment", None, "br"))
    C["k_analysis"] = page(callout("Failure analysis", "Root cause, from the run's own events", None, "br"))
    C["k_api"] = page(callout("API checks", "Quote API says <span class=num>1245</span>. Checkout says <span class=num>1290</span>.",
                              None, "br"))
    C["k_line"] = page(callout("Names the line", "src/lib/pricing.js, line 24", "The total leaves out the cancellation fee", "br"))
    C["k_spec"] = page(callout("Confluence spec", "Flags spec sentences the app no longer matches", None, "br"))
    C["k_visual"] = page(callout("Visual changes", "Every page compared with main", None, "br"))
    C["k_a11y"] = page(callout("Accessibility", "WCAG 2.2 AA audit on every page", "0 new issues on this PR", "br"))
    C["k_rerun"] = page(callout("One comment", "Re-run on every browser and screen size", None, "br"))
    C["k_browsers"] = page(callout("Real browsers", "Chrome · Firefox · Edge · Safari on iPhone · tablet · phone",
                                   None, "br"))
    C["k_safari"] = page(callout("Only on Safari", "The deadline reads “Invalid Date”", None, "br"))
    C["k_places"] = page(callout("Run from anywhere", "Any test, from another country",
                                 "Here: Germany (Frankfurt) and Japan (Tokyo)", "tr"))
    C["k_currency"] = page(callout("Localization", "Listing in € and ¥. Checkout still in $.", None, "br"))
    C["k_links"] = page(callout("Connected", "Jira ↔ Bitbucket ↔ Confluence", None, "br"))
    C["k_links2"] = page(callout("Connected", "Test report and spec pages, linked on the ticket", None, "br"))
    C["k_fix"] = page(callout("Fix pushed", "Re-tested automatically on the new commit", None, "br"))
    C["k_pass"] = page(callout("All clear", "14 of 14 checks pass", "Including from Germany and Japan", "br"))
    C["k_approve"] = page(callout("Approval", "A reviewer approves the tested commit", None, "tr"))
    C["k_merged"] = page(callout("Merged", "TestNinja merge check passed", None, "br"))
    C["k_report"] = page(callout("Confluence", "One report for the whole epic",
                                 "Summary · results · failures · sign-off", "br"))
    C["k_playback"] = page(callout("Screen recording, in the ticket", "Flexible, then Standard: the total stays <span class=num>$1,290</span>",
                                   "The exact moment the bug happens", "br"))
    C["k_row"] = page(callout("Results", "BOOK-142: passed, 14 of 14 checks", None, "br"))
    C["k_scope"] = page(callout("Also on the ticket", "What's out of scope, and the test stay to use", None, "br"))
    C["k_live"] = page(callout("Pull request comment", "“Watch TestNinja test it live”", "One click opens the live run", "br"))
    C["k_comment2"] = page(callout("Also in the comment", "Blast radius · coverage · visual · accessibility",
                                   "And every failure, with its screenshot", "br"))
    C["k_panel"] = page(callout("Report in Jira", "Needs work: 4 of 7 criteria passed", "On the ticket, in the TestNinja panel", "br"))

STEPS = ["The ticket", "Pull request opened", "Live test run", "Results on the pull request", "Full report in Jira",
         "Every browser and screen", "Other countries", "Everything linked", "Fix, approve, merge", "Confluence report"]


def add_steps():
    """Step tracker, top left: which part of the flow we're in (step n of 10)."""
    for i, name in enumerate(STEPS, 1):
        CARDS[f"s_{i}"] = page(f"""<div style="position:absolute;left:24px;top:20px;display:flex;align-items:center;gap:14px;
  background:#fff;border-radius:14px;padding:10px 20px 10px 12px;box-shadow:0 1px 2px rgba(9,30,66,.10),0 8px 24px rgba(9,30,66,.16)">
  <div style="width:36px;height:36px;border-radius:10px;background:#F94E1C;color:#fff;font-size:20px;font-weight:800;
    display:flex;align-items:center;justify-content:center">{i}</div>
  <div style="display:flex;flex-direction:column;line-height:1.1">
    <div style="font-size:13px;font-weight:700;letter-spacing:.09em;color:#F94E1C;text-transform:uppercase">Step {i} of {len(STEPS)}</div>
    <div style="font-size:22px;font-weight:700;color:#16181D;letter-spacing:-0.01em">{name}</div></div></div>""")


add_callouts()
add_steps()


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
