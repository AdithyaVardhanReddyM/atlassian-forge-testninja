"""Part 4 edit: the shot list (Movelark on Bitbucket: beyond the pull request).
Every take plays full frame (no camera moves). Boxes and cards are timed to the narration's words.
usage: python3 tools/cut.py [first_shot last_shot]   ->  renders/part4-video.mp4 + renders/part4-vo.json
Box coordinates are in source px of the 2880x1620 takes in hi/.
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compose import render

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = json.load(open(f"{ROOT}/audio/lines.json"))
WORDS = json.load(open(f"{ROOT}/audio/lines-words.json"))
LEAD, TAIL = 0.25, 0.55
E = 99  # "until the end of the shot"


def wt(lid, word, n=0, at=LEAD):
    """Time of a word in a line that starts at `at` in its shot (n-th match, case and punctuation ignored)."""
    hits = [t for w, t in WORDS[lid] if w.lower().strip(",.:'?$") == word.lower().strip("$")]
    return round(at + hits[n], 2)


def shot(name, src, t0, vo=(), dur=None, speed=1, freeze=False, boxes=(), cards=(), extra=0.0, xfade=0.0, at=LEAD, **kw):
    plan, t = [], at
    for lid in vo:
        plan.append((lid, round(t, 3)))
        t += L[lid] + 0.25
    if dur is None:
        dur = round(t - 0.25 + TAIL + extra, 2)
    d = dict(name=name, src=src, t0=t0, dur=dur, speed=speed, freeze=freeze, cam=[], vo=plan,
             boxes=[(a, min(b, dur), *r) for a, b, *r in boxes], cards=[(a, min(b, dur), c) for a, b, c in cards],
             xfade=xfade)
    d.update(kw)
    return d



WT = lambda lid, w, n=0: wt(lid, w, n, at=0.0)


def card_slide(name, vo, pre, layers, extra=1.0):
    """A dark infographic: `layers` are (word_or_time, overlay_id); a word appears when the narration says it."""
    lay = []
    for k, oid in layers:
        t = k if isinstance(k, (int, float)) else round(0.4 + WT(vo, k) - 0.15, 2)
        lay.append((t, 99, oid, "rise"))
    return dict(name=name, src=None, t0=0, dur=round(0.4 + L[vo] + extra, 2), cam=[], xfade=0.5, vo=[(vo, 0.4)], layers=lay)


def k(cid, pos="tr", t=0.4):
    return [(t, E, f"k_{cid}_{pos}")]


def kc(cid, pos="tr"):
    return [(-1, E, f"k_{cid}_{pos}")]


def slide(name, vo, layers, extra):
    lay = []
    for kk, oid in layers:
        t = kk if isinstance(kk, (int, float)) else round(0.4 + WT(vo, kk) - 0.15, 2)
        lay.append((t, 99, oid, "rise"))
    return dict(name=name, src=None, t0=0, dur=round(0.4 + L[vo] + extra, 2), cam=[], xfade=0.5, vo=[(vo, 0.4)], layers=lay)


SHOTS = [
    # Chapter card
    dict(name="chapter", src=None, t0=0, dur=round(0.35 + L["chap"] + 1.2, 2), cam=[], vo=[("chap", 0.35)],
         layers=[(0.0, 99, "c_1", "rise"), (0.25, 99, "c_2", "rise"), (0.6, 99, "c_3", "rise"), (1.2, 99, "c_4", "rise")]),
    # Beyond the pull request
    slide("beyond", "beyond", [(0.0, "b_label"), (0.25, "b_title"), ("whole", "b_row0"), ("whole", "b_m0"),
                                ("app", "b_row1"), ("app", "b_m1"), ("customers", "b_row2"), ("customers", "b_m2")], 2.6),
    # 1. A suite from the Confluence spec
    shot("specA", "T1", 6.0, ["spec"], dur=4.6, speed=1.5, xfade=0.4, boxes=[(2.7, 3.75, 1820, 625, 2400, 690)], cards=k("spec", "bl")),
    shot("specB", "T1", 13.5, [], dur=4.4, speed=2.5, boxes=[(3.7, E, 1640, 880, 1925, 945)], cards=kc("spec", "bl")),
    shot("specC", "T1", 27.0, [], dur=2.4, cards=kc("spec", "bl")),
    shot("exploreA", "T1", 46.0, ["explore"], dur=3.6, speed=2, xfade=0.3, cards=k("explore")),
    shot("exploreB", "T1", 72.0, [], dur=4.5, speed=4, cards=kc("explore")),
    shot("exploreC", "T2", 6.0, [], dur=3.4, speed=3, cards=kc("explore")),
    shot("keptA", "T3b", 6.0, ["kept1", "kept2"], dur=4.2, speed=1.5, xfade=0.3, cards=k("kept", "tr", 3.6)),
    shot("keptB", "T3b", 14.0, [], dur=5.0, speed=2.6, cards=kc("kept")),
    shot("diffA", "T3b", 32.0, ["diff"], dur=4.0, xfade=0.25, cards=k("diff", "br")),
    shot("diffB", "T3b", 37.0, [], freeze=True, dur=round(LEAD + L["diff"] + TAIL + 0.6 - 4.0, 2),
         boxes=[(0.3, E, 330, 380, 2560, 455)], cards=kc("diff", "br")),
    shot("run3A", "T3b", 40.5, ["run3"], dur=3.4, xfade=0.25, cards=k("run3")),
    shot("run3B", "T3b", 52.5, [], dur=round(LEAD + L["run3"] + TAIL + 0.8 - 3.4, 2),
         boxes=[(0.3, E, 320, 570, 1960, 770), (1.1, E, 320, 800, 700, 885)], cards=kc("run3")),
    shot("suitepageA", "T15", 1.0, ["suitepage"], dur=4.0, xfade=0.3, boxes=[(0.4, 3.2, 1355, 490, 1650, 548)]),
    shot("suitepageB", "T15", 12.0, [], dur=4.6, speed=1.5, boxes=[(0.5, E, 1070, 500, 2390, 635)], cards=k("suitepage", "tr", 0.3)),
    # 2. Explorer agents
    slide("xcard", "xcard", [(0.0, "x_label"), (0.25, "x_title"), ("rest", "x_row0"), ("rest", "x_mock"),
                              ("sends", "x_row1"), ("agents", "x_row2")], 3.4),
    shot("explA", "T4b", 9.0, ["explorers"], dur=3.6, xfade=0.4, boxes=[(0.3, 2.8, 2285, 380, 2570, 452)], cards=k("explorers", "bl")),
    shot("explB", "T4b", 28.0, [], dur=4.0, speed=2.5, cards=kc("explorers", "bl")),
    shot("explC", "T4b", 39.0, [], dur=2.8, boxes=[(0.3, E, 1830, 1200, 2545, 1440)], cards=kc("explorers", "bl")),
    shot("explD", "T4b", 46.0, [], dur=2.2, cards=kc("explorers", "bl")),
    shot("explE", "T4b", 54.0, [], dur=2.5, speed=4.8, cards=kc("explorers", "bl")),
    shot("liveA", "T4b", 132.0, ["live"], dur=7.0, speed=2.5, xfade=0.3, cards=k("live")),
    shot("liveB", "T4b", 150.0, [], dur=2.8, boxes=[(0.3, E, 450, 1080, 1060, 1140)], cards=kc("live")),
    shot("mapA", "T4b", 186.0, ["map"], dur=3.0, xfade=0.3, boxes=[(0.3, E, 1835, 870, 2530, 965)], cards=k("map", "bl")),
    shot("mapB", "T8", 1.0, [], dur=3.4, xfade=0.3, boxes=[(0.3, E, 310, 605, 2560, 800)], cards=kc("map", "bl")),
    shot("probA", "T8", 12.0, ["problems"], dur=4.4, speed=1.5, xfade=0.3, cards=k("problems", "bl")),
    shot("probB", "T8", 24.0, [], dur=3.4, boxes=[(0.3, E, 1965, 940, 2555, 1210)], cards=kc("problems", "bl")),
    shot("probC", "T8", 38.0, [], dur=4.6, speed=1.7, cards=kc("problems", "bl")),
    shot("probD", "T8", 49.0, [], dur=2.4, boxes=[(0.2, E, 1985, 1310, 2530, 1485)], cards=kc("problems", "bl")),
    shot("giftA", "T14", 13.0, ["gift"], dur=3.6, speed=2.5, xfade=0.3, cards=k("giftbug", "br", 3.0)),
    shot("giftB", "T14", 38.0, [], dur=3.4, boxes=[(0.3, E, 40, 150, 1230, 220)], cards=kc("giftbug", "br")),
    # 3. Coverage gaps
    shot("gapsA", "T8", 58.0, ["gaps"], dur=3.0, speed=3, xfade=0.3, cards=k("gaps", "bl")),
    shot("gapsB", "T8", 74.0, [], dur=2.5, speed=1.6, cards=kc("gaps", "bl")),
    shot("gapsC", "T8", 84.0, [], dur=3.0, speed=3.4, cards=kc("gaps", "bl")),
    shot("gapsD", "T8", 95.5, [], freeze=True, dur=2.2, boxes=[(0.2, E, 1955, 775, 2560, 1340)], cards=kc("gaps", "bl")),
    shot("gapsE", "T8", 98.0, [], dur=2.8, speed=3.6, cards=kc("gaps", "bl")),
    shot("gapsF", "T8", 122.0, [], dur=1.9, cards=kc("gaps", "bl")),
    shot("covA", "T12", 4.0, ["covtests"], dur=2.6, xfade=0.3, boxes=[(0.3, E, 310, 890, 2565, 1490)], cards=k("covtests")),
    shot("covB", "T12", 10.0, [], dur=2.0, boxes=[(0.2, 1.6, 2390, 905, 2565, 975)], cards=kc("covtests")),
    shot("covC", "T12", 34.0, [], dur=2.6, speed=3.4, cards=kc("covtests")),
    shot("covD", "T12", 47.5, [], dur=1.8, cards=kc("covtests")),
    # 4. Quality report and dashboard
    shot("repA", "T16", 1.0, ["report"], dur=3.0, xfade=0.3, boxes=[(0.4, E, 310, 480, 2575, 945)], cards=k("report", "tr")),
    shot("repB", "T16", 6.0, [], dur=3.3, speed=3, cards=kc("report", "tr")),
    shot("repC", "T16", 28.0, [], dur=3.0),
    shot("repD", "T16", 33.0, [], dur=2.0, boxes=[(0.2, E, 1975, 380, 2565, 450)]),
    shot("repE", "T16", 40.0, [], dur=3.6, speed=1.8, cards=k("report", "tr", 0.3)),
    shot("dash", "T17b", 1.0, ["dash"], dur=4.6, xfade=0.3, boxes=[(0.5, E, 50, 215, 1435, 1140)], cards=k("dash", "br")),
    # 5. Real customers
    slide("jcard", "jcard", [(0.0, "j_label"), (0.25, "j_title"), (0.9, "j_row0"), (0.9, "j_m0"), (1.7, "j_m1"),
                              (1.7, "j_row1"), (2.5, "j_m2"), (3.3, "j_row2"), (3.3, "j_m3")], 4.8),
    shot("reqA", "T5", 2.5, ["request"], dur=3.6, xfade=0.4, cards=k("request")),
    shot("reqB", "T5", 12.0, [], dur=3.0, boxes=[(0.3, E, 60, 590, 1775, 785)], cards=kc("request")),
    shot("reqC", "T5", 36.0, [], dur=4.2, speed=2.4, cards=kc("request")),
    shot("reqD", "T5", 50.0, [], dur=3.0, boxes=[(0.2, E, 85, 810, 1760, 1080), (0.9, E, 85, 1175, 1760, 1400)], cards=kc("request")),
    shot("reproA", "T5", 62.0, ["repro"], dur=2.6, xfade=0.25, cards=k("repro")),
    shot("reproB", "T5", 95.0, [], dur=6.0, speed=2, cards=kc("repro")),
    shot("rdA", "T6b", 20.0, ["reproduced"], dur=3.0, xfade=0.3, boxes=[(0.3, E, 70, 490, 1735, 730)], cards=k("reproduced")),
    shot("rdB", "T6b", 30.0, [], dur=2.6, cards=kc("reproduced")),
    shot("rdC", "T6b", 36.5, [], dur=9.4, speed=1.4, cards=kc("reproduced")),
    shot("bugA", "T6b", 66.0, ["bug"], dur=3.6, speed=2, xfade=0.3, cards=k("bug")),
    shot("bugB", "T6b", 82.0, [], dur=4.4, speed=2, cards=kc("bug")),
    shot("bugC", "T6b", 96.0, [], dur=3.2, boxes=[(0.3, E, 40, 865, 1300, 1080), (0.9, E, 40, 740, 350, 790)], cards=kc("bug")),
    shot("fixA", "T7", 6.0, ["fixpr"], dur=3.4, xfade=0.3, boxes=[(0.3, E, 40, 1478, 1480, 1560)], cards=k("fixpr")),
    shot("fixB", "T7", 14.0, [], dur=3.0, cards=kc("fixpr")),
    shot("fixC", "T7", 48.0, [], dur=3.4, boxes=[(0.3, E, 240, 1235, 2080, 1530)], cards=kc("fixpr")),
    shot("resA", "T9b", 0.5, ["fixres"], dur=2.6, xfade=0.3, cards=k("fixres")),
    shot("resB", "T9b", 3.1, [], dur=4.6, speed=1.3, cards=kc("fixres")),
    shot("resC", "T9b", 13.0, [], dur=5.4, boxes=[(0.3, E, 260, 765, 2085, 1450), (1.6, E, 260, 1485, 2050, 1565),
                                                    (2.8, E, 2170, 970, 2830, 1215)], cards=kc("fixres")),
    shot("replyA", "T10", 20.0, ["reply"], dur=3.0, xfade=0.3, boxes=[(0.3, E, 60, 955, 1775, 1445)], cards=k("reply")),
    shot("replyB", "T10", 32.0, [], dur=4.0, speed=1.5, cards=kc("reply")),
    shot("replyC", "T10", 43.0, [], dur=2.8, boxes=[(0.2, E, 70, 945, 1785, 1210)], cards=kc("reply")),
    shot("notesA", "T10", 63.0, ["notes"], dur=3.0, xfade=0.3, cards=k("notes")),
    shot("notesB", "T10", 72.0, [], dur=4.8, boxes=[(0.3, E, 55, 1015, 1790, 1600)], cards=kc("notes")),
    shot("portal", "T11", 8.5, ["portal"], dur=4.2, xfade=0.3, boxes=[(0.8, E, 560, 970, 1740, 1320)], cards=k("portal")),
    shot("nrA", "T13", 4.0, ["notrepro"], dur=4.6, speed=2, xfade=0.3, cards=k("notrepro")),
    shot("nrB", "T13", 16.0, [], dur=3.4, boxes=[(0.3, E, 70, 560, 1785, 1235)], cards=kc("notrepro")),
    # 6. Setup
    slide("scard", "scard", [(0.0, "s_label"), (0.25, "s_title"), (0.9, "s_row0"), (1.7, "s_row1"), (2.5, "s_row2"),
                              (2.5, "s_mock")], 4.4),
    shot("setA", "T18", 0.5, ["setup"], dur=2.8, xfade=0.4, boxes=[(0.3, E, 560, 955, 2325, 1065)], cards=k("acct", "tr")),
    shot("setB", "T18", 61.0, [], dur=2.4, boxes=[(0.2, 1.8, 2045, 265, 2335, 335)]),
    shot("setC", "T18", 70.0, [], dur=3.0, boxes=[(0.3, E, 550, 870, 2330, 1560)], cards=k("check", "tr", 0.3)),
    shot("setD", "T18", 84.0, [], dur=2.0, speed=1.8, cards=[(0.2, E, "k_ci_tr")]),
    shot("setE", "T18", 92.0, [], dur=3.2, boxes=[(0.3, E, 580, 995, 2330, 1455)], cards=kc("ci", "tr")),
    # End card
    dict(name="end", src=None, t0=0, dur=round(0.4 + L["outro"] + 2.4, 2), cam=[], xfade=0.5, vo=[("outro", 0.4)],
         layers=[(0.3, 99, "e_logo", "rise"), (1.2, 99, "e_line", "rise"), (2.0, 99, "e_chips", "rise")]),
]


def main():
    shots = SHOTS
    if len(sys.argv) > 2:
        names = [s["name"] for s in SHOTS]
        shots = SHOTS[names.index(sys.argv[1]):names.index(sys.argv[2]) + 1]
    os.makedirs(f"{ROOT}/renders", exist_ok=True)
    tag = "" if shots is SHOTS else f"-{sys.argv[1]}-{sys.argv[2]}"
    render(shots, f"{ROOT}/renders/part4-video{tag}.mp4")
    t, vo = 0.0, []
    for s in shots:
        for lid, at in s["vo"]:
            vo.append((lid, round(t + at, 3)))
        t += s["dur"]
    json.dump({"duration": round(t, 2), "vo": vo}, open(f"{ROOT}/renders/part4-vo{tag}.json", "w"), indent=1)
    print("total", round(t, 1), "s")


if __name__ == "__main__":
    main()
