"""Design drift: a Figma frame against the page the team built, at the frame's width.

The backend gives each frame's picture (a short-lived Figma link) and its layers: every text with
its words, font size, weight, colour and place in the frame (backend design.py). The runner opens
the built page at the frame's width, freezes motion, takes a full-page screenshot and reads the
page's own elements the same way (elements.py). Then:

- texts are matched (same words first, then letter case only, then close wording);
- for each matched text: letter case, wording, font size (1 px or more), weight (a step or more),
  colour (clearly different), and the gap to the text above it, which shows spacing that drifted
  without counting every text pushed down by one change above it;
- texts in the design missing from the page, and texts on the page the design does not have,
  are listed too, with numbers, dates and names marked as possible placeholder content;
- the model looks at both pictures once, with the differences numbered on them: it words each one
  plainly, marks what is only placeholder data, and adds what the texts cannot show (an icon, an
  image, a border, a colour of a box).

Boxes are kept in each picture's own pixels (the design at the frame's size, the page at the same
width), so the results view can draw them on both.
"""

from __future__ import annotations

import io
import logging
import re
import statistics
from difflib import SequenceMatcher
from pathlib import Path

from .elements import DOM_JS, parse_dom
from .vision import ask_json, box_from, data_url, draw_boxes, fit, side_by_side

log = logging.getLogger("testninja.design")

MAX_DIFFS = 24
SIZE_PX = 1.0
WEIGHT_STEP = 100
COLOUR = 36            # largest channel difference that counts as another colour
GAP_PX = 6             # spacing difference to the text above
SHIFT_PX = 10          # left edge, after the page's own offset
CONTENT = re.compile(r"\d|@|\$|€|£|%|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\b", re.I)
SEP = "@@TNDESIGN@@"
FREEZE = ("(()=>{const s=document.createElement('style');s.textContent='*,*::before,*::after"
          "{animation:none!important;transition:none!important;caret-color:transparent!important}';"
          "document.head.appendChild(s);document.activeElement&&document.activeElement.blur&&"
          "document.activeElement.blur();window.scrollTo(0,0);return true})()")

PROMPT = """\
Left: a design frame from Figma ("{name}"). Right: the same screen as the team built it, at the
same width. Numbered red boxes mark differences found by comparing the texts of both:
{diffs}

For each numbered difference, say what it is in plain words for a designer and a developer, and
whether it is only placeholder content (sample names, numbers, dates or texts in the design that
real data replaces on the built screen; not a drift). Then add up to 5 clear visual differences the
list cannot show: a missing or different icon or image, a box or button in another colour, a
border, a corner radius, a different layout or alignment. Give their boxes as fractions of each
picture: [x, y, width, height], 0 to 1, null when absent on that side.

Answer JSON only:
{{"summary": "one sentence on how closely the built screen follows the design",
  "numbered": [{{"n": 1, "what": "under 18 words, e.g. 'Payment methods' row sits 8 px lower
     than designed", "content": true|false, "severity": "high|medium|low"}}],
  "added": [{{"what": "...", "kind": "icon|image|colour|border|layout|missing",
     "severity": "high|medium|low", "design": [x, y, w, h] or null,
     "built": [x, y, w, h] or null}}]}}
"""


def norm(text: str) -> str:
    return " ".join((text or "").split()).strip().casefold()


def _rgb(hex_: str | None) -> tuple[int, int, int] | None:
    if not hex_ or not re.fullmatch(r"#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?", hex_):
        return None
    return tuple(int(hex_[i:i + 2], 16) for i in (1, 3, 5))


def colour_distance(a: str | None, b: str | None) -> int | None:
    x, y = _rgb(a), _rgb(b)
    if not x or not y:
        return None
    return max(abs(p - q) for p, q in zip(x, y))


def _cased(text: str, case: str | None) -> str:
    if case == "UPPER":
        return text.upper()
    if case == "LOWER":
        return text.lower()
    if case == "TITLE":
        return " ".join(w[:1].upper() + w[1:] for w in text.split(" "))
    return text


