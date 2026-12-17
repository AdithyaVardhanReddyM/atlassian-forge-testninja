"""The same screen on two platforms (iPhone and Android, or Chrome and another browser), with the
differences a user would notice called out.

First the two screens' elements are matched by their words (elements.py): what one platform shows
and the other does not, words that differ (case included), a switch on one side where the other
shows text, a box ticked on one side only, rows in a different order. Then the model looks at the
two pictures once, with those candidates numbered on them: it keeps the differences a user would
notice, merges the ones that are the same thing ("On" written out on iPhone, a switch on Android),
marks what is only each platform's own look (a back arrow, a switch's style, the status bar) as
normal, and adds what the element lists cannot show (an icon, a colour, a layout).

Boxes are kept as fractions of each picture, since the two pictures differ in size.
"""

from __future__ import annotations

import asyncio
import logging
import re
from difflib import SequenceMatcher
from pathlib import Path

from .vision import ask_json, box_from, data_url, draw_boxes, fit, side_by_side

log = logging.getLogger("testninja.platforms")

# Phone furniture that is not the app's: the clock, battery and signal in the status bar.
STATUS = re.compile(r"^(\d{1,2}:\d{2}(\s?[ap]m)?|\d{1,3}\s?%|lte|5g|4g|3g|wi-?fi|carrier|"
                    r"battery.*|signal.*|no sim|vpn)$", re.I)
CONTROLS = {"switch", "checkbox", "slider", "textbox", "combobox", "radio"}
KINDS = ("missing", "wording", "control", "state", "order", "layout", "style", "content")
MAX_CANDIDATES = 16
LABEL = {"ios": "iPhone", "android": "Android", "desktop": "Chrome", "firefox": "Firefox",
         "edge": "Microsoft Edge", "safari": "Safari on iPhone", "phone": "Chrome (phone size)"}
# Which screens of one run are compared with which.
PAIRS = (("ios", "android"), ("desktop", "firefox"), ("desktop", "edge"), ("phone", "safari"))

PROMPT = """\
Two screenshots of the same screen of an app, taken at the same point of the same test: on the
left {a}, on the right {b}. Numbered red boxes mark candidate differences found by comparing the
two screens' element lists:
{candidates}

Decide what a user would notice as a real difference between the two platforms:
- Keep a candidate when it is a real visible difference. Drop it when both pictures really show the
  same thing (the element lists just named it differently).
- Merge candidates that are one difference (e.g. "On" written as text on one side and a switch on
  the other side is one "control" difference).
- Mark platformNormal true when the difference is only each platform's own convention: back arrow
  vs back button, the style of switches, tab bars and navigation bars, title alignment, system
  fonts, status bar, date pickers, share sheets, scroll indicators.
- Add up to 4 clear differences the list missed (an icon, a colour, a missing image, a different
  layout), with boxes as fractions of each picture: [x, y, width, height], 0 to 1, null when the
  thing is absent on that side.

Answer JSON only:
{{"summary": "one sentence a tester would write about how the two compare",
  "differences": [{{"candidates": [numbers it covers, or empty for a new one],
     "what": "under 18 words, naming the element and both sides, e.g. Notifications shows 'On'
              on iPhone but a switch on Android",
     "kind": "missing|wording|control|state|order|layout|style|content",
     "platformNormal": true|false, "severity": "high|medium|low",
     "a": [x, y, w, h] or null, "b": [x, y, w, h] or null}}]}}
"""

# The same screen reached from two countries (places): what a visitor there gets is the point.
PLACES_PROMPT = PROMPT.replace(
    "Two screenshots of the same screen of an app, taken at the same point of the same test: on "
    "the\nleft {a}, on the right {b}.",
    "Two screenshots of the same screen of an app, taken at the same point of the same test, by "
    "visitors\nfrom two countries: on the left from {a}, on the right from {b}. Each browser "
    "used its country's\nlanguage and time zone.").replace(
    "Decide what a user would notice as a real difference between the two platforms:",
    "Decide what a user would notice as a real difference between the two countries:").replace(
    """- Mark platformNormal true when the difference is only each platform's own convention: back arrow
  vs back button, the style of switches, tab bars and navigation bars, title alignment, system
  fonts, status bar, date pickers, share sheets, scroll indicators.""",
    """- Mark platformNormal true when the difference is what a visitor from that country should get:
  text translated into the country's language, the local currency, local number, date and time
  formats, a cookie banner the law there asks for. Keep it false when something looks wrong for
  that country: a price in another country's currency, text left in another language, a feature,
  product or option missing in one country, a layout broken by longer words, an error.""")


