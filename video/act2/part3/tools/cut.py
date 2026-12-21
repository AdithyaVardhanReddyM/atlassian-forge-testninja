"""Part 3 edit: the shot list (Tillvane on GitHub: before and around the pull request).
Every take plays full frame (no camera moves). Boxes and cards are timed to the narration's words.
v3 (tight): pauses capped and the voice at 1.15x (tools/lines.py), shorter holds, faster dead stretches, the board-agent
beat (T19) instead of the status trigger, a step tracker, no end card.
usage: python3 tools/cut.py [first_shot last_shot]   ->  renders/part3-video.mp4 + renders/part3-vo.json
Box coordinates are in source px of the 2880x1620 takes in hi/.
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compose import render

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = json.load(open(f"{ROOT}/audio/lines.json"))
WORDS = json.load(open(f"{ROOT}/audio/lines-words.json"))
LEAD, TAIL = 0.12, 0.25
GAP = 0.12
E = 99  # "until the end of the shot"


def wt(lid, word, n=0, at=LEAD):
    """Time of a word in a line that starts at `at` in its shot (n-th match, case and punctuation ignored)."""
    hits = [t for w, t in WORDS[lid] if w.lower().strip(",.:'?$") == word.lower().strip("$")]
    return round(at + hits[n], 2)


def shot(name, src, t0, vo=(), dur=None, speed=1, freeze=False, boxes=(), cards=(), extra=0.0, xfade=0.0, at=LEAD, **kw):
    plan, t = [], at
    for lid in vo:
        plan.append((lid, round(t, 3)))
        t += L[lid] + GAP
    if dur is None:
        dur = round(t - GAP + TAIL + extra, 2)
    d = dict(name=name, src=src, t0=t0, dur=dur, speed=speed, freeze=freeze, cam=[], vo=plan,
             boxes=[(a, min(b, dur), *r) for a, b, *r in boxes], cards=[(a, min(b, dur), c) for a, b, c in cards],
             xfade=xfade)
    d.update(kw)
    return d


def rest(lid, used, extra=0.3, least=1.6):
    """Duration of the last shot under line `lid`, given `used` seconds of earlier shots under it."""
    return round(max(least, LEAD + L[lid] + TAIL + extra - used), 2)


WT = lambda lid, w, n=0: wt(lid, w, n, at=0.0)


def card_slide(name, vo, pre, layers, extra=0.4):
    """A dark infographic: `layers` are (word_or_time, overlay_id); a word appears when the narration says it."""
    lay = []
    for k, oid in layers:
        t = k if isinstance(k, (int, float)) else round(0.35 + WT(vo, k) - 0.15, 2)
        lay.append((t, 99, oid, "rise"))
    return dict(name=name, src=None, t0=0, dur=round(0.35 + L[vo] + extra, 2), cam=[], xfade=0.4, vo=[(vo, 0.35)], layers=lay)


SHOTS = [
    # 1. Chapter card
    dict(name="chapter", src=None, t0=0, dur=round(0.3 + L["chap"] + 0.5, 2), cam=[], vo=[("chap", 0.3)],
         layers=[(0.0, 99, "c_till1", "rise"), (0.2, 99, "c_till2", "rise"), (0.5, 99, "c_till3", "rise")]),
    # 2. The one-line ticket, opened from the board
    shot("ticketA", "T1", 38.0, ["ticket"], dur=3.3, speed=2.07, xfade=0.4, cards=[(0.4, E, "k_ticket_br")]),
    shot("ticketB", "T1", 47.6, [], dur=rest("ticket", 3.3, 0.4),
         boxes=[(0.2, E, 190, 440, 1650, 500), (max(0.5, wt("ticket", "link") - 3.3), E, 205, 935, 1500, 1005)],
         cards=[(-1, E, "k_ticket_br")]),
    # 3. The pull request opens; TestNinja says there are no criteria
    shot("prA", "T2", 37.5, ["pr"], dur=2.2, speed=2.0, xfade=0.4, cards=[(0.4, E, "k_pr_tr")]),
    shot("prB", "T2", 50.0, [], dur=1.8, boxes=[(0.25, E, 520, 1415, 1840, 1510)], cards=[(0.25, E, "k_pr2_tr")]),
    # 4. Infographic: it asks for missing criteria
    card_slide("askcard", "askcard", 0.35, [(0.0, "a_label"), (0.2, "a_title"), ("reads", "a_row0"), ("drafts", "a_row1"),
                                          ("drafts", "a_mock"), ("asks", "a_row2"), ("asks", "a_reply")]),
    # 5. What it posted on TILL-12, the PM's yes, the criteria written in
    shot("ask", "T3", 42.0, ["ask"], extra=0.3, xfade=0.4,
         boxes=[(wt("ask", "criteria"), E, 160, 770, 1810, 1350), (wt("ask", "mention"), E, 170, 645, 440, 695),
                (wt("ask", "confirm") - 0.2, E, 160, 1393, 1730, 1478)], cards=[(0.3, E, "k_ask_tr")]),
    shot("yes", "T3", 53.0, ["yes"], dur=3.4, speed=3.2, at=1.0, xfade=0.3,
         boxes=[(2.84, E, 150, 580, 600, 690)], cards=[(0.3, E, "k_yes_tr")]),
    shot("writtenA", "T4", 40.2, ["written"], dur=1.8, xfade=0.3, boxes=[(0.25, E, 150, 910, 1700, 1015)],
         cards=[(0.25, E, "k_written_tr")]),
    shot("writtenB", "T4b", 62.0, [], dur=rest("written", 1.8, 0.5), xfade=0.3,
         boxes=[(0.25, E, 80, 480, 1790, 1095)], cards=[(-1, E, "k_written_tr")]),
    # 6. The testing guide in Confluence (the scroll ends 8.4 s into the take)
    shot("guide", "T5", 32.0, ["guide"], extra=0.3, speed=2.0, xfade=0.4,
         boxes=[(max(4.2, wt("guide", "workspace")), E, 1000, 710, 2570, 815), (max(4.8, wt("guide", "never")), E, 980, 1265, 2470, 1455)],
         cards=[(4.2, E, "k_guide_bl")]),
    # 7. The one-time sign-in link
    shot("signinA", "T6", 39.0, ["signin"], dur=2.2, xfade=0.4, boxes=[(0.25, E, 150, 1200, 1790, 1480)],
         cards=[(0.25, E, "k_signin_tr")]),
    shot("signinB", "T6", 44.8, [], dur=2.3, boxes=[(0.25, 1.4, 775, 1393, 1165, 1433)], cards=[(-1, 1.4, "k_signin_tr")]),
    shot("signinC", "T6", 48.5, [], dur=1.0, cards=[(0.15, E, "k_signin2_bl")]),
    shot("signinD", "T6", 136.0, [], dur=2.76, speed=5.0, boxes=[(2.52, E, 1065, 400, 1820, 990)], cards=[(-1, E, "k_signin2_bl")]),
    shot("signinE", "T6", 40.5, [], freeze=True, dur=rest("signin", 8.26, 0.3, 1.8), xfade=0.3,
         boxes=[(0.2, E, 150, 830, 1790, 1040)], cards=[(0.2, E, "k_signin3_tr")]),
    # 8. TestNinja as an agent on the board: added to Ready for QA from Jira's own agent list, then a card dragged in
    shot("agA", "T19", 7.6, ["status1"], dur=2.6, xfade=0.4, cards=[(0.4, E, "k_agentcol_br")]),
    shot("agB", "T19", 16.2, [], dur=2.6, speed=2.4, boxes=[(0.8, 2.0, 860, 495, 2030, 560)], cards=[(-1, E, "k_agentcol_br")]),
    shot("agC", "T19", 29.8, [], dur=rest("status1", 5.2, 0.1, 2.4), speed=1.6,
         boxes=[(2.1, E, 1670, 495, 2200, 570)], cards=[(-1, E, "k_agentcol_br")]),
    shot("agD", "T19", 36.9, ["status2"], dur=1.6, xfade=0.25),
    shot("agE", "T19", 50.0, [], dur=1.4, xfade=0.25, boxes=[(0.15, E, 1695, 795, 2185, 885)]),
    shot("agF", "T19", 60.6, [], dur=1.3),
    shot("agG", "T19", 73.0, [], freeze=True, dur=rest("status2", 4.3, 0.3, 2.2),
         boxes=[(0.15, E, 200, 360, 1760, 460), (0.8, E, 590, 1325, 1150, 1400)], cards=[(0.15, E, "k_agentcol2_tr")]),
    # 9. Infographic: a failure, worked through
    card_slide("failcard", "failcard", 0.35, [(0.0, "f_label"), (0.2, "f_title"), (0.8, "f_row0"), (0.8, "f_m0"),
                                            (1.4, "f_row1"), (1.4, "f_m1"), (2.0, "f_row2"), (2.0, "f_m2")], extra=1.0),
    # 10. The failure on TILL-12: summary, the 500, seen before, the line, the bug
    shot("failA", "T10", 34.5, ["fail"], dur=2.3, xfade=0.4, boxes=[(0.25, E, 110, 380, 1480, 610)], cards=[(0.25, E, "k_fail_tr")]),
    shot("failB", "T10", 46.6, [], dur=rest("fail", 2.3, 0.2), xfade=0.25,
         boxes=[(0.2, E, 180, 840, 1760, 985)], cards=[(-1, E, "k_fail_tr")]),
    shot("logs", "T10", 56.2, ["logs"], extra=0.1, xfade=0.3,
         boxes=[(wt("logs", "answered") - 0.3, E, 215, 1520, 1060, 1575), (wt("logs", "type"), E, 250, 570, 1080, 612)],
         cards=[(0.3, E, "k_logs_tr")]),
    shot("seen", "T10", 62.4, ["seen"], freeze=True, extra=0.3,
         boxes=[(0.25, E, 225, 940, 1725, 1200), (wt("seen", "pull"), E, 240, 1095, 1340, 1145)], cards=[(0.25, E, "k_seen_tr")]),
    shot("code", "T10", 67.6, ["code"], extra=0.5, xfade=0.3, boxes=[(0.25, E, 210, 1420, 1320, 1462)],
         cards=[(0.25, E, "k_code_tr")]),
    shot("bugA", "T10", 76.4, ["bug"], dur=1.3, xfade=0.3, boxes=[(0.2, E, 195, 1352, 460, 1410)], cards=[(0.2, E, "k_bug_tr")]),
    shot("bugB", "T11", 3.0, [], dur=1.9, speed=1.75, boxes=[(0.2, 1.55, 790, 1425, 975, 1475)], cards=[(-1, E, "k_bug_tr")]),
    shot("bugC", "T11", 17.0, [], dur=2.1, xfade=0.2, boxes=[(0.25, E, 60, 200, 1480, 370), (0.7, E, 60, 880, 1020, 1250)],
         cards=[(-1, E, "k_bug_tr")]),
    shot("bugD", "T11", 45.0, [], dur=1.6, xfade=0.3, boxes=[(0.2, E, 40, 982, 1800, 1045), (0.6, E, 40, 1298, 1800, 1356)],
         cards=[(-1, E, "k_bug_tr")]),
    # 11. The month-end bug is a known issue, kept in Confluence
    shot("knownA", "T10", 83.0, ["known"], dur=2.6, xfade=0.4, boxes=[(0.25, E, 180, 650, 1760, 770)]),
    shot("knownB", "T9", 53.0, [], dur=3.6, xfade=0.4, boxes=[(0.35, E, 1000, 1015, 2620, 1445)], cards=[(0.3, E, "k_known_tl")]),
    shot("knownC", "T10", 86.0, [], dur=rest("known", 6.2, 0.3), xfade=0.4,
         boxes=[(0.25, E, 990, 840, 1760, 1440)], cards=[(0.25, E, "k_known_tr")]),
    # 12. Infographic: MCP (kept brisk)
    card_slide("mcpcard", "mcpcard", 0.35, [(0.0, "p_label"), (0.2, "p_title"), ("MCP", "p_row0"), ("MCP", "p_term"),
                                          ("any", "p_row1"), ("fix", "p_row2")], extra=0.3),
    # 13. The coding agent in a plain terminal
    shot("agentA", "T12", 5.8, ["agent1"], dur=2.3, speed=4.7, xfade=0.4, cards=[(0.3, E, "k_agent_br")]),
    shot("agentB", "T12", 21.0, [], freeze=True, dur=1.4,
         boxes=[(0.15, E, 100, 720, 1680, 760), (0.45, E, 100, 772, 2130, 815)], cards=[(0.1, E, "k_agent_tr")]),
    shot("agent2", "T12", 31.0, ["agent2"], freeze=True, extra=0.2,
         boxes=[(0.25, E, 60, 770, 1380, 860), (wt("agent2", "commits"), E, 60, 1415, 2280, 1610)], cards=[(-1, E, "k_agent_tr")]),
    shot("agent3A", "T12", 100.0, ["agent3"], freeze=True, dur=1.4, cards=[(-1, E, "k_agent_tr")]),
    shot("agent3B", "T12", 152.0, [], freeze=True, dur=rest("agent3", 1.4, 0.1),
         boxes=[(0.15, E, 0, 1205, 2860, 1290)], cards=[(0.15, E, "k_agent3_tr")]),
    shot("agent3C", "T12", 205.0, [], freeze=True, dur=1.2, boxes=[(0.15, E, 20, 935, 2845, 1020)], cards=[(-1, E, "k_agent3_tr")]),
    # 14. The known issue is accepted
    shot("acceptA", "T13", 4.0, ["accept"], dur=1.8, xfade=0.4, boxes=[(0.45, E, 810, 1305, 1290, 1350)], cards=[(0.25, E, "k_accept_tr")]),
    shot("acceptB", "T13", 43.0, [], dur=rest("accept", 1.8, 0.2), xfade=0.3,
         boxes=[(0.2, E, 225, 720, 1170, 795)], cards=[(-1, E, "k_accept_tr")]),
    # 15. The check by hand, from For you
    shot("byhandA", "T15", 6.0, ["byhand"], dur=3.0, speed=1.4, xfade=0.4, boxes=[(0.35, E, 110, 640, 1420, 770)],
         cards=[(0.35, E, "k_byhand_bl")]),
    shot("byhandB", "T15", 23.6, [], dur=1.7, speed=1.4),
    shot("byhandB2", "T15", 28.0, [], dur=1.2, speed=1.35, xfade=0.25),
    shot("byhandC", "T15", 60.6, [], dur=3.1, speed=1.4, xfade=0.3, boxes=[(0.25, E, 90, 960, 1765, 1220)],
         cards=[(0.25, E, "k_byhand2_tr")]),
    shot("byhandD", "T15", 69.0, [], dur=rest("byhand", 9.0, 0.3, 1.6),
         boxes=[(0.25, E, 1655, 850, 1800, 890)], cards=[(-1, E, "k_byhand2_tr")]),
    # 16. The workflow validator, approval, Done
    shot("validatorA", "T16", 29.0, ["validator"], dur=2.0, xfade=0.4, cards=[(0.25, E, "k_validator_tr")]),
    shot("validatorB", "T16", 35.6, [], dur=rest("validator", 2.0, 0.2),
         boxes=[(0.25, E, 80, 1325, 945, 1600)], cards=[(-1, E, "k_validator_tr")]),
    shot("approveA", "T16", 73.4, ["approve"], dur=2.0, speed=2.7, xfade=0.3, cards=[(0.25, E, "k_approve_br")]),
    shot("approveB", "T16", 84.6, [], dur=1.5, boxes=[(0.15, E, 100, 1005, 1310, 1060), (0.45, E, 1480, 865, 1760, 910)],
         cards=[(-1, E, "k_approve_br")]),
    shot("approveC", "T16", 95.5, [], dur=1.5, xfade=0.25, boxes=[(0.25, E, 1890, 210, 2300, 262)], cards=[(-1, E, "k_approve_br")]),
    # 17. The activity tab and the lozenge
    shot("activity", "T17", 14.0, ["activity"], extra=0.1, xfade=0.4,
         boxes=[(0.35, E, 55, 895, 345, 935), (wt("activity", "runs"), E, 60, 1095, 1810, 1600)], cards=[(0.35, E, "k_activity_tr")]),
    shot("lozenge", "T17", 46.0, ["lozenge"], extra=0.3, xfade=0.4, boxes=[(0.25, E, 1890, 1420, 2790, 1480)],
         cards=[(0.25, E, "k_lozenge_tl")]),
    # 18. Infographic: built on Atlassian
    card_slide("mods", "mods", 0.35, [(0.2, "m_title"), ("panel", "m_card0"), ("activity", "m_card1"), ("lozenge", "m_card2"),
                                    ("validator", "m_card3"), ("rovo", "m_card4"), ("page", "m_card5"),
                                    ("selection", "m_card6"), ("byline", "m_card7"), ("MCP", "m_mcp")]),
    # 19. Check a sentence of the spec on the app
    shot("check", "T8b", 9.0, ["check"], extra=0.15, speed=2.6, xfade=0.4,
         boxes=[(0.23, 1.15, 985, 1010, 1525, 1058), (1.23, 3.0, 1540, 1245, 2310, 1295), (4.46, E, 830, 1260, 1630, 1400)],
         cards=[(0.35, E, "k_check_tr")]),
    shot("checkresA", "T8b", 152.5, ["checkres"], dur=3.6, xfade=0.3, boxes=[(0.35, E, 860, 1345, 1650, 1615)], cards=[(0.35, E, "k_checkres_tr")]),
    # the result popup holds still from 170.5 to 173.5 s, then scrolls: a still frame so the boxes stay on their text
    shot("checkresB", "T8b", 172.0, [], freeze=True, dur=rest("checkres", 3.6, 0.2),
         boxes=[(0.2, E, 950, 540, 1600, 610), (0.7, E, 830, 820, 1270, 1050)], cards=[(-1, E, "k_checkres_tr")]),
    # 20. The byline, and the part ends on it
    shot("bylineA", "T18", 5.0, ["byline"], dur=2.0, xfade=0.4, cards=[(0.25, E, "k_byline_bl")]),
    shot("bylineB", "T18", 12.0, [], dur=2.6, boxes=[(0.2, E, 1830, 770, 2400, 1140), (1.2, E, 1830, 1150, 2400, 1600)],
         cards=[(-1, E, "k_byline_bl")]),
    shot("bylineC", "T18", 26.5, [], dur=1.8, xfade=0.3, boxes=[(0.25, E, 1755, 500, 2180, 540)], cards=[(-1, E, "k_byline_bl")]),
]

# step tracker (overlays s_1..s_11, top left): rises in on the first shot of each step, then stays put
_STEP_SHOTS = [["ticketA", "ticketB", "prA", "prB", "ask", "yes", "writtenA", "writtenB"], ["guide"],
               ["signinA", "signinB", "signinC", "signinD", "signinE"], ["agA", "agB", "agC", "agD", "agE", "agF", "agG"],
               ["failA", "failB", "logs", "seen", "code", "bugA", "bugB", "bugC", "bugD"], ["knownA", "knownB", "knownC"],
               ["agentA", "agentB", "agent2", "agent3A", "agent3B", "agent3C"],
               ["acceptA", "acceptB", "byhandA", "byhandB", "byhandB2", "byhandC", "byhandD"],
               ["validatorA", "validatorB", "approveA", "approveB", "approveC"], ["activity", "lozenge"],
               ["check", "checkresA", "checkresB", "bylineA", "bylineB", "bylineC"]]
STEP_OF = {name: i for i, names in enumerate(_STEP_SHOTS, 1) for name in names}
_prev = None
for _s in SHOTS:
    n = STEP_OF.get(_s["name"])
    if n:
        _s.setdefault("layers", []).append((0.25 if n != _prev else -1, 99, f"s_{n}", "rise"))
    _prev = n


def main():
    shots = SHOTS
    if len(sys.argv) > 2:
        names = [s["name"] for s in SHOTS]
        shots = SHOTS[names.index(sys.argv[1]):names.index(sys.argv[2]) + 1]
    os.makedirs(f"{ROOT}/renders", exist_ok=True)
    tag = "" if shots is SHOTS else f"-{sys.argv[1]}-{sys.argv[2]}"
    render(shots, f"{ROOT}/renders/part3-video{tag}.mp4")
    t, vo = 0.0, []
    for s in shots:
        for lid, at in s["vo"]:
            vo.append((lid, round(t + at, 3)))
        t += s["dur"]
    json.dump({"duration": round(t, 2), "vo": vo}, open(f"{ROOT}/renders/part3-vo{tag}.json", "w"), indent=1)
    print("total", round(t, 1), "s")


if __name__ == "__main__":
    main()
