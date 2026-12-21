"""Part 1 edit: the shot list. Each shot is timed to its narration lines (audio/lines.json), holds a beat after the
line, and frames its feature with a camera move, a highlight box and a callout card.
usage: python3 tools/cut.py [first_shot last_shot]   ->  renders/part1-video.mp4 + renders/part1-vo.json
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compose import render

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = json.load(open(f"{ROOT}/audio/lines.json"))
LEAD, TAIL = 0.15, 0.35


WORDS = json.load(open(f"{ROOT}/audio/lines-words.json"))


def wt(lid, word, n=0):
    """Time of a word inside a line (n-th exact match, case and punctuation ignored)."""
    hits = [t for w, t in WORDS[lid] if w.lower().strip(",.:'") == word.lower()]
    return hits[n]


def shot(name, src, t0, vo, cam=None, boxes=(), cards=(), speed=1, freeze=False, extra=0.0, gap=0.15, dur=None, **kw):
    """vo: line ids played back to back (gap s apart) from LEAD; duration covers them plus TAIL+extra unless dur is given.
    A line may run on into the next shot (give dur shorter than the line)."""
    t, plan = LEAD, []
    for lid in vo:
        plan.append((lid, round(t, 3)))
        t += L[lid] + gap
    if dur is None:
        dur = round(t - gap + TAIL + extra, 2)
    d = dict(name=name, src=src, t0=t0, dur=dur, speed=speed, freeze=freeze, cam=cam or [], vo=plan,
             boxes=[b if b[1] is not None else (b[0], dur, *b[2:]) for b in boxes],
             cards=[c if c[1] is not None else (c[0], dur, c[2]) for c in cards])
    d.update(kw)
    return d


E = None  # "until the end of the shot"
FULL = [(0, 1440, 810, 1.0)]  # every take is shown full frame, never zoomed (user, 20 Dec)

# title timing: three lines, the feature chips pop in on their words
I2 = round(0.4 + L["intro1"] + 0.25, 2)
I3 = round(I2 + L["intro2"] + 0.15, 2)
# ticket: the line starts on the board and runs over the opened ticket (ticketB starts TB s into the line)
TA = 3.55
TB = TA - 0.2
# comment scroll clip hi/P2C.mp4 (stitched, see tools/stitch.py + tools/scrollvid.py), line starts at 0.25
CW = lambda w, n=0: round(LEAD + wt("comment", w, n), 2)
CK = [round(CW("a") - 0.35, 2)]; CK.append(round(CK[0] + 1.0, 2))           # to the table
CK += [round(CW("then") - 0.5, 2)]; CK.append(round(CK[2] + 0.9, 2))       # to the blast radius
CK += [round(CW("how") - 0.25, 2)]; CK.append(round(CK[4] + 0.7, 2))       # to coverage, visual, accessibility
CK += [round(CW("each") - 0.45, 2)]; CK.append(round(CK[6] + 0.9, 2))      # to the failure
CEND = round(LEAD + L["comment"] + 0.5, 2)
# python3 tools/scrollvid.py P2S P2C {CEND} 0:570 {CK0}:570 {CK1}:1150 {CK2}:1150 {CK3}:2712 {CK4}:2712 {CK5}:3950 {CK6}:3950 {CK7}:5947
# Confluence report: one slow scroll (C from 0.5 s at 1.5x), the report line in four pieces on what they name
RSP, RT0 = 1.7, 0.5
SHOTS = [
    # 1. What TestNinja is
    dict(name="title", src=None, t0=0, dur=round(I3 + L["intro3"] + 0.6, 2), cam=[],
         vo=[("intro1", 0.4), ("intro2", I2), ("intro3", I3)],
         layers=[(0.15, 99, "t_logo", "rise"), (1.5, 99, "t_line1", "rise"), (I2, 99, "t_line2", "rise"),
                 (round(I2 + wt("intro2", "web"), 2), 99, "t_chip00", "rise"),
                 (round(I2 + wt("intro2", "every"), 2), 99, "t_chip01", "rise"),
                 (round(I3 + wt("intro3", "APIs"), 2), 99, "t_chip10", "rise"),
                 (round(I3 + wt("intro3", "AI"), 2), 99, "t_chip11", "rise"),
                 (round(I3 + wt("intro3", "visual"), 2), 99, "t_chip12", "rise"),
                 (round(I3 + wt("intro3", "countries") - 0.3, 2), 99, "t_chip13", "rise")]),
    dict(name="chapter", src=None, t0=0, dur=round(0.25 + L["stay"] + 0.6, 2), cam=[], xfade=0.4,
         vo=[("stay", 0.25)],
         layers=[(0.0, 99, "c_stay1", "rise"), (0.25, 99, "c_stay2", "rise"), (0.6, 99, "c_stay3", "rise")]),
    # 2. The ticket: opened from the board, read through, then the full description
    shot("ticketA", "J1", 2.2, ["ticket"], dur=TA, speed=1.25, xfade=0.4, cam=FULL,
         boxes=[(0.4, 3.1, 965, 1065, 1825, 1395)], cards=[(0.4, E, "k_ticket")]),
    shot("ticketB", "J1", 10.0, [], freeze=True, dur=round(LEAD + L["ticket"] - TA + 0.45, 2),
         cam=FULL,
         boxes=[(round(wt("ticket", "guests") - TB, 2), round(wt("ticket", "seven") - TB - 0.1, 2), 50, 505, 1720, 610),
                (round(wt("ticket", "seven") - TB, 2), round(wt("ticket", "two") - TB - 0.1, 2), 50, 722, 1720, 1188),
                (round(wt("ticket", "two") - TB, 2), round(wt("ticket", "the", 1) - TB - 0.05, 2), 50, 722, 1720, 788),
                (round(wt("ticket", "the", 1) - TB, 2), round(wt("ticket", "a", 0) - TB - 0.05, 2), 50, 786, 1720, 848),
                (round(wt("ticket", "a", 0) - TB, 2), round(wt("ticket", "the", 2) - TB - 0.05, 2), 50, 906, 1720, 1012),
                (round(wt("ticket", "the", 2) - TB, 2), round(wt("ticket", "quote") - TB - 0.25, 2), 50, 1018, 1720, 1076),
                (round(wt("ticket", "quote") - TB - 0.2, 2), E, 50, 1078, 1720, 1138)]),
    # 3. The pull request, the trigger, the live run
    shot("pr", "P1", 34.6, ["pr"], extra=0.2, xfade=0.3,
         cam=FULL,
         boxes=[(0.8, E, 1450, 650, 1775, 725)], cards=[(0.4, E, "k_pr")]),
    shot("trigger", "P1", 95.5, ["trigger"], extra=0.0,
         cam=FULL,
         boxes=[(0.8, round(LEAD + wt("trigger", "starts") - 0.1, 2), 330, 780, 2010, 960), (round(LEAD + wt("trigger", "starts"), 2), E, 330, 1035, 1250, 1120)],
         cards=[(0.6, E, "k_trigger")]),
    shot("live", "P1", 116.3, ["sandbox"], dur=5.1, cam=FULL,
         boxes=[(0.3, 2.1, 340, 1060, 780, 1112)], cards=[(0.3, 2.3, "k_live")]),
    shot("sandbox", "P1", 121.4, [], speed=1.4, dur=max(3.2, round(LEAD + L["sandbox"] - 5.1 + 0.4, 2)), cam=FULL,
         cards=[(0.2, E, "k_sandbox")]),
    shot("bug", "P1", 136.8, ["flex", "back", "bug"], speed=1.05, gap=0.2, extra=0.25, play=6.0, cam=FULL,
         boxes=[(0.8, 3.9, 2075, 1085, 2665, 1210), (4.3, E, 1120, 975, 1980, 1135), (6.6, E, 2075, 1090, 2665, 1160)],
         cards=[(6.4, E, "k_bug")]),
    # 4. The pull request comment (clean stitched scroll) and the merge check
    shot("comment", "P2C", 0, ["comment"], dur=CEND, xfade=0.3, cam=FULL,
         boxes=[(0.4, CK[0] - 0.05, 360, 700, 1340, 755), (CK[1] + 0.1, CK[2] - 0.05, 1460, 330, 1730, 1610), (CK[3] + 0.05, CK[4] - 0.05, 540, 330, 1860, 1530),
                (CK[5] + 0.05, CW("visual") - 0.05, 320, 350, 2060, 420), (CW("visual"), CW("accessibility") - 0.05, 320, 480, 2060, 545),
                (CW("accessibility"), CK[6] - 0.05, 320, 555, 2060, 620), (CK[7] + 0.05, E, 390, 500, 2080, 860)],
         cards=[(0.4, CK[2] - 0.05, "k_comment"), (CW("how"), E, "k_comment2")]),
    shot("new", "P4", 4, ["new"], freeze=True, extra=0.2,
         cam=FULL,
         boxes=[(0.3, E, 360, 1490, 1340, 1540), (0.9, E, 360, 1560, 1760, 1615)], cards=[(0.5, E, "k_new")]),
    shot("gate", "P2", 12.0, ["gate"], speed=1.0, extra=0.1, cam=FULL,
         boxes=[(0.4, E, 865, 270, 2030, 465)], cards=[(0.4, E, "k_gate")]),
    # 5. Into Jira from the comment, down to the TestNinja panel, then the report
    shot("jiraA", "K", 4.3, ["jira"], dur=1.75, xfade=0.3, cam=FULL,
         boxes=[(0.2, 1.3, 330, 760, 505, 812)]),
    shot("jiraB", "K", 6.7, [], dur=0.8, cam=FULL),
    shot("jiraC", "K", 15.0, [], speed=1.7, dur=2.95, cam=FULL),
    shot("panel", "P3", 1.0, [], dur=2.6, xfade=0.35,
         cam=FULL,
         boxes=[(1.8, E, 110, 700, 1760, 1000)], cards=[(0.6, E, "k_panel")]),
    shot("expected", "P3", 62, ["expected"], extra=0.25, cam=FULL,
         boxes=[(0.3, E, 200, 470, 970, 860), (1.6, E, 990, 470, 1770, 860)], cards=[(0.6, E, "k_expected")]),
    shot("recording", "P3", 19.6, ["recording"], speed=1.5, extra=0.3, cam=FULL, cards=[(0.4, E, "k_recording")]),
    shot("playback", "P3", 46.5, ["playback"], speed=1.1, dur=round(LEAD + L["playback"] + 0.45, 2), cam=FULL,
         boxes=[(0.3, 3.5, 260, 1140, 1020, 1250), (0.3, 3.5, 1130, 1080, 1600, 1190),
                (4.4, E, 260, 1000, 1020, 1115), (4.4, E, 1130, 1110, 1350, 1155)],
         cards=[(0.4, E, "k_playback")]),
    shot("analysis", "P3", 76, ["analysis"], extra=0.25, cam=FULL,
         boxes=[(0.4, E, 220, 490, 1720, 580)], cards=[(0.5, E, "k_analysis")]),
    shot("api", "P3", 88, ["api"], extra=0.15, cam=FULL,
         boxes=[(0.6, E, 300, 505, 1260, 660)], cards=[(1.2, E, "k_api")]),
    shot("line", "P3", 117, ["line"], extra=0.2, cam=FULL,
         boxes=[(0.5, E, 230, 772, 1720, 885), (1.4, E, 1360, 570, 1712, 610)], cards=[(1.0, E, "k_line")]),
    shot("spec", "P3", 129, ["spec"], extra=0.2, cam=FULL,
         boxes=[(0.5, E, 80, 455, 1780, 685)], cards=[(0.6, E, "k_spec")]),
    shot("visual", "P3", 151, ["visual"], speed=1.4, extra=0.25, cam=FULL, cards=[(0.5, E, "k_visual")]),
    shot("a11y", "P3", 175, ["a11y"], extra=0.25, cam=FULL,
         boxes=[(0.5, E, 60, 420, 1745, 720)], cards=[(0.6, E, "k_a11y")]),
    # 6. Every browser, other countries
    shot("rerun", "P4", 19.5, ["rerun"], speed=1.3, extra=0.1, xfade=0.3, cam=FULL,
         cards=[(0.5, E, "k_rerun")]),
    shot("browsers", "P4", 112, ["browsers"], speed=4.2, extra=0.1, cam=FULL, cards=[(0.6, E, "k_browsers")]),
    shot("safari", "P5", 20, ["safari"], freeze=True, extra=0.25, cam=FULL,
         boxes=[(0.4, E, 330, 905, 1700, 1140)], cards=[(0.8, E, "k_safari")]),
    shot("placesA", "P5", 35.0, ["places"], speed=1.8, dur=6.6, cam=FULL,
         boxes=[(2.0, 5.75, 270, 780, 940, 830)], cards=[(0.5, E, "k_places")]),
    shot("placesB", "P5", 90, [], freeze=True, dur=round(LEAD + L["places"] - 6.6 + 0.45, 2), cam=FULL,
         boxes=[(0.2, E, 322, 1163, 945, 1222), (round(LEAD + wt("places", "real") - 6.6, 2), E, 420, 1400, 2000, 1460)],
         cards=[(-1, E, "k_places")]),
    shot("currency", "P6", 29, ["currency"], speed=0.5, extra=0.3, cam=FULL,
         boxes=[(0.4, E, 270, 640, 840, 795)], cards=[(0.6, E, "k_currency")]),
    # 7. Connected
    shot("links", "P2", 40, ["links"], freeze=True, extra=round(3.6 - (LEAD + L["links"] + TAIL), 2), xfade=0.3,
         cam=FULL,
         boxes=[(0.4, E, 330, 1075, 1990, 1160)], cards=[(0.5, E, "k_links")]),
    dict(name="links2", src="P3", t0=4, freeze=True, dur=round(L["links"] - 3.6 + LEAD + TAIL + 0.2, 2), vo=[],
         speed=1, cam=FULL, boxes=[(0.2, 99, 80, 290, 1640, 440), (1.0, 99, 110, 620, 720, 690)],
         cards=[(0.3, 99, "k_links2")]),
    # 8. Fix, approve, merge (yesterday's takes T7/T8 of the same flow)
    shot("fix", "T7", 15, ["fix"], freeze=True, extra=0.25, xfade=0.3, cam=FULL,
         boxes=[(0.2, E, 690, 985, 1830, 1045)], cards=[(0.3, E, "k_fix")]),
    shot("retest", "T8", 3, ["retest"], freeze=True, extra=0.3, cam=FULL,
         boxes=[(0.4, E, 600, 520, 1520, 700)], cards=[(0.6, E, "k_pass")]),
    shot("approve", "T8", 41, ["approve"], freeze=True, extra=0.4, cam=FULL,
         boxes=[(0.4, E, 630, 1280, 1970, 1335), (1.2, E, 1755, 1175, 1975, 1215)], cards=[(0.5, E, "k_approve")]),
    shot("merged", "T8", 76, ["merged"], speed=5.5, play=3.4, extra=1.0,
         cam=FULL,
         boxes=[(3.45, E, 600, 440, 2230, 610), (3.45, E, 2320, 1110, 2830, 1295)], cards=[(3.0, E, "k_merged")]),
    # 9. The Confluence report, scrolled slowly (today's take C)
    dict(name="reportA", src="C", t0=0.5, speed=1.7, dur=7.35, xfade=0.3, cam=FULL,
         vo=[("rep1", 0.2), ("rep2", 3.55), ("rep3", 6.3)],
         boxes=[(3.0, 4.95, 950, 270, 2580, 800)], cards=[(0.4, 5.6, "k_report")]),
    dict(name="reportB", src="C", t0=13.0, speed=2.6, dur=4.2, cam=FULL, vo=[], boxes=[], cards=[]),
    dict(name="reportC", src="C", t0=23.9, speed=1.7, dur=5.4, cam=FULL, vo=[("rep4", 1.25)],
         boxes=[(0.1, 1.15, 830, 748, 2740, 875), (2.75, 99, 830, 470, 2740, 1060)],
         cards=[(0.1, 1.2, "k_row")]),
]

# step tracker (overlays s_1..s_10): rises in on the first shot of each step, then stays put
STEP_OF = {**dict.fromkeys(["ticketA", "ticketB"], 1), **dict.fromkeys(["pr", "trigger"], 2),
           **dict.fromkeys(["live", "sandbox", "bug"], 3), **dict.fromkeys(["comment", "new", "gate"], 4),
           **dict.fromkeys(["jiraA", "jiraB", "jiraC", "panel", "expected", "recording", "playback", "analysis", "api",
                            "line", "spec", "visual", "a11y"], 5),
           **dict.fromkeys(["rerun", "browsers", "safari"], 6), **dict.fromkeys(["placesA", "placesB", "currency"], 7),
           **dict.fromkeys(["links", "links2"], 8), **dict.fromkeys(["fix", "retest", "approve", "merged"], 9),
           **dict.fromkeys(["reportA", "reportB", "reportC"], 10)}
_prev = None
for _s in SHOTS:
    n = STEP_OF.get(_s["name"])
    if n:
        _s.setdefault("layers", []).append((0.25 if n != _prev else -1, 99, f"s_{n}", "rise"))
    _prev = n

# fitted box coordinates (tools/fitboxes.py), checked by eye on full-resolution crops (tools/boxcheck.py)
if os.path.exists(f"{ROOT}/renders/boxfit.json") and not os.environ.get("NO_BOXFIT"):
    _fit = json.load(open(f"{ROOT}/renders/boxfit.json"))
    for _s in SHOTS:
        _s["boxes"] = [(b[0], b[1], *_fit.get(f"{_s['name']}#{k}", b[2:])) for k, b in enumerate(_s.get("boxes", []))]


def main():
    shots = SHOTS
    if len(sys.argv) > 2:
        names = [s["name"] for s in SHOTS]
        shots = SHOTS[names.index(sys.argv[1]):names.index(sys.argv[2]) + 1]
    os.makedirs(f"{ROOT}/renders", exist_ok=True)
    tag = "" if shots is SHOTS else f"-{sys.argv[1]}-{sys.argv[2]}"
    render(shots, f"{ROOT}/renders/part1-video{tag}.mp4")
    t, vo = 0.0, []
    for s in shots:
        for lid, at in s["vo"]:
            vo.append((lid, round(t + at, 3)))
        t += s["dur"]
    json.dump({"duration": round(t, 2), "vo": vo}, open(f"{ROOT}/renders/part1-vo{tag}.json", "w"), indent=1)
    print("total", round(t, 1), "s")


if __name__ == "__main__":
    main()
