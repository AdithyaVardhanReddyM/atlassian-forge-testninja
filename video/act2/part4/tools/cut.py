"""Part 4 edit: the shot list (Movelark on Bitbucket: beyond the pull request).
Every take plays full frame (no camera moves). Boxes and cards are timed to the narration's words.
v2 (tight): pauses capped and the voice at 1.2x (tools/lines.py), shorter holds, faster dead stretches, the new app map
take (T8b) and the patched explorer and gift-card takes (T4p, T14p: the old Flow canvas swapped for the new one), a step
tracker, no end card. The old shot list is tools/cut_v1.py.
usage: python3 tools/cut.py [first_shot last_shot]   ->  renders/part4-video.mp4 + renders/part4-vo.json
Box coordinates are in source px of the 2880x1620 takes in hi/.
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compose import render

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = json.load(open(f"{ROOT}/audio/lines.json"))
WORDS = json.load(open(f"{ROOT}/audio/lines-words.json"))
LEAD, TAIL, GAP = 0.15, 0.3, 0.12
E = 99      # "until the end of the shot" (boxes fade out with the shot)
KEEP = 999  # a card that carries on into the next shot without fading


def wt(lid, word, n=0, used=0.0, at=LEAD):
    """Time of a word in line `lid`, in a shot that starts `used` seconds after the line's shot (n-th match)."""
    hits = [t for w, t in WORDS[lid] if w.lower().strip(",.:'?$") == word.lower().strip("$")]
    return round(max(0.2, at + hits[n] - used), 2)


def shot(name, src, t0, vo=(), dur=None, speed=1, freeze=False, boxes=(), cards=(), xfade=0.0, at=LEAD, **kw):
    plan, t = [], at
    for lid in vo:
        plan.append((lid, round(t, 3)))
        t += L[lid] + GAP
    if dur is None:
        dur = round(t - GAP + TAIL, 2)
    d = dict(name=name, src=src, t0=t0, dur=dur, speed=speed, freeze=freeze, cam=[], vo=plan,
             boxes=[(a, min(b, dur), *r) for a, b, *r in boxes],
             cards=[(a, b if b == KEEP else min(b, dur), c) for a, b, c in cards], xfade=xfade)
    d.update(kw)
    return d


def rest(lid, used, extra=0.2, least=1.4):
    """Duration of the last shot under line `lid`, given `used` seconds of earlier shots under it."""
    return round(max(least, LEAD + L[lid] + TAIL + extra - used), 2)


def k(cid, pos="tr", t=0.3, last=False):
    """A callout that rises in at `t` and carries on into the next shots (`last`: fades out with this shot)."""
    return [(t, E if last else KEEP, f"k_{cid}_{pos}")]


def kc(cid, pos="tr", last=False):
    return [(-1, E if last else KEEP, f"k_{cid}_{pos}")]


WT = lambda lid, w, n=0: wt(lid, w, n, at=0.0)


def slide(name, vo, layers, extra, at=0.35):
    lay = []
    for kk, oid in layers:
        t = kk if isinstance(kk, (int, float)) else round(at + WT(vo, kk) - 0.15, 2)
        lay.append((t, 99, oid, "rise"))
    return dict(name=name, src=None, t0=0, dur=round(at + L[vo] + extra, 2), cam=[], xfade=0.4, vo=[(vo, at)], layers=lay)