def compare_texts(design: dict, built: dict) -> list[dict]:
    """Differences between a frame's texts and the built page's, in each picture's pixels.
    design: {width, height, texts: [{text, box, font, color}]}; built: parse_dom output."""
    d_texts = []
    for t in design.get("texts") or []:
        text = " ".join(_cased(t.get("text") or "", (t.get("font") or {}).get("case")).split())
        if text:
            d_texts.append({**t, "text": text})
    height = design.get("height") or 0
    # Built texts within the frame's height (plus a little): the rest of a long page is not in it.
    b_texts = [i for i in built.get("items") or [] if i["text"] and i["box"]["y"] < height * 1.15 + 40]
    used: set[int] = set()
    pairs: list[tuple[dict, dict, str]] = []
    rest_d: list[dict] = []
    for t in d_texts:
        best, best_d, how = None, 1e9, None
        for j, b in enumerate(b_texts):
            if j in used:
                continue
            if b["text"] == t["text"]:
                kind = "same"
            elif norm(b["text"]) == norm(t["text"]):
                kind = "case"
            else:
                continue
            dist = abs(b["box"]["y"] - t["box"]["y"]) + abs(b["box"]["x"] - t["box"]["x"]) / 4 + \
                (0 if kind == "same" else 40)
            if dist < best_d:
                best, best_d, how = j, dist, kind
        if best is None:
            rest_d.append(t)
            continue
        used.add(best)
        pairs.append((t, b_texts[best], how))
    rest_b = [b for j, b in enumerate(b_texts) if j not in used]
    for t in list(rest_d):
        if len(norm(t["text"])) < 3:
            continue
        best, best_r = None, 0.0
        for b in rest_b:
            r = SequenceMatcher(None, norm(t["text"]), norm(b["text"])).ratio()
            near = abs(b["box"]["y"] - t["box"]["y"]) < max(120, 0.15 * height)
            if r > best_r and near:
                best, best_r = b, r
        if best is not None and best_r >= 0.72:
            rest_d.remove(t)
            rest_b.remove(best)
            pairs.append((t, best, "wording"))
    out: list[dict] = []

    def add(kind, what, severity, d=None, b=None, content=False, detail=None):
        out.append({"kind": kind, "what": what, "severity": severity, "content": content,
                    "design": d["box"] if d else None, "built": b["box"] if b else None,
                    **({"detail": detail} if detail else {})})
    # The page's own offset (a centred layout, a different margin): left edges are compared
    # after taking it out.
    dx = statistics.median([b["box"]["x"] - t["box"]["x"] for t, b, _ in pairs]) if pairs else 0
    for t, b, how in pairs:
        label = t["text"][:60]
        if how == "case":
            add("wording", f"“{t['text'][:50]}” is written “{b['text'][:50]}”", "medium", t, b)
        elif how == "wording":
            add("wording", f"“{t['text'][:50]}” reads “{b['text'][:50]}”",
                "low" if CONTENT.search(t["text"]) else "medium", t, b,
                content=bool(CONTENT.search(t["text"])))
        f, bf = t.get("font") or {}, b.get("font") or {}
        if f.get("size") and bf.get("size") and abs(float(f["size"]) - float(bf["size"])) >= SIZE_PX:
            add("size", f"“{label}” is {bf['size']:g} px, designed at {float(f['size']):g} px",
                "medium", t, b)
        if f.get("weight") and bf.get("weight") and \
                abs(int(f["weight"]) - int(bf["weight"])) >= WEIGHT_STEP:
            add("weight", f"“{label}” has weight {bf['weight']}, designed at {f['weight']}",
                "low", t, b)
        dist = colour_distance(t.get("color", "")[:7] if t.get("color") else None,
                               (b.get("color") or "")[:7] or None)
        if dist is not None and dist >= COLOUR:
            add("colour", f"“{label}” is {b['color']}, designed in {t['color'][:7]}", "medium",
                t, b)
        shift = (b["box"]["x"] - t["box"]["x"]) - dx
        if abs(shift) >= SHIFT_PX:
            add("position", f"“{label}” starts {abs(shift):.0f} px further "
                            f"{'right' if shift > 0 else 'left'} than designed", "low", t, b)
    # Spacing: the gap from each text to the nearest text above it in the same column, design
    # against page. One change high up moves everything below it, but changes only one gap.
    ordered = sorted(pairs, key=lambda p: (p[0]["box"]["y"], p[0]["box"]["x"]))
    for i, (t, b, _) in enumerate(ordered):
        above = None
        for pt, pb, _k in reversed(ordered[:i]):
            tb, pbx = t["box"], pt["box"]
            same_column = min(tb["x"] + tb["w"], pbx["x"] + pbx["w"]) - max(tb["x"], pbx["x"]) > 0
            if same_column and pbx["y"] + pbx["h"] <= tb["y"] + 2:
                above = (pt, pb)
                break
        if not above:
            continue
        pt, pb = above
        gd = t["box"]["y"] - (pt["box"]["y"] + pt["box"]["h"])
        gb = b["box"]["y"] - (pb["box"]["y"] + pb["box"]["h"])
        if gd > -4 and abs(gb - gd) >= GAP_PX:
            add("spacing", f"Gap above “{t['text'][:50]}” is {gb:.0f} px, designed at "
                           f"{gd:.0f} px", "medium" if abs(gb - gd) >= 12 else "low", t, b)
    for t in rest_d[:10]:
        placeholder = bool(CONTENT.search(t["text"]))
        add("missing", f"“{t['text'][:60]}” from the design is not on the page",
            "low" if placeholder else "high", t, None, content=placeholder)
    for b in rest_b[:8]:
        if len(b["text"]) > 120:
            continue
        placeholder = bool(CONTENT.search(b["text"]))
        add("extra", f"“{b['text'][:60]}” is on the page but not in the design",
            "low" if placeholder else "medium", None, b, content=placeholder)
    rank = {"high": 0, "medium": 1, "low": 2}
    out.sort(key=lambda d: (d["content"], rank[d["severity"]],
                            (d["design"] or d["built"] or {}).get("y", 0)))
    out = out[:MAX_DIFFS]
    for i, d in enumerate(out, 1):
        d["n"] = i
    return out


