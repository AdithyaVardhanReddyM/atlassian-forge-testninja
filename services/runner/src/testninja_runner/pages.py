"""Visual changes and accessibility, checked on every page the tester visited.

After the criteria are tested in Chrome, each page the tester reached is opened again, fresh, on
the preview and on the address it is compared with (the pull request's target branch, or the
team's staging address), at the same screen size. For each page:

- a full-page screenshot of both, and the regions that differ between them (compare_images). Rows
  are matched first, so content that only moved down the page does not count as changed;
- an axe-core audit (agent-browser `a11y`) of both against the team's WCAG level, so issues the
  change brings in can be told apart from issues already on the target branch (audit, mark_new);
- one look by the model at the two screenshots: what each changed region is, and whether the work
  item explains it (triage).

Both sides need the same signed-in state to be comparable: the browser's cookies and web storage
are copied from the preview to the other address, and when that address still asks to sign in,
the tester signs in there with the run's test account.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import re
import time
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

log = logging.getLogger("testninja.pages")

MAX_PAGES = 6            # per screen
MAX_HEIGHT = 4000        # px of a full-page screenshot that is compared and kept
CELL = 8                 # px; changed pixels are grouped on a grid of this size
TOLERANCE = 10           # colour distance (0-255, largest channel) that counts as a change;
                         # both screenshots come from the same browser build, so even a pale
                         # tint that changed is a real change
MAX_REGIONS = 24
SEP = "@@TNPAGE@@"
# Animations, transitions and the blinking caret make two loads of the same page differ.
FREEZE = ("(()=>{const s=document.createElement('style');s.textContent='*,*::before,*::after"
          "{animation:none!important;transition:none!important;caret-color:transparent!important;"
          "scroll-behavior:auto!important}';document.head.appendChild(s);"
          "document.activeElement&&document.activeElement.blur&&document.activeElement.blur();"
          "window.scrollTo(0,0);return true})()")
STORAGE_READ = "JSON.stringify({l:Object.entries(localStorage),s:Object.entries(sessionStorage)})"
SIGN_IN_ASKED = "document.querySelectorAll('input[type=password]').length"


# ---------------------------------------------------------------- addresses

def page_key(url: str) -> str:
    """A page's identity across the two addresses: its path and query, and a hash route
    (#/settings), without the host."""
    parts = urlsplit(url)
    path = parts.path.rstrip("/") or "/"
    route = parts.fragment if parts.fragment.startswith("/") else ""
    return path + (f"?{parts.query}" if parts.query else "") + (f"#{route}" if route else "")


def on_address(url: str, base: str) -> str:
    """The same page on another address."""
    p, b = urlsplit(url), urlsplit(base)
    return urlunsplit((b.scheme, b.netloc, p.path or "/", p.query,
                       p.fragment if p.fragment.startswith("/") else ""))


def origin(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}".lower()


def visited_pages(urls: list[str], preview: str) -> list[str]:
    """The distinct pages of the app the tester was on, in the order it first reached them.
    Pages on other sites (a payment provider, a sign-in service) are left out."""
    seen, out = set(), []
    home = origin(preview)
    for url in [preview, *urls]:
        if not url or not url.startswith(("http://", "https://")) or origin(url) != home:
            continue
        key = page_key(url)
        if key not in seen:
            seen.add(key)
            out.append(url)
    return out[:MAX_PAGES]


# ---------------------------------------------------------------- screenshots

def _ink(rows, page_bg):
    """Pixels in rows that were added or removed: everything that is not background. A row
    whose edge is not the page's background (a coloured banner) counts whole."""
    import numpy as np
    edge = rows[:, :1, :].astype(np.int16)
    right = rows[:, -1:, :].astype(np.int16)
    px = rows.astype(np.int16)
    off_left = np.abs(px - edge).max(axis=2) > TOLERANCE
    off_right = np.abs(px - right).max(axis=2) > TOLERANCE
    out = off_left & off_right
    banner = np.abs(edge[:, 0, :] - np.asarray(page_bg, dtype=np.int16)).max(axis=1) > TOLERANCE
    out[banner] = True
    return out


def _boxes(mask, gap_x: int = 3, gap_y: int = 1) -> list[dict]:
    """Group changed pixels into boxes: a grid of CELL px cells, joined across small gaps (so a
    changed sentence is one box, not one per letter)."""
    import numpy as np
    h, w = mask.shape
    if not mask.any():
        return []
    gh, gw = -(-h // CELL), -(-w // CELL)
    pad = np.zeros((gh * CELL, gw * CELL), dtype=bool)
    pad[:h, :w] = mask
    counts = pad.reshape(gh, CELL, gw, CELL).sum(axis=(1, 3))
    on = counts > 0
    grown = on.copy()
    for dy in range(-gap_y, gap_y + 1):
        for dx in range(-gap_x, gap_x + 1):
            src = on[max(0, -dy):gh - max(0, dy), max(0, -dx):gw - max(0, dx)]
            grown[max(0, dy):max(0, dy) + src.shape[0], max(0, dx):max(0, dx) + src.shape[1]] |= src
    seen = np.zeros_like(grown)
    out = []
    ys, xs = np.nonzero(on)
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if seen[y0, x0]:
            continue
        stack, cells = [(y0, x0)], []
        seen[y0, x0] = True
        while stack:
            y, x = stack.pop()
            cells.append((y, x))
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < gh and 0 <= nx < gw and grown[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        real = [(y, x) for y, x in cells if on[y, x]]
        if not real:
            continue
        pixels = int(sum(counts[y, x] for y, x in real))
        if pixels < 12:          # a stray anti-aliased pixel or two
            continue
        ry = [y for y, _ in real]
        rx = [x for _, x in real]
        top, left = min(ry) * CELL, min(rx) * CELL
        out.append({"x": left, "y": top, "w": min(w, (max(rx) + 1) * CELL) - left,
                    "h": min(h, (max(ry) + 1) * CELL) - top, "pixels": pixels})
    out.sort(key=lambda b: -b["pixels"])
    return out[:MAX_REGIONS]


def compare_images(baseline: str | Path, captured: str | Path) -> dict:
    """How the captured page differs from the baseline: the share of the page that changed and
    the changed regions, as boxes on the captured image (side "captured") and, for content that
    is gone, on the baseline image (side "baseline"). Both screenshots are cut to MAX_HEIGHT."""
    import numpy as np
    from PIL import Image
    a_img = Image.open(baseline).convert("RGB")
    b_img = Image.open(captured).convert("RGB")
    if a_img.width != b_img.width:
        a_img = a_img.resize((b_img.width, max(1, round(a_img.height * b_img.width / a_img.width))))
    a = np.asarray(a_img)[:MAX_HEIGHT]
    b = np.asarray(b_img)[:MAX_HEIGHT]
    width = b.shape[1]
    colours, freq = np.unique(b[:, 0, :].reshape(-1, 3), axis=0, return_counts=True)
    page_bg = colours[int(freq.argmax())].tolist()
    # Match rows first: a banner added at the top moves everything below it without changing it.
    ha = [hash(r.tobytes()) for r in a]
    hb = [hash(r.tobytes()) for r in b]
    changed_b = np.zeros(b.shape[:2], dtype=bool)
    removed_a = np.zeros(a.shape[:2], dtype=bool)
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, ha, hb).get_opcodes():
        if tag == "equal":
            continue
        n = min(i2 - i1, j2 - j1) if tag == "replace" else 0
        if n:
            d = np.abs(a[i1:i1 + n].astype(np.int16) - b[j1:j1 + n].astype(np.int16)).max(axis=2)
            changed_b[j1:j1 + n] |= d > TOLERANCE
        if j2 - j1 > n:
            changed_b[j1 + n:j2] |= _ink(b[j1 + n:j2], page_bg)
        if i2 - i1 > n:
            removed_a[i1 + n:i2] |= _ink(a[i1 + n:i2], page_bg)
    total = changed_b.size or 1
    percent = 100.0 * (int(changed_b.sum()) + int(removed_a.sum())) / total
    regions = [{**box, "side": "captured"} for box in _boxes(changed_b)]
    regions += [{**box, "side": "baseline"} for box in _boxes(removed_a)][:6]
    regions.sort(key=lambda r: (r["y"], r["x"]))
    for i, r in enumerate(regions, 1):
        r["n"] = i
    return {"percent": round(percent, 3), "regions": regions, "width": width,
            "height": int(b.shape[0]), "compareHeight": int(a.shape[0])}


def to_webp(png: str | Path, out: str | Path) -> tuple[int, int]:
    """The screenshot as WebP for the results view, cut to MAX_HEIGHT. Returns its size."""
    from PIL import Image
    img = Image.open(png).convert("RGB")
    if img.height > MAX_HEIGHT:
        img = img.crop((0, 0, img.width, MAX_HEIGHT))
    img.save(out, "WEBP", quality=82, method=4)
    return img.width, img.height


def marked_jpeg(png: str | Path, regions: list[dict], side: str, width: int = 900) -> str:
    """A small JPEG of a screenshot with the changed regions boxed and numbered, as a data URL
    for the model."""
    from PIL import Image, ImageDraw
    img = Image.open(png).convert("RGB")
    if img.height > MAX_HEIGHT:
        img = img.crop((0, 0, img.width, MAX_HEIGHT))
    draw = ImageDraw.Draw(img)
    for r in regions:
        if r["side"] != side:
            continue
        box = (r["x"] - 2, r["y"] - 2, r["x"] + r["w"] + 2, r["y"] + r["h"] + 2)
        draw.rectangle(box, outline=(220, 30, 60), width=3)
        label = str(r["n"])
        draw.rectangle((box[0], max(0, box[1] - 18), box[0] + 10 + 8 * len(label), box[1]),
                       fill=(220, 30, 60))
        draw.text((box[0] + 4, max(0, box[1] - 17)), label, fill=(255, 255, 255))
    scale = min(1.0, width / img.width)
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)))
    # Very long pages: the model reads the top part, where nearly every change is noticed.
    if img.height > 2400:
        img = img.crop((0, 0, img.width, 2400))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=78)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def closeups(baseline_png: str | Path, captured_png: str | Path, regions: list[dict],
             limit: int = 8) -> str | None:
    """Each numbered region up close, the baseline on the left and the new version on the
    right, cut at the same place: small changes (a digit, an icon) are unreadable on a whole
    page shrunk for the model. A JPEG data URL, or None without regions."""
    from PIL import Image, ImageDraw
    if not regions:
        return None
    base = Image.open(baseline_png).convert("RGB")
    cap = Image.open(captured_png).convert("RGB")
    pad, gap, label_w, row_w = 48, 12, 28, 1000
    rows = []
    for r in regions[:limit]:
        x0, y0 = max(0, r["x"] - pad), max(0, r["y"] - pad)
        x1, y1 = r["x"] + r["w"] + pad, r["y"] + r["h"] + pad
        cut = [img.crop((x0, y0, min(img.width, x1), min(img.height, y1))) for img in (base, cap)]
        each_w = (row_w - label_w - gap) // 2
        scale = min(4.0, each_w / max(c.width for c in cut))
        cut = [c.resize((max(1, round(c.width * scale)), max(1, round(c.height * scale))))
               for c in cut]
        h = max(c.height for c in cut)
        row = Image.new("RGB", (row_w, h), (255, 255, 255))
        draw = ImageDraw.Draw(row)
        draw.rectangle((0, 0, label_w - 6, 20), fill=(220, 30, 60))
        draw.text((6, 4), str(r["n"]), fill=(255, 255, 255))
        row.paste(cut[0], (label_w, 0))
        row.paste(cut[1], (label_w + each_w + gap, 0))
        draw.line((label_w + each_w + gap // 2, 0, label_w + each_w + gap // 2, h),
                  fill=(200, 200, 200), width=2)
        rows.append(row)
    sheet = Image.new("RGB", (row_w, sum(r.height for r in rows) + 16 * (len(rows) - 1)),
                      (235, 235, 235))
    y = 0
    for row in rows:
        sheet.paste(row, (0, y))
        y += row.height + 16
    if sheet.height > 2400:
        sheet = sheet.crop((0, 0, sheet.width, 2400))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


# ---------------------------------------------------------------- accessibility

LEVELS = {"wcag2a": "A", "wcag2aa": "AA", "wcag2aaa": "AAA", "wcag21a": "A", "wcag21aa": "AA",
          "wcag22a": "A", "wcag22aa": "AA"}
IMPACT_ORDER = {"critical": 0, "serious": 1, "moderate": 2, "minor": 3}


def wcag_refs(tags: list[str] | None) -> list[str]:
    """axe's tags as WCAG success criteria: wcag143 -> 1.4.3, wcag1410 -> 1.4.10."""
    out = []
    for t in tags or []:
        m = re.fullmatch(r"wcag(\d)(\d)(\d{1,2})", t)
        if m:
            out.append(".".join(m.groups()))
    return out


def target_text(target) -> str:
    """axe's node target (a selector, or nested lists through frames and shadow roots)."""
    if isinstance(target, list):
        return " >>> ".join(target_text(t) for t in target)
    return str(target or "")


def audit(raw: str, mask=lambda s: s) -> dict | None:
    """agent-browser's a11y --json output as TestNinja keeps it: each rule broken, with up to
    15 elements, what to fix, and the WCAG criteria it maps to; and how many rules passed."""
    try:
        data = json.loads(raw[raw.find("{"):])["data"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(data, dict) or "violations" not in data:
        return None
    rules = []
    for v in data.get("violations") or []:
        nodes = [{"target": mask(target_text(n.get("target")))[:300],
                  "html": mask(n.get("html") or "")[:300],
                  "summary": mask(n.get("failureSummary") or "")[:500]}
                 for n in (v.get("nodes") or [])[:15]]
        rules.append({
            "id": v.get("id"), "impact": v.get("impact") or "minor", "help": v.get("help"),
            "description": (v.get("description") or "")[:300], "helpUrl": v.get("helpUrl"),
            "wcag": wcag_refs(v.get("tags")),
            "level": next((LEVELS[t] for t in v.get("tags") or [] if t in LEVELS), None),
            "elements": v.get("nodeCount") or len(v.get("nodes") or []), "nodes": nodes})
    rules.sort(key=lambda r: (IMPACT_ORDER.get(r["impact"], 4), -r["elements"]))
    counts = data.get("counts") or {}
    passes = int(counts.get("passes") or 0)
    failed = len(rules)
    return {"rules": rules, "passes": passes, "incomplete": int(counts.get("incomplete") or 0),
            "score": round(100 * passes / (passes + failed)) if passes + failed else None,
            "axe": data.get("axeVersion")}


def mark_new(current: dict | None, before: dict | None) -> None:
    """Mark each broken element that the compared page does not have as new (a change this pull
    request brings in). Without a compared page nothing can be called new."""
    if not current:
        return
    if before is None:
        for r in current["rules"]:
            r["newElements"] = None
        current["newElements"] = None
        return
    old = {(r["id"], n["target"]) for r in before["rules"] for n in r["nodes"]}
    old_rules = {r["id"]: r["elements"] for r in before["rules"]}
    total = 0
    for r in current["rules"]:
        fresh = 0
        for n in r["nodes"]:
            n["new"] = (r["id"], n["target"]) not in old
            fresh += n["new"]
        # Elements past the 15 kept: new only when the rule has more of them than before.
        if r["elements"] > len(r["nodes"]):
            fresh += max(0, r["elements"] - max(len(r["nodes"]), old_rules.get(r["id"], 0)))
        r["newElements"] = fresh
        total += fresh
    current["newElements"] = total
    current["before"] = {"rules": len(before["rules"]),
                         "elements": sum(r["elements"] for r in before["rules"]),
                         "score": before.get("score")}


# ---------------------------------------------------------------- the model's look

TRIAGE_PROMPT = """\
You compare two screenshots of the same page of a web app, at the same screen size.
Image 1 is the {baseline_name}. Image 2 is {captured_name}. Changed regions are boxed in red and
numbered: on image 2 for what changed or was added, on image 1 for what is gone. Image 3 shows
each numbered region up close, cut at the same place: the {baseline_name} on the left, this pull
request's version on the right. Read the text in the close-ups exactly; a word or number that
changed is a text or content change, not a style change.

The work item being tested:
{ticket}

For each numbered region say what changed, in plain words a designer or product manager uses
("The Archive button moved into the More menu", "The heading is now bold and larger"), what kind
of change it is, and whether the work item explains it. Changes in the data shown (other tasks,
another date, a different count) are "content". When both versions list the same items but a
figure worked out from them differs (a count, a total), the app now behaves differently: say
which figure is right for the items shown, and mark it expected only if the work item asks for
that figure to change this way. A change the work item does not ask for and that looks like a
styling or layout slip is not expected.

Answer JSON only:
{{"summary": "one sentence on how the page changed",
 "changes": [{{"n": 1, "what": "...", "kind": "layout|style|text|content|added|removed|image",
              "expected": true|false, "why": "under 15 words: what in the work item explains it,
              or why it looks unintended"}}]}}
"""


async def triage(page: dict, baseline_png: str, captured_png: str, ticket: str,
                 baseline_name: str, usage: dict) -> dict | None:
    """The model's reading of a changed page. None when it could not answer."""
    import litellm

    from .agent import litellm_model, model_prices
    from .fallback import acompletion
    regions = page["visual"]["regions"]
    if not regions:
        return None
    model, extra = litellm_model()
    images = [marked_jpeg(baseline_png, regions, "baseline"),
              marked_jpeg(captured_png, regions, "captured")]
    close = closeups(baseline_png, captured_png, regions)
    if close:
        images.append(close)
    prompt = TRIAGE_PROMPT.format(baseline_name=baseline_name,
                                  captured_name="this pull request's version",
                                  ticket=ticket[:2500] or "(no description)")
    try:
        res = await asyncio.wait_for(acompletion(
            litellm, model, extra, max_tokens=4000, temperature=0.1,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": [
                {"type": "text", "text": prompt},
                *({"type": "image_url", "image_url": {"url": u}} for u in images)]}]),
            timeout=90)
    except Exception as err:  # the comparison stands without the model's words
        log.warning("visual triage failed: %s", err)
        return None
    u = getattr(res, "usage", None)
    if u:
        price_in, price_out = model_prices()
        usage["tokensIn"] = usage.get("tokensIn", 0) + (u.prompt_tokens or 0)
        usage["tokensOut"] = usage.get("tokensOut", 0) + (u.completion_tokens or 0)
        usage["costUsd"] = round(usage.get("costUsd", 0) + (u.prompt_tokens or 0) / 1e6 * price_in
                                 + (u.completion_tokens or 0) / 1e6 * price_out, 4)
        usage["modelCalls"] = usage.get("modelCalls", 0) + 1
    text = (res.choices[0].message.content or "").strip()
    try:
        answer = json.loads(text[text.find("{"):text.rfind("}") + 1])
    except ValueError:
        log.warning("visual triage gave no JSON (finish %s): %.300s",
                    res.choices[0].finish_reason, text)
        return None
    known = {r["n"] for r in regions}
    changes = []
    for c in answer.get("changes") or []:
        try:
            n = int(c.get("n"))
        except (TypeError, ValueError):
            continue
        if n in known:
            changes.append({"n": n, "what": str(c.get("what") or "")[:200],
                            "kind": str(c.get("kind") or "")[:20],
                            "expected": bool(c.get("expected")),
                            "why": str(c.get("why") or "")[:160]})
    return {"summary": str(answer.get("summary") or "")[:300], "changes": changes}


