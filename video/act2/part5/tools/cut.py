"""Part 5 edit: the shot list (Movelark: Jira Automation, Rovo, sprint, Confluence, presets, Bitbucket card).
Every take plays full frame (no camera moves). Boxes and cards are timed to the narration's words.
v3 (reshoot on the polished UI): opening hub instead of the chapter card, a two-step automation (no Delay), the
new takes N1..N13, and the gather lockup at the end. v2 (tight): pauses capped and the voice at 1.2x (tools/lines.py), shorter holds, faster dead stretches, the new app map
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
    # Opening hub: TestNinja in the middle, each place it plugs into rises as the voice names it
    slide("hub", "hub", [(0.0, "h_label"), (0.2, "h_title"), (0.5, "h_center"), ("Jira", "h_l0"), ("Jira", "h_n0"),
                          ("Rovo", "h_l1"), ("Rovo", "h_n1"), ("Sprint", "h_l2"), ("Sprint", "h_n2"),
                          ("Confluence", "h_l3"), ("Confluence", "h_n3"), ("Bitbucket", "h_l4"), ("Bitbucket", "h_n4"),
                          ("Bitbucket", "h_l5"), ("Bitbucket", "h_n5")], 1.0, at=0.3),

    # 1. Jira Automation: a two-step release gate (N1), a release is created (N2), the release page (N4)
    shot("aA", "N1", 0.5, ["auto1"], dur=2.6, speed=12.9, xfade=0.4, cards=k("auto", "bl", 0.4)),
    shot("aB", "N1", 36.0, [], dur=1.5, speed=4.0, cards=kc("auto", "bl")),
    shot("aC", "N1", 42.5, [], freeze=True, dur=1.0, boxes=[(0.15, E, 1910, 1000, 2830, 1060)], cards=kc("auto", "bl")),
    shot("aD", "N1", 45.0, [], dur=1.8, speed=17.5, cards=kc("auto", "bl", last=True)),
    shot("aE", "N1", 78.0, ["auto2"], freeze=True, dur=2.6, boxes=[(0.15, E, 1900, 515, 2815, 840),
         (wt("auto2", "posts"), E, 1900, 1225, 2815, 1405)], cards=k("post", "bl", wt("auto2", "posts"))),
    shot("aF", "N1", 80.0, [], dur=1.0, speed=16, cards=kc("post", "bl")),
    shot("aG", "N1", 105.0, [], freeze=True, dur=rest("auto2", 3.6, 0.2, 1.6),
         boxes=[(0.15, E, 90, 345, 715, 785), (0.4, E, 2490, 105, 2700, 170)], cards=kc("post", "bl", last=True)),
    shot("rA", "N2", 13.0, ["auto3"], dur=1.2, speed=4.0, xfade=0.3),
    shot("rB", "N2", 20.0, [], dur=1.0, speed=9.0),
    shot("rC", "N2", 31.0, [], freeze=True, dur=1.6, boxes=[(0.15, E, 70, 1510, 740, 1615)],
         cards=k("release", "br", 0.15, last=True)),
    shot("rpA", "N4", 0.3, ["auto4"], dur=1.6, speed=2.9, xfade=0.3, patch=[(100, 550, 170, 620)]),
    shot("rpB", "N4", 12.0, [], dur=rest("auto4", 1.6, 0.4, 3.0), patch=[(100, 550, 170, 620)],
         boxes=[(0.3, E, 2195, 650, 2845, 890), (wt("auto4", "report", used=1.6), E, 30, 585, 2095, 668)],
         cards=k("relpage", "tr", 0.3, last=True)),

    # 2. Rovo: card, then the Release Tester agent runs a suite (N5) and reads the results back (N6)
    slide("rcard", "rcard", [(0.0, "r_label"), (0.2, "r_title"), (0.5, "r_m0"), ("skill", "r_row0"), ("three", "r_row1"),
                              ("three", "r_m1"), ("run", "r_m2"), ("read", "r_m3"), ("read", "r_row2")], 0.9),
    shot("rvA", "N5", 1.0, ["rovo1"], dur=2.2, speed=11.8, xfade=0.4, cards=k("rovo", "bl", 0.3)),
    shot("rvB", "N5", 28.0, [], dur=1.6, speed=5.0, cards=kc("rovo", "bl")),
    shot("rvC", "N5", 37.0, [], dur=1.0, speed=7.0, cards=kc("rovo", "bl")),
    shot("rvD", "N5", 50.0, [], freeze=True, dur=1.5, boxes=[(0.15, E, 2200, 520, 2840, 975)], cards=kc("rovo", "bl")),
    shot("rvE", "N5", 55.0, [], dur=1.6, speed=7.0, cards=kc("rovo", "bl")),
    shot("rvF", "N5", 72.0, [], freeze=True, dur=rest("rovo1", 7.9, 0.3, 1.8), boxes=[(0.15, E, 2185, 560, 2850, 1100)],
         cards=kc("rovo", "bl", last=True)),
    shot("r2A", "N6", 3.0, ["rovo2"], dur=1.8, speed=4.4, xfade=0.3),
    shot("r2B", "N6", 13.0, [], freeze=True, dur=rest("rovo2", 1.8, 0.6),
         boxes=[(0.2, E, 2185, 455, 2860, 952), (wt("rovo2", "recording", used=1.8), E, 2185, 960, 2860, 1178)],
         cards=k("rovo2", "bl", 0.2, last=True)),

    # 3. Test the whole sprint (N7)
    shot("sA", "N7", 0.5, ["sprint"], dur=2.2, speed=5.2, xfade=0.4, cards=k("sprint", "bl", 0.3)),
    shot("sB", "N7", 14.0, [], dur=1.2, speed=6.7, patch=[(2475, 680, 2545, 750)], cards=kc("sprint", "bl")),
    shot("sC", "N7", 22.0, [], freeze=True, dur=1.0, patch=[(2475, 680, 2545, 750)],
         boxes=[(0.15, E, 2425, 1305, 2735, 1372)], cards=kc("sprint", "bl")),
    shot("sD", "N7", 23.0, [], dur=2.0, speed=68.5, cards=kc("sprint", "bl")),
    shot("sE", "N7", 172.0, [], freeze=True, dur=rest("sprint", 6.4, 0.6, 2.6),
         boxes=[(0.15, E, 2440, 640, 2720, 970), (max(0.8, wt("sprint", "Items", used=6.4)), E, 1370, 990, 2720, 1180)],
         cards=kc("sprint", "bl", last=True)),

    # 4. Confluence: the results macro for a release, then a pasted recording link (N8)
    # (an iframe tooltip from the extension's resting pointer is painted out; the take's typing is skipped because
    #  Chrome's address autofill dropped down over the field)
    shot("cA", "N8", 4.0, ["conf1"], dur=1.6, speed=7.5, xfade=0.4, patch=[(2470, 1320, 2880, 1390)],
         cards=k("conf", "bl", 0.3)),
    shot("cB", "N8", 26.0, [], dur=1.6, speed=3.0, patch=[(2470, 1320, 2880, 1390), (1340, 770, 1400, 820)],
         cards=kc("conf", "bl")),
    shot("cC", "N8", 31.0, [], dur=1.2, speed=3.0, cards=kc("conf", "bl")),
    shot("cD", "N8", 50.0, [], freeze=True, dur=1.8, patch=[(1405, 850, 1465, 905)], boxes=[(0.15, E, 960, 380, 1920, 840)],
         cards=kc("conf", "bl")),
    shot("cE", "N8", 52.0, [], dur=1.0, speed=11.0, cards=kc("conf", "bl")),
    shot("cF", "N8", 66.0, [], freeze=True, dur=rest("conf1", 7.2, 0.4, 2.0), boxes=[(0.15, E, 1050, 680, 2410, 1160)],
         cards=kc("conf", "bl", last=True)),
    shot("pA", "N8", 70.0, ["conf2"], dur=1.4, speed=7.1, xfade=0.25),
    shot("pB", "N8", 83.0, [], freeze=True, dur=rest("conf2", 1.4, 0.6, 1.8), boxes=[(0.15, E, 1045, 1200, 2420, 1360)],
         cards=k("paste", "bl", 0.15, last=True)),

    # 5. Run presets (N12)
    shot("prA", "N12", 10.0, ["preset"], dur=1.4, speed=4.3, xfade=0.4, patch=[(885, 1405, 955, 1480)],
         cards=k("preset", "bl", 0.3)),
    shot("prB", "N12", 18.0, [], freeze=True, dur=1.6, boxes=[(0.15, E, 1930, 985, 2330, 1205)], cards=kc("preset", "bl")),
    shot("prC", "N12", 20.0, [], dur=1.0, speed=6.0, cards=kc("preset", "bl")),
    shot("prD", "N12", 26.0, [], freeze=True, dur=1.2, boxes=[(0.15, E, 2255, 740, 2545, 795)], cards=kc("preset", "bl")),
    shot("prE", "N12", 52.0, [], dur=1.2, speed=15.0, cards=kc("preset", "bl")),
    shot("prF", "N12", 84.0, [], dur=rest("preset", 6.4, 0.6, 2.4), patch=[(2040, 1052, 2095, 1105)], boxes=[(0.3, E, 1940, 1090, 2780, 1605)],
         cards=kc("preset", "bl", last=True)),

    # 6. Approve on the Bitbucket card (N9)
    shot("apA", "N9", 11.0, ["approve"], dur=1.4, speed=2.5, xfade=0.4, cards=k("approve", "bl", 0.3)),
    shot("apB", "N9", 15.0, [], dur=1.6, speed=8.75, cards=kc("approve", "bl")),
    shot("apC", "N9", 31.0, [], freeze=True, dur=rest("approve", 3.0, 0.6, 1.8),
         boxes=[(0.15, E, 2180, 425, 2365, 475), (0.15, E, 2180, 1190, 2580, 1262)], cards=kc("approve", "bl", last=True)),

    # 7. A new push: the earlier approval no longer counts (N10 card, N11 Jira panel)
    shot("stA", "N10", 3.0, ["stale"], dur=2.6, xfade=0.3, patch=[(1405, 440, 1475, 515)],
         boxes=[(0.3, E, 190, 368, 1415, 412), (wt("stale", "approval"), E, 2175, 1548, 2860, 1614)],
         cards=k("stale", "bl", 0.3)),
    shot("stB", "N11", 0.5, [], dur=rest("stale", 2.6, 0.4, 2.4), patch=[(895, 1410, 965, 1485)],
         boxes=[(0.2, E, 1945, 1160, 2800, 1268), (0.6, E, 2545, 1005, 2785, 1058),
                (max(1.0, wt("stale", "testing", used=2.6)), E, 1945, 280, 2478, 460)], cards=kc("stale", "bl", last=True)),

    # 8. The development panel (N13)
    shot("dvA", "N13", 5.0, ["dev"], dur=1.6, speed=8.1, xfade=0.3, patch=[(885, 1405, 955, 1480)], cards=k("dev", "bl", 0.3)),
    shot("dvB", "N13", 23.0, [], freeze=True, dur=rest("dev", 1.6, 1.0, 2.6), boxes=[(0.15, E, 645, 470, 2230, 670)],
         cards=kc("dev", "bl", last=True)),

    # End: snapcn's Gather Lockup (Remotion project video/lockup, pictures from Acts 1 and 2), music only
    dict(name="lock", src="LOCK", t0=0, dur=4.5, speed=1, cam=[], vo=[], xfade=0.5),
]

# step tracker (overlays st_1..st_8, top left): rises in on the first shot of each step, then stays put
_STEP_FIRST = ["aA", "rvA", "sA", "cA", "prA", "apA", "stA", "dvA"]
_STEP_END = ["rpB", "r2B", "sE", "pB", "prF", "apC", "stB", "dvB"]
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