async def check_design(browser, design: dict, url: str, *, workdir: Path, upload, usage: dict,
                       seq: int, steps=None, screen: str = "desktop") -> dict:
    """Compare one Figma frame with the page at `url`. Returns the record the backend keeps."""
    import httpx
    from PIL import Image
    base = {k: design.get(k) for k in ("fileKey", "nodeId", "url", "name", "path", "source")}
    base.update(pageUrl=url, screen=screen, width=design.get("width"),
                height=design.get("height"))
    if steps:
        steps.add("page", f"Comparing {design.get('name') or 'the design'} with the built page",
                  screen=screen, url=url)
    # The design, as Figma draws it.
    local_design = workdir / f"design-{seq}.png"
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as http:
            r = await http.get(design["imageUrl"])
            r.raise_for_status()
        local_design.write_bytes(r.content)
    except Exception as err:
        log.warning("figma picture: %s", err)
        return {**base, "state": "failed", "note": "Figma's picture of the frame could not be "
                                                   "downloaded."}
    width, height = int(design["width"]), int(design["height"])
    # The built page at the frame's width.
    png = f"/tmp/design-built-{seq}.png"
    await browser.browser("set", "viewport", str(width), str(max(600, min(height, 1400))), "1",
                          check=False)
    try:
        outs = await browser.browser_many(
            [["open", url], ["wait", "--load", "networkidle"], ["wait", "700"], ["eval", FREEZE],
             ["wait", "250"], ["screenshot", png, "--full"], ["eval", "--json", DOM_JS]],
            separator=SEP, timeout=180)
    except Exception as err:
        log.warning("built page %s: %s", url, err)
        return {**base, "state": "failed", "note": "The built page could not be opened."}
    built = parse_dom(outs[6]) or {"items": []}
    local_built = workdir / f"design-built-{seq}.png"
    try:
        await browser.download(png, str(local_built))
    except Exception as err:
        log.warning("built screenshot: %s", err)
        return {**base, "state": "failed", "note": "The built page could not be captured."}
    diffs = compare_texts(design, built)
    d_img, b_img = Image.open(local_design).convert("RGB"), Image.open(local_built).convert("RGB")
    # Figma draws at scale 1: the frame's own pixels. The page's screenshot is at the same width.
    if d_img.width != width:
        d_img = d_img.resize((width, round(d_img.height * width / d_img.width)))
    b_img = b_img.crop((0, 0, b_img.width, min(b_img.height, max(height * 2, height + 400), 4000)))
    # One look by the model, the differences numbered on both pictures.
    dl = draw_boxes(d_img, [(d["n"], d["design"]) for d in diffs if d["design"]])
    bl = draw_boxes(b_img, [(d["n"], d["built"]) for d in diffs if d["built"]])
    scale_h = 1400
    pair = side_by_side(fit(dl, height=scale_h), fit(bl.crop((0, 0, bl.width,
                                                             min(bl.height, d_img.height + 200))),
                                                     height=scale_h))
    pair = fit(pair, width=2000)
    listing = "\n".join(f"{d['n']}. [{d['kind']}] {d['what']}" for d in diffs) or "(none found)"
    answer = await ask_json(PROMPT.format(name=design.get("name") or "frame", diffs=listing),
                            [data_url(pair, 78)], usage)
    summary = ""
    if answer:
        summary = str(answer.get("summary") or "")[:400]
        by_n = {d["n"]: d for d in diffs}
        for a in answer.get("numbered") or []:
            if not isinstance(a, dict):
                continue
            d = by_n.get(a.get("n")) if isinstance(a.get("n"), int) else None
            if not d:
                continue
            if a.get("what"):
                d["detail"] = d["what"]
                d["what"] = " ".join(str(a["what"]).split())[:240]
            d["content"] = bool(a.get("content")) or d["content"]
            if a.get("severity") in ("high", "medium", "low"):
                d["severity"] = a["severity"]
        for a in (answer.get("added") or [])[:5]:
            if not isinstance(a, dict) or not a.get("what"):
                continue
            db = box_from(a.get("design"), d_img.width, d_img.height) if a.get("design") else None
            bb = box_from(a.get("built"), b_img.width, min(b_img.height, d_img.height + 200)) \
                if a.get("built") else None
            if not db and not bb:
                continue
            diffs.append({"kind": str(a.get("kind") or "layout")[:20],
                          "what": " ".join(str(a["what"]).split())[:240],
                          "severity": a.get("severity") if a.get("severity") in
                          ("high", "medium", "low") else "medium",
                          "content": False, "design": db, "built": bb})
    for i, d in enumerate(diffs, 1):
        d["n"] = i
    drift = [d for d in diffs if not d["content"]]
    if not summary:
        summary = (f"{len(drift)} difference{'s' if len(drift) != 1 else ''} from the design."
                   if drift else "The built screen follows the design.")
    # Pictures for the results view.
    out = {**base, "state": "drift" if drift else "match", "summary": summary,
           "differences": diffs, "builtHeight": b_img.height}
    try:
        for name, img in (("design", d_img), ("built", b_img)):
            buf = io.BytesIO()
            img.save(buf, "WEBP", quality=84, method=4)
            p = workdir / f"{name}-{seq}.webp"
            p.write_bytes(buf.getvalue())
            out[f"{name}Path"] = await upload(str(p), f"designs/{name}-{seq}.webp", "image/webp")
    except Exception as err:
        log.warning("design pictures not uploaded: %s", err)
    return out