# ---------------------------------------------------------------- one page, both addresses

async def shoot(browser, url: str, png: str, tags: str | None) -> dict:
    """Open a page fresh, let it settle, freeze motion, and take a full-page screenshot and
    (with tags) an accessibility audit, in one round trip to the sandbox."""
    cmds = [["open", url], ["wait", "--load", "networkidle"], ["wait", "600"],
            ["eval", FREEZE], ["wait", "250"], ["screenshot", png, "--full"],
            ["get", "title", "--json"], ["eval", "--json", SIGN_IN_ASKED],
            ["get", "url"]]
    if tags:
        cmds.append(["a11y", "--json", "--tags", tags])
    outs = await browser.browser_many(cmds, separator=SEP, timeout=180)
    title = ""
    try:
        title = json.loads(outs[6][outs[6].find("{"):])["data"]["title"] or ""
    except (ValueError, KeyError, TypeError):
        pass
    asks = 0
    try:
        asks = int(json.loads(outs[7][outs[7].find("{"):])["data"]["result"] or 0)
    except (ValueError, KeyError, TypeError):
        pass
    landed = (outs[8].strip().splitlines() or [""])[-1].strip()
    return {"title": title[:200], "signIn": asks > 0, "url": landed or url,
            "a11y": outs[9] if tags else None,
            "ok": "✗" not in outs[5] and "rror" not in outs[5][:200]}