def norm(text: str) -> str:
    t = " ".join((text or "").split()).strip(" .:;,›>‹<→←•·|").casefold()
    return re.sub(r"\s+", " ", t)


# Elements that are the phone's, not the app's: scroll indicators, the window itself.
FURNITURE = re.compile(r"scroll ?bar|scroll indicator|^(application|window)$", re.I)


def _usable(item: dict, width: float, height: float) -> bool:
    t = item.get("text") or ""
    b = item["box"]
    if not t and item.get("role") not in CONTROLS:
        return False
    # The status bar (time, signal, battery, notification icons) sits in the top few percent.
    if b["y"] + b["h"] <= 0.065 * height or (b["y"] < 0.07 * height and STATUS.match(t.strip())):
        return False
    if FURNITURE.search(t) or FURNITURE.search(item.get("role") or ""):
        return False
    if b["w"] >= 0.95 * width and b["h"] >= 0.85 * height:
        return False                       # the app's whole window
    return b["w"] >= 3 and b["h"] >= 3


def _clean(items: list[dict], width: float, height: float) -> list[dict]:
    """The app's own elements, each once: the same words in nearly the same place are one
    element (a heading and its text), and words inside a control that carries them are the
    control's."""
    kept: list[dict] = []
    for it in items:
        if not _usable(it, width, height):
            continue
        dup = False
        for k in kept:
            if norm(k["text"]) == norm(it["text"]) and _overlap(k["box"], it["box"]) > 0.6:
                dup = True
                break
            if it["text"] and k["text"] and norm(it["text"]) != norm(k["text"]) \
                    and norm(it["text"]) in norm(k["text"]) and _inside(it["box"], k["box"]):
                dup = True
                break
        if not dup:
            kept.append(it)
    return kept


