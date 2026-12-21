"""Part 5 edit: the shot list (Movelark: Jira Automation, Rovo, sprint, Confluence, presets, Bitbucket card).
Every take plays full frame (no camera moves). Boxes and cards are timed to the narration's words.
v2 (tight): pauses capped and the voice at 1.2x (tools/lines.py), shorter holds, faster dead stretches, the new app map
take (T8b) and the patched explorer and gift-card takes (T4p, T14p: the old Flow canvas swapped for the new one), a step
tracker, no end card. The old shot list is tools/cut_v1.py.
usage: python3 tools/cut.py [first_shot last_shot]   ->  renders/part5-video.mp4 + renders/part5-vo.json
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
    dict(name="chapter", src=None, t0=0, dur=round(0.3 + L["chap"] + 0.6, 2), cam=[], vo=[("chap", 0.3)],
         layers=[(0.0, 99, "c_1", "rise"), (0.2, 99, "c_2", "rise"), (0.5, 99, "c_3", "rise"), (1.4, 99, "c_4", "rise")]),

    # 1. Jira Automation: build the rule (T1), create a release (T2), audit log (T3), the release page (T4)
    shot("aA", "T1", 0.5, ["auto1a"], dur=2.4, speed=9.8, xfade=0.4, cards=k("auto", "bl", 0.4)),
    shot("aB", "T1", 34.5, [], dur=2.6, speed=1.0, boxes=[(0.25, E, 1905, 830, 2380, 1135)], cards=kc("auto", "bl")),
    shot("aC", "T1", 38.0, ["auto1b"], dur=1.5, speed=17.3, cards=kc("auto", "bl")),
    shot("aD", "T1", 64.0, [], freeze=True, dur=1.2, boxes=[(0.15, E, 1890, 485, 2810, 790)], cards=kc("auto", "bl")),
    shot("aE", "T1", 84.0, [], dur=1.1, speed=29, cards=kc("auto", "bl")),
    shot("aF", "T1", 116.5, [], freeze=True, dur=1.0, boxes=[(0.15, E, 95, 725, 710, 835)], cards=kc("auto", "bl")),
    shot("aG", "T1", 122.0, [], dur=1.0, speed=30, cards=kc("auto", "bl")),
    shot("aH", "T1", 152.0, [], freeze=True, dur=1.2, boxes=[(0.15, E, 1890, 490, 2810, 770)], cards=kc("auto", "bl")),
    shot("aI", "T1", 156.0, [], dur=1.1, speed=18.5, cards=kc("auto", "bl")),
    shot("aJ", "T1", 177.0, [], freeze=True, dur=1.0, boxes=[(0.15, E, 90, 350, 715, 1135)], cards=kc("auto", "bl", last=True)),
    shot("rA", "T2", 16.5, ["auto2"], dur=1.5, speed=2.6, xfade=0.3),
    shot("rB", "T2", 26.0, [], dur=1.8, speed=5.6),
    shot("rC", "T2", 37.0, [], dur=1.6, boxes=[(0.2, E, 80, 1495, 745, 1610)], cards=k("release", "br", 0.2, last=True)),
    shot("auA", "T3", 2.0, ["auto3"], dur=1.5, speed=4.3, xfade=0.3),
    shot("auB", "T3", 10.0, [], dur=1.1, speed=3.3),
    shot("auC", "T3", 14.5, [], dur=rest("auto3", 2.6, 0.2, 2.0), boxes=[(0.25, E, 20, 478, 2870, 842)],
         cards=k("audit", "bl", 0.25, last=True)),
    shot("rpA", "T4", 0.5, ["auto4"], dur=1.5, speed=2.7, xfade=0.3),
    shot("rpB", "T4", 8.5, [], dur=rest("auto4", 1.5, 0.4, 3.0),
         boxes=[(0.3, E, 2200, 655, 2845, 775), (wt("auto4", "Each", used=1.5), E, 1740, 1030, 1830, 1500)],
         cards=k("relpage", "tr", 0.3, last=True)),

    # 2. Rovo: card, then the Release Tester agent runs a suite (T5) and reads the results back (T6)
    slide("rcard", "rcard", [(0.0, "r_label"), (0.2, "r_title"), (0.5, "r_m0"), ("skill", "r_row0"), ("three", "r_row1"),
                              ("three", "r_m1"), ("run", "r_m2"), ("read", "r_m3"), ("read", "r_row2")], 0.9),
    shot("rvA", "T5", 1.0, ["rovo1"], dur=2.2, speed=4.6, xfade=0.4, cards=k("rovo", "bl", 0.3)),
    shot("rvB", "T5", 14.0, [], dur=1.8, speed=5.6, cards=kc("rovo", "bl")),
    shot("rvC", "T5", 26.0, [], dur=1.6, speed=4.4, cards=kc("rovo", "bl")),
    shot("rvD", "T5", 33.0, [], freeze=True, dur=1.4, boxes=[(0.15, E, 2235, 540, 2820, 675)], cards=kc("rovo", "bl")),
    shot("rvE", "T5", 43.5, [], freeze=True, dur=1.5, boxes=[(0.15, E, 2190, 515, 2850, 985)], cards=kc("rovo", "bl")),
    shot("rvF", "T5", 50.0, [], dur=1.4, speed=6.8, cards=kc("rovo", "bl")),
    shot("rvG", "T5", 64.0, [], freeze=True, dur=rest("rovo1", 9.9, 0.3, 1.8), boxes=[(0.15, E, 2190, 560, 2870, 700)],
         cards=kc("rovo", "bl", last=True)),
    shot("r2A", "T6", 6.5, ["rovo2"], dur=1.6, speed=4.0, xfade=0.3),
    shot("r2B", "T6", 15.6, [], freeze=True, dur=rest("rovo2", 1.6, 0.6), boxes=[(0.2, E, 2185, 455, 2870, 1015)],
         cards=k("rovo2", "bl", 0.2, last=True)),

    # 3. Test the whole sprint (T7)
    shot("sA", "T7", 1.0, ["sprint"], dur=2.0, speed=4.5, xfade=0.4, cards=k("sprint", "bl", 0.3)),
    shot("sB", "T7", 10.5, [], dur=1.3, speed=8.6, cards=kc("sprint", "bl")),
    shot("sC", "T7", 22.0, [], dur=1.8, speed=7.0, cards=kc("sprint", "bl")),
    shot("sD", "T7", 35.0, [], dur=2.4, speed=4.0, boxes=[(1.9, E, 360, 905, 2500, 1075)], cards=kc("sprint", "bl")),
    shot("sE", "T7", 236.0, [], freeze=True, dur=rest("sprint", 7.5, 0.6, 2.0), boxes=[(0.15, E, 2190, 535, 2520, 880)],
         cards=kc("sprint", "bl", last=True)),

    # 4. Confluence: the results macro for a release, then a pasted recording link (T8)
    shot("cA", "T8", 3.5, ["conf1"], dur=1.6, speed=4.0, xfade=0.4, cards=k("conf", "bl", 0.3)),
    shot("cB", "T8", 15.0, [], dur=2.6, speed=5.5, cards=kc("conf", "bl")),
    shot("cC", "T8", 30.0, [], dur=1.5, speed=4.3, cards=kc("conf", "bl")),
    shot("cD", "T8", 44.0, [], freeze=True, dur=rest("conf1", 5.7, 0.4, 2.0), boxes=[(0.15, E, 1040, 665, 2425, 1180)],
         cards=kc("conf", "bl", last=True)),
    shot("pA", "T8", 52.0, ["conf2"], dur=2.0, speed=4.5, xfade=0.25),
    shot("pB", "T8", 63.0, [], freeze=True, dur=rest("conf2", 2.0, 0.6, 1.8), boxes=[(0.15, E, 1040, 1190, 2420, 1360)],
         cards=k("paste", "bl", 0.15, last=True)),

    # 5. Run presets (T12)
    shot("prA", "T12", 2.0, ["preset"], dur=1.6, speed=2.5, xfade=0.4, cards=k("preset", "bl", 0.3)),
    shot("prB", "T12", 10.0, [], freeze=True, dur=1.8, boxes=[(0.15, E, 1925, 960, 2330, 1215)], cards=kc("preset", "bl")),
    shot("prC", "T12", 13.0, [], dur=1.4, speed=3.4, cards=kc("preset", "bl")),
    shot("prD", "T12", 18.0, [], freeze=True, dur=1.0, boxes=[(0.15, E, 2255, 750, 2545, 810)], cards=kc("preset", "bl")),
    shot("prE", "T12", 66.0, [], dur=rest("preset", 5.8, 0.6, 2.4), boxes=[(0.3, E, 1935, 770, 2785, 1305)],
         cards=kc("preset", "bl", last=True)),

    # 6. Approve on the Bitbucket card (T9)
    shot("apA", "T9", 0.5, ["approve"], dur=2.0, speed=2.0, xfade=0.4, cards=k("approve", "bl", 0.3)),
    shot("apB", "T9", 19.0, [], dur=1.8, speed=2.8, cards=kc("approve", "bl")),
    shot("apC", "T9", 25.0, [], freeze=True, dur=rest("approve", 3.8, 0.6, 1.8),
         boxes=[(0.15, E, 2180, 595, 2365, 640), (0.15, E, 2165, 1320, 2840, 1400)], cards=kc("approve", "bl", last=True)),

    # 7. A new push: the earlier approval no longer counts (T10a card, T10b Jira panel)
    shot("stA", "T10a", 0.5, ["stale"], dur=2.4, xfade=0.3, boxes=[(0.25, E, 2175, 1325, 2845, 1395)], cards=k("stale", "bl", 0.3)),
    shot("stB", "T10c", 0.5, [], dur=rest("stale", 2.4, 0.4, 2.2),
         boxes=[(0.2, E, 1945, 1140, 2800, 1265), (0.6, E, 2550, 995, 2765, 1040)], cards=kc("stale", "bl", last=True)),

    # 8. The development panel (T10b)
    shot("dvA", "T10b", 6.0, ["dev"], dur=1.8, speed=6.0, xfade=0.3, cards=k("dev", "bl", 0.3)),
    shot("dvB", "T10b", 23.0, [], freeze=True, dur=rest("dev", 1.8, 1.0, 2.6), boxes=[(0.15, E, 635, 410, 2230, 610)],
         cards=kc("dev", "bl", last=True)),
]

# step tracker (overlays st_1..st_8, top left): rises in on the first shot of each step, then stays put
_STEP_FIRST = ["aA", "rvA", "sA", "cA", "prA", "apA", "stA", "dvA"]
_STEP_END = ["rpB", "r2B", "sE", "pB", "prE", "apC", "stB", "dvB"]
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
    render(shots, f"{ROOT}/renders/part5-video{tag}.mp4")
    t, vo = 0.0, []
    for s in shots:
        for lid, at in s["vo"]:
            vo.append((lid, round(t + at, 3)))
        t += s["dur"]
    json.dump({"duration": round(t, 2), "vo": vo}, open(f"{ROOT}/renders/part5-vo{tag}.json", "w"), indent=1)
    print("total", round(t, 1), "s")


if __name__ == "__main__":
    main()