async def check_designs(browser, designs: list[dict], pages: dict[str, str], *, workdir: Path,
                        upload, usage: dict, steps=None, fallback_url: str | None = None,
                        page_texts: dict[str, str] | None = None, deadline=None) -> list[dict]:
    """Each design on the page it belongs to. `pages`: screen path -> an address the run reached.
    A frame linked to a screen is checked when the run reached that screen; a frame the work item
    links to is checked on the reached page whose words match it best."""
    import time
    out = []
    for seq, d in enumerate(designs[:6]):
        if deadline and time.monotonic() > deadline:
            break
        url = None
        if d.get("path"):
            url = pages.get(d["path"])
            if not url:
                continue                   # this run did not reach that screen
        else:
            url = best_page(d, page_texts or {}, pages) or fallback_url
        if not url:
            out.append({**{k: d.get(k) for k in ("fileKey", "nodeId", "url", "name", "source")},
                        "state": "no_page", "note": "No page this run reached matches the design."})
            continue
        try:
            out.append(await check_design(browser, d, url, workdir=workdir, upload=upload,
                                          usage=usage, seq=seq, steps=steps))
        except Exception as err:  # one design must not cost the others
            log.warning("design %s failed: %s", d.get("name"), err)
            out.append({**{k: d.get(k) for k in ("fileKey", "nodeId", "url", "name", "path",
                                                  "source")},
                        "pageUrl": url, "state": "failed",
                        "note": "TestNinja could not compare this design."})
    return out


def best_page(design: dict, page_texts: dict[str, str], pages: dict[str, str]) -> str | None:
    """The reached page whose words overlap the design's texts most (a work item's frame names
    no screen)."""
    words = {w for t in design.get("texts") or [] for w in re.findall(r"[a-z]{3,}", norm(t["text"]))}
    if not words:
        return None
    best, score = None, 0.0
    for path, text in page_texts.items():
        have = set(re.findall(r"[a-z]{3,}", (text or "").casefold()))
        if not have:
            continue
        s = len(words & have) / len(words)
        if s > score:
            best, score = path, s
    return pages.get(best) if best and score >= 0.25 else None