async def copy_session(browser, preview_url: str, compare_url: str) -> None:
    """Give the compared address the preview's signed-in state: web storage (where many apps
    keep their session and, like the sample app, their data) and cookies."""
    outs = await browser.browser_many(
        [["open", preview_url], ["eval", "--json", STORAGE_READ], ["cookies", "get", "--json"]],
        separator=SEP, timeout=120)
    try:
        storage = json.loads(json.loads(outs[1][outs[1].find("{"):])["data"]["result"])
    except (ValueError, KeyError, TypeError):
        storage = {"l": [], "s": []}
    try:
        cookies = json.loads(outs[2][outs[2].find("{"):])["data"]["cookies"]
    except (ValueError, KeyError, TypeError):
        cookies = []
    host = urlsplit(preview_url).hostname or ""
    cmds = [["open", compare_url]]
    for c in cookies or []:
        domain = (c.get("domain") or "").lstrip(".")
        if domain and domain != host and not host.endswith("." + domain):
            continue
        cmd = ["cookies", "set", str(c.get("name")), str(c.get("value")), "--url", compare_url]
        if c.get("httpOnly"):
            cmd.append("--http-only")
        if c.get("secure"):
            cmd.append("--secure")
        cmds.append(cmd)
    if storage.get("l") or storage.get("s"):
        js = ("(()=>{const d=" + json.dumps(storage) + ";for(const [k,v] of d.l)"
              "localStorage.setItem(k,v);for(const [k,v] of d.s)sessionStorage.setItem(k,v);"
              "return true})()")
        cmds.append(["eval", js])
    if len(cmds) > 1:
        await browser.browser_many(cmds, separator=SEP, timeout=120)