SHOTS = [
    # Chapter card
    dict(name="chapter", src=None, t0=0, dur=round(0.3 + L["chap"] + 0.5, 2), cam=[], vo=[("chap", 0.3)],
         layers=[(0.0, 99, "c_1", "rise"), (0.2, 99, "c_2", "rise"), (0.5, 99, "c_3", "rise"), (1.0, 99, "c_4", "rise")]),
    # Beyond the pull request
    slide("beyond", "beyond", [(0.0, "b_label"), (0.2, "b_title"), ("whole", "b_row0"), ("whole", "b_m0"),
                                ("app", "b_row1"), ("app", "b_m1"), ("customers", "b_row2"), ("customers", "b_m2")], 1.0),

    # 1. A suite from the Confluence spec
    shot("specA", "T1", 7.6, ["spec"], dur=3.5, speed=1.5, xfade=0.4, boxes=[(1.6, 2.7, 1820, 625, 2400, 690)],
         cards=k("spec", "bl")),
    shot("specB", "T1", 13.5, [], dur=3.1, speed=3.6, boxes=[(2.6, E, 1640, 880, 1925, 945)], cards=kc("spec", "bl")),
    shot("specC", "T1", 27.0, [], dur=1.1, cards=kc("spec", "bl", last=True)),
    shot("exploreA", "T1", 46.0, ["explore"], dur=2.4, speed=3, xfade=0.3, cards=k("explore")),
    shot("exploreB", "T1", 72.0, [], dur=3.3, speed=5.5, cards=kc("explore")),
    shot("exploreC", "T2", 6.0, [], dur=rest("explore", 5.7, 0.0, 1.6), speed=4.5, cards=kc("explore", last=True)),
    shot("keptA", "T3b", 6.0, ["kept"], dur=2.9, speed=2.2, xfade=0.3, cards=k("kept", "tr", 2.45)),
    shot("keptB", "T3b", 14.0, [], dur=3.6, speed=3.6, cards=kc("kept", last=True)),
    shot("diffA", "T3b", 32.0, ["diff"], dur=2.5, speed=1.6, xfade=0.25, cards=k("diff", "br")),
    shot("diffB", "T3b", 37.0, [], freeze=True, dur=rest("diff", 2.5, 0.3),
         boxes=[(0.3, E, 330, 380, 2560, 455)], cards=kc("diff", "br", last=True)),
    shot("run3A", "T3b", 40.5, ["run3"], dur=2.3, speed=1.5, xfade=0.25, cards=k("run3")),
    shot("run3B", "T3b", 52.5, [], dur=rest("run3", 2.3, 0.3),
         boxes=[(0.3, E, 320, 570, 1960, 770), (wt("run3", "58", used=2.3), E, 320, 800, 700, 885)],
         cards=kc("run3", last=True)),
    shot("suitepageA", "T15", 2.6, ["suitepage"], dur=2.0, xfade=0.3, boxes=[(0.2, 1.6, 1355, 490, 1650, 548)]),
    shot("suitepageB", "T15", 12.0, [], dur=rest("suitepage", 2.0, 0.4), speed=1.8,
         boxes=[(0.4, E, 1070, 500, 2390, 635)], cards=k("suitepage", "tr", 0.3, last=True)),

    # 2. Explorer agents
    slide("xcard", "xcard", [(0.0, "x_label"), (0.2, "x_title"), ("rest", "x_row0"), ("rest", "x_mock"),
                              ("sends", "x_row1"), ("agents", "x_row2")], 1.1),
    shot("explA", "T4p", 9.0, ["explorers"], dur=2.2, xfade=0.4, boxes=[(0.2, 2.0, 2285, 380, 2570, 452)],
         cards=k("explorers", "bl")),
    shot("explB", "T4p", 28.0, [], dur=2.9, speed=3.5, cards=kc("explorers", "bl")),
    shot("explC", "T4p", 39.0, [], dur=2.1, boxes=[(0.2, E, 1830, 1200, 2545, 1440)], cards=kc("explorers", "bl")),
    shot("explD", "T4p", 46.0, [], dur=1.8, cards=kc("explorers", "bl")),
    shot("explE", "T4p", 54.0, [], dur=rest("explorers", 9.0, 0.2, 1.9), speed=6, cards=kc("explorers", "bl", last=True)),
    shot("liveA", "T4p", 132.0, ["live"], dur=5.4, speed=3.2, xfade=0.3, cards=k("live")),
    shot("liveB", "T4p", 150.0, [], dur=rest("live", 5.4, 0.4, 1.8), boxes=[(0.25, E, 450, 1080, 1060, 1140)],
         cards=kc("live", last=True)),
    shot("mapA", "T4p", 186.0, ["map"], dur=2.0, xfade=0.3, boxes=[(0.25, E, 1835, 870, 2530, 965)], cards=k("map", "br")),
    # the new Flow canvas: every screen they reached, then how much the tests cover
    shot("mapB", "T8b", 1.0, [], dur=rest("map", 2.0, 1.2, 3.0), xfade=0.3,
         boxes=[(0.3, E, 685, 690, 1560, 1560), (wt("map", "much", used=2.0), E, 880, 394, 1432, 604)],
         cards=kc("map", "br", last=True)),

    # 3. Problems nobody ticketed
    shot("probA", "T8b", 8.8, ["problems"], dur=3.6, xfade=0.3, boxes=[(wt("problems", "buttons"), E, 1962, 716, 2552, 890)],
         cards=k("problems", "bl")),
    shot("probB", "T8b", 18.8, [], dur=1.8, boxes=[(0.6, E, 1962, 1354, 2552, 1556)], cards=kc("problems", "bl")),
    shot("probC", "T8b", 28.4, [], dur=2.0, boxes=[(0.9, E, 1980, 1045, 2535, 1505)], cards=kc("problems", "bl")),
    shot("probD", "T8b", 46.8, [], dur=1.0, boxes=[(0.3, E, 1982, 1020, 2187, 1094)], cards=kc("problems", "bl")),
    shot("probE", "T8b", 58.7, [], dur=0.8, cards=kc("problems", "bl")),
    shot("probF", "T8b", 71.8, [], dur=1.6, speed=2.2, cards=kc("problems", "bl")),
    shot("probG", "T8b", 76.4, [], dur=1.4, boxes=[(0.2, E, 1446, 392, 2002, 605)], cards=kc("problems", "bl", last=True)),
    shot("giftA", "T14p", 13.0, ["gift"], dur=2.6, speed=3.5, xfade=0.3, cards=k("giftbug", "br", 2.0)),
    shot("giftB", "T14p", 38.0, [], dur=1.7, boxes=[(0.25, E, 40, 150, 1230, 220)], cards=kc("giftbug", "br", last=True)),

    # 4. Coverage gaps (new Gaps tab)
    shot("gapsA", "T8b", 81.8, ["gaps"], dur=1.9, xfade=0.3, boxes=[(0.5, E, 1050, 1085, 1192, 1215)], cards=k("gaps", "bl")),
    shot("gapsB", "T8b", 88.9, [], dur=2.6, boxes=[(0.6, E, 1960, 845, 2550, 1395)], cards=kc("gaps", "bl")),
    shot("gapsC", "T8b", 99.1, [], dur=2.3, speed=2.2, cards=kc("gaps", "bl")),
    shot("gapsD", "T8b", 113.5, [], dur=1.4, speed=1.5, cards=kc("gaps", "bl")),
    shot("gapsE", "T8b", 130.8, [], dur=2.0, speed=2.4, cards=kc("gaps", "bl")),
    shot("gapsF", "T8b", 136.5, [], dur=2.2, boxes=[(0.2, E, 1960, 845, 2550, 1380)], cards=kc("gaps", "bl", last=True)),
    shot("covA", "T12", 4.0, ["covtests"], dur=1.9, xfade=0.3, boxes=[(0.25, E, 310, 890, 2565, 1490)], cards=k("covtests")),
    shot("covB", "T12", 10.0, [], dur=1.5, boxes=[(0.2, 1.3, 2390, 905, 2565, 975)], cards=kc("covtests")),
    shot("covC", "T12", 34.0, [], dur=2.0, speed=4.4, cards=kc("covtests")),
    shot("covD", "T12", 47.5, [], dur=1.4, cards=kc("covtests", last=True)),

    # 5. Quality report and dashboard
    # refilmed 21 Dec 2026 (T16c, T17d) after the Pass rate sparkline fix; the numbers are live, so all three shots agree
    shot("repA", "T16c", 1.0, ["report"], dur=2.3, xfade=0.3, boxes=[(0.3, E, 98, 580, 2782, 1040)], cards=k("report", "tr")),
    shot("repB", "T16c", 5.0, [], dur=2.5, speed=4, cards=kc("report", "tr", last=True)),
    shot("repC", "T16c", 22.6, [], dur=1.6),
    shot("repD", "T16c", 26.0, [], dur=1.4, boxes=[(0.2, E, 2188, 478, 2782, 547)]),
    shot("repE", "T16c", 40.0, [], dur=rest("report", 7.8, 0.3, 2.4), speed=1.6, cards=k("report", "tr", 0.3, last=True)),
    shot("dash", "T17d", 1.0, ["dash"], dur=3.5, xfade=0.3, boxes=[(0.4, E, 50, 215, 1435, 1140)], cards=k("dash", "br", last=True)),

    # 6. Real customers
    slide("jcard", "jcard", [(0.0, "j_label"), (0.2, "j_title"), (0.6, "j_row0"), (0.6, "j_m0"), (1.1, "j_m1"),
                              (1.1, "j_row1"), (1.6, "j_m2"), (2.1, "j_row2"), (2.1, "j_m3")], 2.6),
    shot("reqA", "T5", 2.5, ["request"], dur=2.9, speed=1.4, xfade=0.4, cards=k("request")),
    shot("reqB", "T5", 12.0, [], dur=2.3, boxes=[(0.25, E, 60, 590, 1775, 785)], cards=kc("request")),
    shot("reqC", "T5", 36.0, [], dur=2.9, speed=3.4, cards=kc("request")),
    shot("reqD", "T5", 50.0, [], dur=rest("request", 8.1, 0.2, 2.2),
         boxes=[(0.2, E, 85, 810, 1760, 1080), (0.8, E, 85, 1175, 1760, 1400)], cards=kc("request", last=True)),
    shot("reproA", "T5", 62.0, ["repro"], dur=2.0, speed=1.3, xfade=0.25, cards=k("repro")),
    shot("reproB", "T5", 95.0, [], dur=rest("repro", 2.0, 0.3, 2.4), speed=3.2, cards=kc("repro", last=True)),
    shot("rdA", "T6b", 20.0, ["reproduced"], dur=2.3, xfade=0.3, boxes=[(0.25, E, 70, 490, 1735, 730)], cards=k("reproduced")),
    shot("rdB", "T6b", 30.0, [], dur=1.9, cards=kc("reproduced")),
    shot("rdC", "T6b", 36.5, [], dur=rest("reproduced", 4.2, 1.6, 5.2), speed=1.4, cards=kc("reproduced", last=True)),
    shot("bugA", "T6b", 66.0, ["bug"], dur=2.6, speed=2.8, xfade=0.3, cards=k("bug")),
    shot("bugB", "T6b", 82.0, [], dur=3.2, speed=2.75, cards=kc("bug")),
    shot("bugC", "T6b", 96.0, [], dur=rest("bug", 5.8, 0.3, 2.0),
         boxes=[(0.2, E, 40, 865, 1300, 1080), (0.7, E, 40, 740, 350, 790)], cards=kc("bug", last=True)),
    shot("fixA", "T7", 6.0, ["fixpr"], dur=2.3, xfade=0.3, boxes=[(0.25, E, 40, 1478, 1480, 1560)], cards=k("fixpr")),
    shot("fixB", "T7", 14.0, [], dur=1.7, cards=kc("fixpr")),
    shot("fixC", "T7", 48.0, [], dur=rest("fixpr", 4.0, 0.3, 2.2), boxes=[(0.25, E, 240, 1235, 2080, 1530)],
         cards=kc("fixpr", last=True)),
    shot("resA", "T9b", 0.5, ["fixres"], dur=1.7, xfade=0.3, cards=k("fixres")),
    shot("resB", "T9b", 3.1, [], dur=3.0, speed=2.0, cards=kc("fixres")),
    shot("resC", "T9b", 13.0, [], dur=rest("fixres", 4.7, 0.2, 3.2),
         boxes=[(0.2, E, 260, 765, 2085, 1450), (wt("fixres", "four", used=4.7) if wt("fixres", "four", used=4.7) > 0.6 else 0.9,
                                                 E, 260, 1485, 2050, 1565),
                (max(1.6, wt("fixres", "approved", used=4.7) - 0.3), E, 2170, 970, 2830, 1215)], cards=kc("fixres", last=True)),
    shot("replyA", "T10", 20.0, ["reply"], dur=2.0, xfade=0.3, boxes=[(0.25, E, 60, 955, 1775, 1445)], cards=k("reply")),
    shot("replyB", "T10", 32.0, [], dur=2.7, speed=2.2, cards=kc("reply")),
    shot("replyC", "T10", 43.0, [], dur=rest("reply", 4.7, 0.3, 1.9), boxes=[(0.2, E, 70, 945, 1785, 1210)],
         cards=kc("reply", last=True)),
    shot("notesA", "T10", 63.0, ["notes"], dur=1.9, xfade=0.3, cards=k("notes")),
    shot("notesB", "T10", 72.0, [], dur=rest("notes", 1.9, 0.3), boxes=[(0.25, E, 55, 1015, 1790, 1600)],
         cards=kc("notes", last=True)),
    shot("portal", "T11", 8.5, ["portal"], dur=2.9, xfade=0.3, boxes=[(0.6, E, 560, 970, 1740, 1320)], cards=k("portal", last=True)),
    shot("nrA", "T13", 4.0, ["notrepro"], dur=3.2, speed=2.9, xfade=0.3, cards=k("notrepro")),
    shot("nrB", "T13", 16.0, [], dur=rest("notrepro", 3.2, 0.5, 2.0), boxes=[(0.25, E, 70, 560, 1785, 1235)],
         cards=kc("notrepro", last=True)),

    # 7. Setup
    slide("scard", "scard", [(0.0, "s_label"), (0.2, "s_title"), (0.6, "s_row0"), (1.1, "s_row1"), (1.6, "s_row2"),
                              (1.6, "s_mock")], 2.7),
    shot("setA", "T18", 0.5, ["setup"], dur=2.0, xfade=0.4, boxes=[(0.25, E, 560, 955, 2325, 1065)], cards=k("acct", "tr", 0.25, last=True)),
    shot("setB", "T18", 61.0, [], dur=1.7, boxes=[(0.2, 1.5, 2045, 265, 2335, 335)]),
    shot("setC", "T18", 70.0, [], dur=2.2, boxes=[(0.25, E, 550, 870, 2330, 1560)], cards=k("check", "tr", 0.25, last=True)),
    shot("setD", "T18", 84.0, [], dur=1.3, speed=1.8, cards=k("ci", "tr", 0.2)),
    shot("setE", "T18", 92.0, [], dur=rest("setup", 7.2, 1.2, 2.8), boxes=[(0.3, E, 580, 995, 2330, 1455)],
         cards=kc("ci", "tr", last=True)),
]

# step tracker (overlays st_1..st_9, top left): rises in on the first shot of each step, then stays put
_STEP_FIRST = ["specA", "explA", "probA", "gapsA", "repA", "reqA", "bugA", "replyA", "setA"]
_STEP_END = ["suitepageB", "mapB", "giftB", "covD", "dash", "rdC", "resC", "nrB", "setE"]
_step, _on = 0, False
for _s in SHOTS:
    if _s["name"] in _STEP_FIRST:
        _step, _on = _STEP_FIRST.index(_s["name"]) + 1, True
        _s.setdefault("layers", []).append((0.25, 99, f"st_{_step}", "rise"))
    elif _on:
        _s.setdefault("layers", []).append((-1, 99, f"st_{_step}", "rise"))
    if _s["name"] in _STEP_END:
        _on = False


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