def _overlap(a: dict, b: dict) -> float:
    x = max(0.0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]))
    y = max(0.0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
    inter = x * y
    small = min(a["w"] * a["h"], b["w"] * b["h"]) or 1
    return inter / small


def _inside(a: dict, b: dict) -> bool:
    return _overlap(a, b) > 0.9 and a["w"] * a["h"] <= b["w"] * b["h"]


def frac(box: dict | None, w: float, h: float) -> dict | None:
    if not box or not w or not h:
        return None
    return {"x": round(max(0.0, box["x"] / w), 4), "y": round(max(0.0, box["y"] / h), 4),
            "w": round(min(1.0, box["w"] / w), 4), "h": round(min(1.0, box["h"] / h), 4)}


def _lis(seq: list[float]) -> set[int]:
    """Indexes of a longest increasing run in seq (what stayed in order)."""
    import bisect
    tails: list[float] = []
    tails_i: list[int] = []
    prev = [-1] * len(seq)
    for i, v in enumerate(seq):
        k = bisect.bisect_left(tails, v)
        if k == len(tails):
            tails.append(v)
            tails_i.append(i)
        else:
            tails[k] = v
            tails_i[k] = i
        prev[i] = tails_i[k - 1] if k else -1
    keep: set[int] = set()
    i = tails_i[-1] if tails_i else -1
    while i >= 0:
        keep.add(i)
        i = prev[i]
    return keep


def candidates(a: dict | None, b: dict | None, a_name: str, b_name: str) -> list[dict]:
    """Differences between two screens' element lists, with boxes as fractions."""
    if not a or not b:
        return []
    wa, ha, wb, hb = a["w"], a["h"], b["w"], b["h"]
    ia = _clean(a["items"], wa, ha)
    ib = _clean(b["items"], wb, hb)
    used_b: set[int] = set()
    pairs: list[tuple[dict, dict]] = []
    rest_a: list[dict] = []
    out: list[dict] = []

    def add(kind, what, labels, x=None, y=None):
        out.append({"kind": kind, "what": what, "labels": labels,
                    "a": frac(x["box"], wa, ha) if x else None,
                    "b": frac(y["box"], wb, hb) if y else None})
    # Same words (letter case aside): the closest one by its place down the screen.
    for x in ia:
        if not x["text"]:
            rest_a.append(x)
            continue
        key = norm(x["text"])
        best, best_d = None, 9.0
        for j, y in enumerate(ib):
            if j in used_b or not y["text"] or norm(y["text"]) != key:
                continue
            d = abs(x["box"]["y"] / ha - y["box"]["y"] / hb)
            if d < best_d:
                best, best_d = j, d
        if best is None:
            rest_a.append(x)
            continue
        used_b.add(best)
        pairs.append((x, ib[best]))
    rest_b = [y for j, y in enumerate(ib) if j not in used_b]
    # Words that differ a little: the same element with other wording.
    for x in list(rest_a):
        if len(norm(x["text"])) < 3:
            continue
        best, best_r = None, 0.0
        for y in rest_b:
            if len(norm(y["text"])) < 3:
                continue
            r = SequenceMatcher(None, norm(x["text"]), norm(y["text"])).ratio()
            if r > best_r:
                best, best_r = y, r
        if best is not None and best_r >= 0.78:
            rest_a.remove(x)
            rest_b.remove(best)
            add("wording", f"“{x['text'][:60]}” on {a_name}, “{best['text'][:60]}” on {b_name}",
                [x["text"], best["text"]], x, best)
    for x, y in pairs:
        if " ".join(x["text"].split()) != " ".join(y["text"].split()):
            add("wording", f"“{x['text'][:60]}” on {a_name}, “{y['text'][:60]}” on {b_name}",
                [x["text"], y["text"]], x, y)
        rx, ry = x.get("role"), y.get("role")
        if (rx in CONTROLS or ry in CONTROLS) and rx != ry:
            if rx in CONTROLS and ry in CONTROLS:
                what = f"“{x['text'][:50]}” is a {rx} on {a_name} but a {ry} on {b_name}"
            else:
                # Plain text on the other side is a visible difference; anything else (an
                # unnamed "other") is a control the platform does not announce as one.
                (c, cn), (o, on_) = ((rx, a_name), (ry, b_name)) if rx in CONTROLS \
                    else ((ry, b_name), (rx, a_name))
                what = (f"“{x['text'][:50]}” is a {c} on {cn} but text on {on_}" if o == "text"
                        else f"“{x['text'][:50]}” is a {c} on {cn} but not announced as one on "
                             f"{on_}")
            add("control", what, [x["text"]], x, y)
        elif x.get("checked") is not None and y.get("checked") is not None \
                and x["checked"] != y["checked"]:
            add("state", f"“{x['text'][:50]}” is {'on' if x['checked'] else 'off'} on {a_name} "
                         f"but {'on' if y['checked'] else 'off'} on {b_name}", [x["text"]], x, y)
    # Order: elements of one column that come in another order. Only clear swaps count: an
    # element two or more places from where it is on the other platform, among rows (elements
    # that start near the left edge), so a row added above does not make everything "move".
    rows = [(x, y) for x, y in pairs if x["box"]["x"] < 0.3 * wa and y["box"]["x"] < 0.3 * wb]
    if len(rows) >= 4:
        by_a = sorted(rows, key=lambda p: p[0]["box"]["y"])
        by_b = sorted(rows, key=lambda p: p[1]["box"]["y"])
        rank_b = {id(p[0]): i for i, p in enumerate(by_b)}
        keep = _lis([rank_b[id(p[0])] for p in by_a])
        moved = [p for i, p in enumerate(by_a) if i not in keep
                 and abs(i - rank_b[id(p[0])]) >= 1]
        if 0 < len(moved) <= 2:
            for x, y in moved:
                add("order", f"“{x['text'][:50]}” comes in a different place in the list",
                    [x["text"]], x, y)
    def name(item: dict, items: list[dict]) -> str:
        """An element's words, or for an unlabelled control (a switch), the row it sits on."""
        if item["text"]:
            return f"{(item['role'] or 'text').capitalize()} “{item['text'][:60]}”"
        cy = item["box"]["y"] + item["box"]["h"] / 2
        row = next((o for o in items if o is not item and o["text"]
                    and o["box"]["y"] <= cy <= o["box"]["y"] + o["box"]["h"]), None)
        return (f"A {item['role'] or 'control'}" + (f" on the “{row['text'][:50]}” row"
                                                    if row else ""))
    for x in rest_a[:8]:
        add("missing", f"{name(x, ia)} on {a_name}, not on {b_name}",
            [x["text"] or x["role"]], x, None)
    for y in rest_b[:8]:
        add("missing", f"{name(y, ib)} on {b_name}, not on {a_name}",
            [y["text"] or y["role"]], None, y)
    for i, c in enumerate(out[:MAX_CANDIDATES], 1):
        c["n"] = i
    return out[:MAX_CANDIDATES]


def _union(boxes: list[dict | None]) -> dict | None:
    bs = [b for b in boxes if b]
    if not bs:
        return None
    x0 = min(b["x"] for b in bs)
    y0 = min(b["y"] for b in bs)
    x1 = max(b["x"] + b["w"] for b in bs)
    y1 = max(b["y"] + b["h"] for b in bs)
    return {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}


async def compare(a_png: str | Path, a_snap: dict | None, a_screen: str, b_png: str | Path,
                  b_snap: dict | None, b_screen: str, usage: dict, *, a_label: str | None = None,
                  b_label: str | None = None, places: bool = False) -> dict:
    """The differences between two screenshots of the same screen. Returns
    {state, summary, differences: [{n, kind, what, a, b, platformNormal, severity, labels}]}."""
    from PIL import Image
    # Short names read better in the differences ("on iPhone, not on Android"); the device
    # labels stay with the pictures.
    a_name, b_name = LABEL.get(a_screen, a_label or a_screen), LABEL.get(b_screen, b_label or b_screen)
    if places:
        a_name, b_name = a_label or a_screen, b_label or b_screen
    ia, ib = Image.open(a_png), Image.open(b_png)
    cands = candidates(a_snap, b_snap, a_name, b_name)
    # The pictures the model reads: both at one height, candidates numbered on each side.
    height = 1000 if max(ia.height / ia.width, ib.height / ib.width) > 1.2 else 700
    fa, fb = fit(ia, height=height), fit(ib, height=height)
    if fa.width > 1100:
        fa = fit(fa, width=1100)
    if fb.width > 1100:
        fb = fit(fb, width=1100)
    left = draw_boxes(fa, [(c["n"], _px(c["a"], fa)) for c in cands if c["a"]])
    right = draw_boxes(fb, [(c["n"], _px(c["b"], fb)) for c in cands if c["b"]])
    listing = "\n".join(f"{c['n']}. [{c['kind']}] {c['what']}" for c in cands) or \
        "(no element lists were available: compare the pictures)"
    answer = await ask_json((PLACES_PROMPT if places else PROMPT).format(
        a=a_name, b=b_name, candidates=listing),
                            [data_url(side_by_side(left, right))], usage)
    by_n = {c["n"]: c for c in cands}
    diffs: list[dict] = []
    summary = ""
    if answer and isinstance(answer.get("differences"), list):
        summary = str(answer.get("summary") or "")[:400]
        for d in answer["differences"][:20]:
            if not isinstance(d, dict):
                continue
            covered = [by_n[n] for n in (d.get("candidates") or []) if isinstance(n, int)
                       and n in by_n]
            a_box = _union([c["a"] for c in covered])
            b_box = _union([c["b"] for c in covered])
            if not covered:
                a_box = _frac_of(box_from(d.get("a"), 1, 1)) if d.get("a") else None
                b_box = _frac_of(box_from(d.get("b"), 1, 1)) if d.get("b") else None
                if not a_box and not b_box:
                    continue
            kind = d.get("kind") if d.get("kind") in KINDS else (covered[0]["kind"] if covered
                                                                  else "layout")
            what = " ".join(str(d.get("what") or (covered[0]["what"] if covered else "")).split())
            if not what:
                continue
            diffs.append({"kind": kind, "what": what[:240], "a": a_box, "b": b_box,
                          "platformNormal": bool(d.get("platformNormal")),
                          "severity": d.get("severity") if d.get("severity") in
                          ("high", "medium", "low") else "medium",
                          "labels": [lbl for c in covered for lbl in c["labels"]][:4]
                          or [what[:80]]})
    else:
        # No answer from the model: the element differences stand on their own.
        diffs = [{**{k: c[k] for k in ("kind", "what", "a", "b", "labels")},
                  "platformNormal": False, "severity": "medium"} for c in cands]
    diffs.sort(key=lambda d: (d["platformNormal"], (d["a"] or d["b"] or {}).get("y", 1)))
    for i, d in enumerate(diffs, 1):
        d["n"] = i
    real = [d for d in diffs if not d["platformNormal"]]
    if not summary:
        summary = (f"{len(real)} difference{'s' if len(real) != 1 else ''} between {a_name} and "
                   f"{b_name}." if real else f"{a_name} and {b_name} show the same screen.")
    return {"state": "different" if real else "same", "summary": summary, "differences": diffs}


def _px(f: dict | None, img) -> dict:
    return {"x": f["x"] * img.width, "y": f["y"] * img.height, "w": f["w"] * img.width,
            "h": f["h"] * img.height}


def _frac_of(b: dict | None) -> dict | None:
    if not b:
        return None
    return {k: round(max(0.0, min(1.0, float(b[k]))), 4) for k in ("x", "y", "w", "h")}


async def compare_pairs(captures: list[dict], usage: dict, upload=None,
                        limit: int = 8) -> list[dict]:
    """Every criterion checked on both screens of a pair, compared. `captures`: one per checked
    criterion and screen: {criterion, position, screen, label, png, snap, imagePath, width,
    height}. Returns the records the backend keeps."""
    by_key: dict[tuple, dict] = {}
    for c in captures:
        if c.get("png") and c.get("criterion"):
            by_key[(c["criterion"], c["screen"], c.get("place"))] = c
    places = list(dict.fromkeys(c.get("place") for c in captures))
    jobs = []
    for crit in dict.fromkeys(c["criterion"] for c in captures if c.get("criterion")):
        # The same place on two platforms.
        for place in places:
            for sa, sb in PAIRS:
                a, b = by_key.get((crit, sa, place)), by_key.get((crit, sb, place))
                if a and b:
                    jobs.append((crit, a, b, False))
        # The same screen from two places: the run's first place against each other one.
        for screen in dict.fromkeys(c["screen"] for c in captures):
            group = [by_key[(crit, screen, p)] for p in places if p and (crit, screen, p) in by_key]
            jobs += [(crit, group[0], other, True) for other in group[1:]]
    jobs.sort(key=lambda j: not j[3])         # countries first: what the run was asked for
    jobs = jobs[:limit]
    sem = asyncio.Semaphore(3)

    def slot(c: dict) -> str:
        return f"{c['screen']}@{c['place']}" if c.get("place") else c["screen"]

    async def one(crit, a, b, by_place):
        async with sem:
            try:
                res = await compare(a["png"], a.get("snap"), a["screen"], b["png"], b.get("snap"),
                                    b["screen"], usage,
                                    a_label=a.get("placeLabel") if by_place else a.get("label"),
                                    b_label=b.get("placeLabel") if by_place else b.get("label"),
                                    places=by_place)
            except Exception as err:  # one comparison must not cost the others
                log.warning("comparing %s and %s failed: %s", a["screen"], b["screen"], err)
                res = {"state": "failed", "summary": "TestNinja could not compare these "
                                                     "screens.", "differences": []}
        return {"criterion": crit, "path": a.get("path") or b.get("path"),
                "positionA": a.get("position"), "positionB": b.get("position"),
                "screenA": slot(a), "screenB": slot(b),
                "labelA": (a.get("placeLabel") if by_place else None) or a.get("label")
                or LABEL.get(a["screen"]),
                "labelB": (b.get("placeLabel") if by_place else None) or b.get("label")
                or LABEL.get(b["screen"]),
                "kind": "places" if by_place else "platforms",
                "imageA": a.get("imagePath"), "imageB": b.get("imagePath"),
                "widthA": a.get("width"), "heightA": a.get("height"),
                "widthB": b.get("width"), "heightB": b.get("height"), **res}
    return list(await asyncio.gather(*(one(*j) for j in jobs)))