async def sign_in_there(state_factory, compare_base: str, account: dict, usage: dict) -> bool:
    """A short pass of the tester that only signs in on the compared address."""
    from .agent import task_message
    from .main import run_agent_pass
    goal = (f"Sign in on {compare_base} with the test account, then stop on the first page you "
            "land on. Record passed once you are signed in, could_not_verify if you cannot.")
    state = state_factory(compare_base, goal)
    try:
        await asyncio.wait_for(run_agent_pass(state, task_message(
            compare_base, [goal], account=account), 14, usage), timeout=150)
    except Exception as err:
        log.info("sign-in on %s stopped: %s", compare_base, err)
    return any(r.status == "passed" for r in state.results)


async def check_pages(browser, *, screen: str, urls: list[str], preview: str,
                      compare: dict | None, tags: str | None, visual: bool, workdir: Path,
                      upload, prefix: str, ticket: str, usage: dict, account: dict | None,
                      state_factory, mask, steps=None, deadline: float | None = None,
                      session: dict | None = None) -> list[dict]:
    """Check each visited page on this screen size: screenshots of both addresses, what changed
    and the accessibility of both. Returns one record per page for the backend."""
    compare_base = (compare or {}).get("url")
    compare_name = (compare or {}).get("label") or "the compared address"
    if compare_base and origin(compare_base) == origin(preview):
        compare_base = None            # the same app: nothing to compare with
    session = session if session is not None else {}
    pages: list[dict] = []
    for i, url in enumerate(urls):
        if deadline and time.monotonic() > deadline:
            break
        key = page_key(url)
        if steps:
            steps.add("page", f"Checking {key} for visual changes and accessibility",
                      screen=screen, url=url)
        cap_png = f"/tmp/page-{screen}-{i}.png"
        try:
            here = await shoot(browser, url, cap_png, tags)
        except Exception as err:
            log.warning("could not open %s: %s", url, err)
            continue
        local_cap = workdir / f"page-{screen}-{i}.png"
        try:
            await browser.download(cap_png, str(local_cap))
        except Exception as err:
            log.warning("page screenshot %s not saved: %s", url, err)
            continue
        page = {"screen": screen, "url": mask(here["url"] or url)[:1000], "path": key[:300],
                "title": here["title"], "seq": i}
        page["a11y"] = audit(here["a11y"], mask) if tags else None
        width, height = await asyncio.to_thread(to_webp, local_cap, workdir / f"cap-{screen}-{i}.webp")
        page["capturePath"] = await upload(str(workdir / f"cap-{screen}-{i}.webp"),
                                           f"pages/{screen}-{i}.webp", "image/webp")
        page["width"], page["height"] = width, height
        before_a11y = None
        if compare_base and (visual or tags):
            there_url = on_address(url, compare_base)
            page["compareUrl"] = mask(there_url)[:1000]
            page["compareLabel"] = compare_name
            base_png = f"/tmp/page-{screen}-{i}-base.png"
            try:
                if not session.get("copied"):
                    await copy_session(browser, url, there_url)
                    session["copied"] = True
                there = await shoot(browser, there_url, base_png, tags)
                if there["signIn"] and not here["signIn"] and account and not session.get("tried"):
                    session["tried"] = True
                    if steps:
                        steps.add("page", f"Signing in on {compare_name} to compare the same pages",
                                  screen=screen, url=compare_base)
                    if await sign_in_there(state_factory, compare_base, account, usage):
                        there = await shoot(browser, there_url, base_png, tags)
                if there["signIn"] and not here["signIn"]:
                    page["visual"] = {"state": "sign_in",
                                      "note": f"{compare_name} asked to sign in, so this page "
                                              "could not be compared."}
                else:
                    local_base = workdir / f"page-{screen}-{i}-base.png"
                    await browser.download(base_png, str(local_base))
                    before_a11y = audit(there["a11y"], mask) if tags else None
                    if visual:
                        diff = await asyncio.to_thread(compare_images, local_base, local_cap)
                        _, base_h = await asyncio.to_thread(
                            to_webp, local_base, workdir / f"base-{screen}-{i}.webp")
                        page["comparePath"] = await upload(
                            str(workdir / f"base-{screen}-{i}.webp"),
                            f"pages/{screen}-{i}-base.webp", "image/webp")
                        page["compareHeight"] = base_h
                        changed = bool(diff["regions"])
                        page["visual"] = {"state": "changed" if changed else "same",
                                          "percent": diff["percent"],
                                          "regions": diff["regions"] if changed else []}
                        if changed:
                            page["triage"] = await triage(page, str(local_base), str(local_cap),
                                                          ticket, compare_name, usage)
            except Exception as err:
                log.warning("comparing %s failed: %s", url, err)
                page["visual"] = {"state": "failed",
                                  "note": f"{compare_name} could not be opened for this page."}
        elif visual:
            page["visual"] = {"state": "no_compare"}
        if tags:
            mark_new(page["a11y"], before_a11y if compare_base else None)
        pages.append(page)
    return pages
