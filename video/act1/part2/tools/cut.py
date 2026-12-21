"""Part 2 edit: the shot list (Brindlepay on GitHub and phones, AI checks, Rovo, the release view).
Every take plays full frame (no camera moves). Boxes and cards are timed to the narration's words.
usage: python3 tools/cut.py [first_shot last_shot]   ->  renders/part2-video.mp4 + renders/part2-vo.json
Box coordinates are in source px of the 2880x1620 takes in hi/.
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compose import render

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = json.load(open(f"{ROOT}/audio/lines.json"))
WORDS = json.load(open(f"{ROOT}/audio/lines-words.json"))
LEAD, TAIL = 0.15, 0.35
GAP = 0.15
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


# the comment line is spread over five pieces of the comment take (G2c), cut where the page is still
C = lambda w, n=0: wt("comment", w, n)
B = lambda w, n=0: wt("bb", w, n)
WT = lambda lid, w, n=0: wt(lid, w, n, at=0.0)
K = lambda w, n=0: wt("keyboard", w, n)
SHOTS = [
    # 1. Chapter card
    dict(name="chapter", src=None, t0=0, dur=round(0.35 + L["chap"] + 0.9, 2), cam=[], vo=[("chap", 0.35)],
         layers=[(0.0, 99, "c_pay1", "rise"), (0.25, 99, "c_pay2", "rise"), (0.6, 99, "c_pay3", "rise")]),
    # 2. The ticket, opened from the board
    shot("ticket", "J1", 25.3, ["ticket"], extra=0.8, xfade=0.4,
         boxes=[(wt("ticket", "$43"), wt("ticket", "and", 0) - 0.1, 195, 900, 1690, 1010),
                (wt("ticket", "request"), E, 195, 1078, 1500, 1138)],
         cards=[(3.6, E, "k_ticket_br")]),
    # 3. The pull request opens; TestNinja's check starts; the GitHub Action hands over the builds
    shot("pr", "G1fix", 1.8, ["pr"], dur=4.2, xfade=0.4,
         boxes=[(0.6, 2.2, 1625, 1378, 2055, 1455)], cards=[(0.5, E, "k_pr_bl")]),
    shot("checkA", "G1fix", 27.8, ["check"], dur=2.6, xfade=0.3,
         boxes=[(0.4, E, 330, 545, 1385, 660)], cards=[(0.4, E, "k_check_tr")]),
    shot("checkB", "G1fix", 38.6, [], dur=2.4, boxes=[(0.3, E, 290, 628, 1975, 868)], cards=[(-1, E, "k_check_tr")]),
    shot("buildA", "A1", 29.6, ["build"], dur=2.4, xfade=0.3, cards=[(0.4, E, "k_build_tr")]),
    shot("buildB", "A1", 127.0, [], dur=1.7, cards=[(-1, E, "k_build_tr")]),
    shot("buildC", "A1", 208.6, [], dur=2.8, boxes=[(1.0, E, 895, 1292, 2715, 1352)], cards=[(-1, E, "k_build_tr")]),
    # 4. The finished comment, read top to bottom
    shot("commentA", "G2c", 26.6, ["comment"], dur=1.5, xfade=0.3,
         boxes=[(0.4, E, 320, 628, 1650, 728)], cards=[(0.5, E, "k_comment_tr")]),
    shot("commentB", "G2c", 29.3, [], dur=2.0, speed=3.0, cards=[(-1, E, "k_comment_tr")]),
    shot("commentC", "G2c", 36.0, [], freeze=True, dur=1.5,
         boxes=[(0.2, E, 295, 1175, 1810, 1412)], cards=[(-1, 1.3, "k_comment_tr")]),
    shot("commentD", "G2c", 52.0, [], freeze=True, dur=2.8, xfade=0.25,
         boxes=[(0.35, E, 295, 350, 1955, 712)], cards=[(0.3, E, "k_comment2_br")]),
    shot("commentE", "G2c", 60.0, [], freeze=True, dur=2.3,
         boxes=[(0.2, E, 295, 1082, 1765, 1148)], cards=[(-1, E, "k_comment2_br")]),
    # 5. The required check holds the merge
    shot("gate", "G3", 27.4, ["gate"], extra=0.4, xfade=0.3,
         boxes=[(1.6, E, 295, 742, 1985, 803), (wt("gate", "blocks"), E, 295, 1242, 705, 1308)],
         cards=[(0.5, E, "k_gate_tr")]),
    # 6. Into Jira from the comment's link, down to the panel
    shot("jiraA", "G2c", 60.6, ["jira"], dur=3.0, xfade=0.3,
         boxes=[(0.2, 1.7, 288, 1163, 942, 1232)]),
    shot("jiraB", "G2c", 65.6, [], dur=0.6),
    shot("jiraC", "G2c", 123.4, [], dur=2.9, speed=2.6, cards=[(0.4, E, "k_jira_br")]),
    shot("new", "G2c", 131.0, ["new"], extra=0.6,
         boxes=[(0.3, E, 95, 330, 1300, 690), (wt("new", "None"), E, 95, 1118, 1805, 1218)],
         cards=[(wt("new", "None"), E, "k_new_br")]),
    # 7. Watch it live, then both phones side by side
    shot("live", "V2", 58.0, ["live"], dur=round(LEAD + L["live"] + 0.8, 2), speed=1.6, xfade=0.3,
         patch=[(1046, 866, 1084, 916)], boxes=[(0.9, E, 798, 438, 1777, 1602)], cards=[(0.6, E, "k_live_tr")]),
    shot("phones", "P3", 2.6, ["phones"], extra=0.4, xfade=0.3, cards=[(1.0, E, "k_phones_tr")]),
    shot("keyA", "P3", 20.8, ["keyboard"], dur=3.6, speed=2.0),
    shot("keyB", "P3", 41.0, [], freeze=True, dur=round(LEAD + L["keyboard"] + TAIL + 0.4 - 3.6, 2),
         boxes=[(K("iPhone") - 3.6, E, 1100, 1080, 1615, 1156), (K("Android") - 3.6, E, 232, 1168, 788, 1545)],
         cards=[(K("iPhone") - 3.6, E, "k_keyboard_tr")]),
    shot("cent", "P3", 53.0, ["cent"], freeze=True, extra=0.6,
         boxes=[(wt("cent", "iPhone"), E, 1102, 642, 1613, 908), (wt("cent", "Android"), E, 262, 1006, 773, 1302)],
         cards=[(wt("cent", "iPhone"), E, "k_cent_tr")]),
    shot("table", "P3", 70.0, ["table"], freeze=True, extra=0.5,
         boxes=[(0.4, E, 98, 1288, 1802, 1562)], cards=[(0.5, E, "k_table_tr")]),
    # 8. The same flow on Bitbucket (Stayloft's PR #3): the page, the comment, the merge check, the card
    shot("bbA", "BB2", 25.6, ["bb"], dur=round(B("the", 1), 2), xfade=0.4, cards=[(0.5, E, "k_bb_bl")]),
    shot("bbB", "BB2", 47.5, [], freeze=True, dur=round(B("the", 3) - B("the", 1), 2),
         boxes=[(0.25, E, 298, 418, 1952, 908)], cards=[(-1, E, "k_bb_bl")]),
    shot("bbC", "BB2", 29.0, [], freeze=True, dur=round(B("and", 1) - B("the", 3), 2),
         boxes=[(0.25, E, 2195, 1476, 2602, 1538)], cards=[(-1, E, "k_bb_bl")]),
    shot("bbD", "BB2", 38.5, [], freeze=True, dur=round(LEAD + L["bb"] + TAIL + 0.6 - B("and", 1), 2),
         boxes=[(0.25, E, 2180, 590, 2815, 1425)], cards=[(-1, E, "k_bb_bl")]),
    # 9. AI checks: what they are (infographic), then Ask Penny's results
    dict(name="aiIntro", src=None, t0=0, dur=round(0.4 + L["ai"] + 0.8, 2), cam=[], xfade=0.5, vo=[("ai", 0.4)],
         layers=[(0.0, 99, "a_label", "rise"), (0.25, 99, "a_title", "rise"),
                 (round(0.4 + WT("ai", "chat"), 2), 99, "a_row1", "rise"),
                 (round(0.4 + WT("ai", "every"), 2), 99, "a_row2", "rise"),
                 (round(0.4 + WT("ai", "Test") - 0.2, 2), 99, "a_chat", "rise"),
                 (round(0.4 + WT("ai", "Test") + 0.2, 2), 99, "a_verify", "rise"),
                 (round(0.4 + WT("ai", "other"), 2), 99, "a_q", "rise"),
                 (round(0.4 + WT("ai", "typos"), 2), 99, "a_a", "rise"),
                 (round(0.4 + WT("ai", "checked"), 2), 99, "a_fail", "rise")]),
    shot("aiList", "AI1", 29.8, ["ai_n"], dur=4.7, speed=2.0, xfade=0.5,
         boxes=[(2.55, E, 128, 698, 1792, 938)], cards=[(2.25, E, "k_ai_tr")]),
    shot("aiES", "AI1", 84.0, ["ai_es"], extra=0.6,
         boxes=[(0.3, E, 468, 512, 1772, 583), (wt("ai_es", "English"), E, 98, 598, 1522, 852)],
         cards=[(wt("ai_es", "English"), E, "k_ai_es_br")]),
    shot("aiJB", "AI1", 104.0, ["ai_jb"], extra=0.6,
         boxes=[(0.3, E, 393, 428, 1767, 492), (wt("ai_jb", "internal"), E, 128, 742, 1502, 832)],
         cards=[(wt("ai_jb", "internal"), E, "k_ai_jb_br")]),
    # 10. Rovo: the modules (infographic), then each in use
    dict(name="mods", src=None, t0=0, dur=round(0.4 + L["mods"] + 0.8, 2), cam=[], xfade=0.5, vo=[("mods", 0.4)],
         layers=[(0.2, 99, "m_title", "rise"), (round(0.4 + WT("mods", "agent"), 2), 99, "m_card0", "rise"),
                 (round(0.4 + WT("mods", "actions"), 2), 99, "m_card1", "rise"),
                 (round(0.4 + WT("mods", "suite"), 2), 99, "m_card2", "rise")]),
    shot("rovo1", "V1", 27.0, ["rovo1"], dur=4.8, speed=2.0, xfade=0.5, patch=[(1046, 866, 1084, 916)],
         boxes=[(4.15, E, 68, 1103, 1792, 1212)], cards=[(0.6, E, "k_rovo1_br")]),
    shot("rovo1b", "V3b", 25.2, ["rovo1b"], dur=2.9, xfade=0.3,
         boxes=[(0.3, E, 68, 403, 1792, 502), (1.0, E, 168, 793, 1782, 1092)], cards=[(0.5, E, "k_rovo1b_br")]),
    shot("rovo1c", "V3b", 44.0, [], freeze=True, dur=round(LEAD + L["rovo1b"] + TAIL + 0.9 - 2.9, 2), xfade=0.25,
         boxes=[(0.2, E, 903, 398, 1397, 1102), (0.8, E, 163, 1398, 507, 1447)], cards=[(0.2, E, "k_rovo1c_br")]),
    shot("rovo2a", "C2", 17.8, ["rovo2"], dur=3.4, speed=2.6, xfade=0.3, cards=[(0.4, E, "k_rovo2_br")]),
    shot("rovo2b", "V4", 26.2, [], dur=1.8, xfade=0.3, boxes=[(0.3, E, 173, 443, 1777, 787)], cards=[(-1, E, "k_rovo2_br")]),
    shot("rovo2c", "V4", 35.4, [], dur=3.7, boxes=[(0.2, 2.2, 173, 593, 1792, 1027), (2.4, E, 918, 603, 1052, 747)],
         cards=[(0.2, E, "k_rovo2c_br")]),
    shot("rovo2d", "V4", 143.0, [], dur=3.2, xfade=0.3, cards=[(0.0, E, "k_rovo2c_br")]),
    shot("rovo3a", "C3", 18.0, ["rovo3"], dur=6.0, speed=1.5, xfade=0.3, cards=[(0.5, E, "k_rovo3_bl")]),
    shot("rovo3b", "C3", 36.0, [], dur=3.6, boxes=[(0.3, E, 2028, 258, 2862, 352), (1.1, E, 2028, 930, 2622, 988)],
         cards=[(-1, E, "k_rovo3_bl")]),
    # 10. The release view
    shot("board", "R2", 29.2, ["rel1"], extra=0.6, xfade=0.4,
         boxes=[(0.4, E, 958, 598, 1518, 902), (0.8, E, 958, 1183, 1518, 1487)], cards=[(0.4, E, "k_board_bl")]),
    shot("filter", "R2", 104.0, ["rel2"], extra=0.6, xfade=0.3,
         boxes=[(0.3, E, 518, 283, 2262, 352), (0.9, E, 38, 483, 2842, 647)], cards=[(0.3, E, "k_filter_bl")]),
    shot("dash", "R2", 182.0, ["rel3"], extra=0.8, xfade=0.3,
         boxes=[(0.3, E, 68, 268, 1432, 597), (0.8, E, 68, 648, 1432, 997)], cards=[(0.3, E, "k_dash_br")]),
    shot("conf", "CF2", 33.5, ["rel4"], extra=0.8, xfade=0.3,
         boxes=[(0.3, E, 988, 503, 2612, 937), (1.0, E, 988, 688, 2612, 762), (1.3, E, 988, 863, 2612, 937)],
         cards=[(0.4, E, "k_conf_br")]),
    shot("approvals", "R2", 398.0, ["approvals"], extra=0.8, xfade=0.3,
         boxes=[(0.4, E, 128, 943, 2772, 1062), (wt("approvals", "which"), E, 128, 1073, 2772, 1177)],
         cards=[(0.4, E, "k_approvals_bl")]),
]


# step tracker (overlays s_1..s_9, top left): rises in on the first shot of each step, then stays put
STEP_OF = {**dict.fromkeys(["ticket"], 1), **dict.fromkeys(["pr", "checkA", "checkB", "buildA", "buildB", "buildC"], 2),
           **dict.fromkeys(["commentA", "commentB", "commentC", "commentD", "commentE", "gate"], 3),
           **dict.fromkeys(["jiraA", "jiraB", "jiraC", "new"], 4),
           **dict.fromkeys(["live", "phones", "keyA", "keyB", "cent", "table"], 5),
           **dict.fromkeys(["bbA", "bbB", "bbC", "bbD"], 6), **dict.fromkeys(["aiList", "aiES", "aiJB"], 7),
           **dict.fromkeys(["rovo1", "rovo1b", "rovo1c", "rovo2a", "rovo2b", "rovo2c", "rovo2d", "rovo3a", "rovo3b"], 8),
           **dict.fromkeys(["board", "filter", "dash", "conf", "approvals"], 9)}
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
    render(shots, f"{ROOT}/renders/part2-video{tag}.mp4")
    t, vo = 0.0, []
    for s in shots:
        for lid, at in s["vo"]:
            vo.append((lid, round(t + at, 3)))
        t += s["dur"]
    json.dump({"duration": round(t, 2), "vo": vo}, open(f"{ROOT}/renders/part2-vo{tag}.json", "w"), indent=1)
    print("total", round(t, 1), "s")


if __name__ == "__main__":
    main()
