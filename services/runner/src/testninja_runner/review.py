"""UI review and localization: a careful look at every page the tester visited.

After the criteria, each page the run reached is opened again in the same browser (same session,
same place, same screen size) and looked over the way a QA person would, beyond what the
criteria ask:

- UI review: typos and grammar, placeholder text (lorem ipsum, "undefined", raw translation
  keys), text cut off or sticking out, elements overlapping or a few pixels out of line, broken
  images and links, a page wider than a phone's screen, labels and controls that mislead.
- Localization, for a run in another language or from another country: text left untranslated,
  mixed languages on one screen, prices, numbers, dates and times in another country's format or
  currency, translations cut off by longer words, right-to-left languages laid out left to right.

The page's code finds what code can find for certain (broken links and images, text clipped by
its box, elements overlapping or off the screen, near-miss alignment, the page's direction).
Then the model looks once at the page with those candidates numbered on it and its visible texts
listed, keeps what a user would notice and adds what only reading can find (a typo, a
half-translated screen, a price in dollars in Germany). Boxes are kept as fractions of the saved
picture.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import shlex
import time
from pathlib import Path
from urllib.parse import urlsplit

from .pages import FREEZE, MAX_HEIGHT, to_webp
from .vision import ask_json, data_url, draw_boxes, fit

log = logging.getLogger("testninja.review")

SEP = "@@TNREVIEW@@"
MAX_PAGES = 6                 # per browser
MAX_LINKS = 60                # per browser
RTL = ("ar", "he", "fa", "ur", "ps", "yi")
UI_KINDS = ("typo", "grammar", "placeholder", "cut_off", "overflow", "overlap", "misaligned",
            "confusing", "broken_image", "broken_link", "sideways_scroll")
L10N_KINDS = ("untranslated", "mixed_language", "format", "currency", "truncated", "direction")
LANG_NAMES = {"de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "pt": "Portuguese",
              "nl": "Dutch", "pl": "Polish", "sv": "Swedish", "fi": "Finnish", "ja": "Japanese",
              "ko": "Korean", "zh": "Chinese", "ar": "Arabic", "he": "Hebrew", "hi": "Hindi",
              "id": "Indonesian", "tr": "Turkish", "en": "English", "ru": "Russian"}

# What the page's code can say for certain, in one call: visible texts with their boxes and
# whether their box cuts them off, links, images, overlapping texts, near-miss alignment, and
# whether the page is wider than the screen.
COLLECT_JS = r"""(() => {
const vw = innerWidth, de = document.documentElement;
const vis = (el) => { const s = getComputedStyle(el); if (s.visibility === 'hidden' || s.display === 'none' || +s.opacity === 0) return false;
  const r = el.getBoundingClientRect(); return r.width > 1 && r.height > 1; };
const box = (r) => ({ x: Math.round(r.left + scrollX), y: Math.round(r.top + scrollY), w: Math.round(r.width), h: Math.round(r.height) });
const els = [], texts = [], seen = new Set();
const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
let n;
while ((n = walker.nextNode()) && texts.length < 300) {
  const raw = (n.nodeValue || '').replace(/\s+/g, ' ').trim();
  const el = n.parentElement;
  if (raw.length < 2 || !el || seen.has(el) || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|SVG)$/i.test(el.tagName) || !vis(el)) continue;
  seen.add(el);
  const r = el.getBoundingClientRect(), s = getComputedStyle(el);
  const clipX = el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 0 && /hidden|clip/.test(s.overflowX);
  const clipY = el.scrollHeight > el.clientHeight + 3 && el.clientHeight > 0 && /hidden|clip/.test(s.overflowY);
  const ellipsis = s.textOverflow === 'ellipsis' && el.scrollWidth > el.clientWidth + 1;
  els.push(el);
  texts.push({ t: (el.innerText || raw).replace(/\s+/g, ' ').trim().slice(0, 160), tag: el.tagName.toLowerCase(), b: box(r),
    clip: clipX || clipY || ellipsis, off: r.right > vw + 2 || r.left < -2, fs: Math.round(parseFloat(s.fontSize)) });
}
const attrs = [...document.querySelectorAll('input[placeholder],textarea[placeholder],img[alt],[aria-label]')].filter(vis).slice(0, 60)
  .map((el) => ({ t: (el.getAttribute('placeholder') || el.getAttribute('aria-label') || el.getAttribute('alt') || '').trim().slice(0, 120),
    tag: el.tagName.toLowerCase(), b: box(el.getBoundingClientRect()) })).filter((a) => a.t.length > 1);
const links = [...document.querySelectorAll('a[href]')].filter(vis).slice(0, 200).map((a) => {
  let missing = false;
  try { const u = new URL(a.href); missing = u.hash.length > 1 && u.pathname === location.pathname && u.host === location.host && !document.getElementById(decodeURIComponent(u.hash.slice(1))) && !document.getElementsByName(decodeURIComponent(u.hash.slice(1))).length; } catch (e) {}
  return { h: a.href, t: (a.innerText || a.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 80), b: box(a.getBoundingClientRect()), missing };
});
const imgs = [...document.images].filter((i) => i.getBoundingClientRect().width > 4 && vis(i)).slice(0, 80)
  .map((i) => ({ s: (i.currentSrc || i.src || '').slice(0, 300), broken: i.complete && i.naturalWidth === 0, a: i.alt || '', b: box(i.getBoundingClientRect()) }));
const overlaps = [];
for (let a = 0; a < texts.length && overlaps.length < 10; a++) for (let b = a + 1; b < texts.length; b++) {
  const A = texts[a].b, B = texts[b].b;
  const ix = Math.min(A.x + A.w, B.x + B.w) - Math.max(A.x, B.x), iy = Math.min(A.y + A.h, B.y + B.h) - Math.max(A.y, B.y);
  if (ix > 4 && iy > 4 && ix * iy > 0.3 * Math.min(A.w * A.h, B.w * B.h) && !els[a].contains(els[b]) && !els[b].contains(els[a])) overlaps.push([a, b]);
}
const aligned = [];
for (const p of document.querySelectorAll('body *')) {
  if (aligned.length >= 8) break;
  const kids = [...p.children].filter((k) => vis(k) && k.tagName === (p.children[0] || {}).tagName);
  if (kids.length < 3) continue;
  const rs = kids.map((k) => k.getBoundingClientRect());
  const column = rs.every((r, i) => !i || r.top >= rs[i - 1].bottom - 2);
  const row = rs.every((r) => Math.abs(r.top - rs[0].top) < 12);
  const edge = column ? rs.map((r) => r.left) : row ? rs.map((r) => r.top) : null;
  if (!edge) continue;
  const med = [...edge].sort((x, y) => x - y)[Math.floor(edge.length / 2)];
  rs.forEach((r, i) => { const d = Math.abs(edge[i] - med); if (d >= 1.5 && d <= 5 && aligned.length < 8) aligned.push({ b: box(r), d: Math.round(d), dir: column ? 'left edge' : 'top edge' }); });
}
const wide = de.scrollWidth > vw + 2 ? [...document.querySelectorAll('body *')].filter((el) => vis(el) && el.getBoundingClientRect().right > vw + 2)
  .slice(-3).map((el) => ({ tag: el.tagName.toLowerCase(), b: box(el.getBoundingClientRect()) })) : [];
return JSON.stringify({ texts, attrs, links, imgs, overlaps, aligned, wide, vw, pageWidth: de.scrollWidth,
  lang: de.lang || '', dir: (de.dir || getComputedStyle(document.body).direction || 'ltr').toLowerCase(), title: document.title.slice(0, 160) });
})()"""

PROMPT = """\
You review one page of a web app the way a careful human tester would, after the main tests are
done. The picture is the whole page, top to bottom.

Page: {url}  (title "{title}")
Screen: {screen}
{place}
Look for:
{what}

Numbered red boxes on the picture mark candidates the page's code found; keep the ones a user
would notice, drop the rest:
{candidates}

Visible texts, numbered T1, T2, …:
{texts}
{facts}
Rules:
- Report only what a user of this page would notice and a team would want fixed. No style
  preferences, no "could be clearer" unless it truly misleads.
- Quote the exact text a finding is about. Brand and product names, code, email addresses, IDs
  and people's names are not typos and stay untranslated.
- {l10n_rule}
- Severity: high when it breaks understanding or trust (a wrong price, a broken key screen,
  text unreadable), medium for clear defects, low for small polish.

Answer JSON only:
{{"summary": "one sentence a tester would write about this page",
  "findings": [{{"kind": "{kinds}",
     "candidates": [box numbers it covers, or empty],
     "texts": ["T numbers it is about"],
     "what": "under 20 words: what is wrong, naming the element",
     "quote": "the exact text concerned, or empty",
     "fix": "under 16 words: what to change it to or how",
     "severity": "high|medium|low",
     "box": [x, y, w, h] as fractions of the picture when no number covers it, else null}}]}}
"""

UI_WHAT = ("- typos and grammar mistakes; placeholder text left in (lorem ipsum, TODO, "
           "\"undefined\", \"NaN\", \"[object Object]\", raw keys such as checkout.title or "
           "{{name}});\n- text cut off or sticking out of its box or the screen; elements "
           "overlapping; elements a few pixels out of line with their neighbours;\n- labels, "
           "buttons or links that mislead about what they do (\"confusing\").")
L10N_WHAT = ("- for a visitor in {country} using {language} ({locale}), time zone {tz}: text left "
             "in another language (\"untranslated\"), several languages on one screen "
             "(\"mixed_language\"), prices in another country's currency (\"currency\"), numbers, "
             "dates, times or addresses in another country's format (\"format\"), translations "
             "cut off by longer words (\"truncated\").")


def _lang(locale: str | None) -> str:
    code = (locale or "en").split("-")[0].lower()
    return LANG_NAMES.get(code, code)


def _frac(b: dict, width: int, height: int) -> dict | None:
    if not b or width <= 0 or height <= 0:
        return None
    x0, y0 = max(0, b["x"]), max(0, b["y"])
    x1, y1 = min(width, b["x"] + b["w"]), min(height, b["y"] + b["h"])
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None
    return {"x": round(x0 / width, 4), "y": round(y0 / height, 4),
            "w": round((x1 - x0) / width, 4), "h": round((y1 - y0) / height, 4)}


async def check_links(browser, links: list[str], preview: str, headers: dict) -> dict[str, int]:
    """Status of each link from the sandbox, through the run's place (0: no answer). Links on
    the preview's own address carry its access headers; others go without."""
    if not links:
        return {}
    home = urlsplit(preview).netloc.lower()
    proxy = getattr(browser, "proxy", None)
    via = ("--socks5-hostname 127.0.0.1:1080" if proxy and proxy.startswith("socks5://127.0.0.1")
           else f"-x {shlex.quote(proxy)}" if proxy else "")
    own = [u for u in links if urlsplit(u).netloc.lower() == home]
    other = [u for u in links if urlsplit(u).netloc.lower() != home]
    hdr = " ".join(f"-H {shlex.quote(f'{k}: {v}')}" for k, v in (headers or {}).items())
    ua = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159 Safari/537.36"

    def batch(urls: list[str], extra: str) -> str:
        listing = base64.b64encode("\n".join(urls).encode()).decode()
        return (f"echo {listing} | base64 -d | xargs -P 8 -I{{}} curl -s -o /dev/null -L "
                f"--max-redirs 5 -m 12 --max-filesize 5000000 -A {shlex.quote(ua)} {via} {extra} "
                "-w '%{http_code} {}\\n' '{}'")
    out = ""
    for urls, extra in ((own, hdr), (other, "")):
        if urls:
            out += await browser.sh(batch(urls, extra), timeout=90, check=False,
                                    log_as=f"check {len(urls)} links") + "\n"
    found = {}
    for line in out.splitlines():
        code, _, url = line.strip().partition(" ")
        if code.isdigit() and url:
            found[url] = int(code)
    return found


def link_problem(code: int | None, own: bool) -> str | None:
    if code is None:
        return None
    if code in (404, 410):
        return f"Leads to a page that does not exist ({code})"
    if code >= 500:
        return f"Leads to a server error ({code})"
    if code == 0:
        return "The address did not answer" if own else None   # other sites often turn bots away
    return None


async def collect(browser, url: str, png: str) -> dict | None:
    outs = await browser.browser_many(
        [["open", url], ["wait", "--load", "networkidle"], ["wait", "500"], ["eval", FREEZE],
         ["wait", "200"], ["screenshot", png, "--full"], ["eval", COLLECT_JS], ["get", "url"]],
        separator=SEP, timeout=150)
    lines = [x for x in outs[6].strip().splitlines() if x.strip().startswith(('"', "{"))]
    raw = lines[-1].strip() if lines else ""
    try:
        value = json.loads(raw)
        data = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        log.info("review of %s: no page data (%s)", url, raw[:200])
        return None
    if not isinstance(data, dict):
        return None
    data["url"] = (outs[7].strip().splitlines() or [url])[-1].strip() or url
    return data


def candidates(data: dict) -> list[dict]:
    """What the page's code found, numbered: each with a box (page pixels) and words."""
    out: list[dict] = []
    texts = data.get("texts") or []
    for t in texts:
        if t.get("clip"):
            out.append({"kind": "cut_off", "b": t["b"], "what": f"\"{t['t'][:60]}\" is cut off by its box"})
        elif t.get("off"):
            out.append({"kind": "overflow", "b": t["b"], "what": f"\"{t['t'][:60]}\" runs past the screen edge"})
    for a, b in data.get("overlaps") or []:
        if a < len(texts) and b < len(texts):
            ta, tb = texts[a], texts[b]
            x0, y0 = min(ta["b"]["x"], tb["b"]["x"]), min(ta["b"]["y"], tb["b"]["y"])
            x1 = max(ta["b"]["x"] + ta["b"]["w"], tb["b"]["x"] + tb["b"]["w"])
            y1 = max(ta["b"]["y"] + ta["b"]["h"], tb["b"]["y"] + tb["b"]["h"])
            out.append({"kind": "overlap", "b": {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0},
                        "what": f"\"{ta['t'][:40]}\" overlaps \"{tb['t'][:40]}\""})
    for m in data.get("aligned") or []:
        out.append({"kind": "misaligned", "b": m["b"],
                    "what": f"{m['d']} px off its neighbours' {m['dir']}"})
    for i, n in enumerate(out, 1):
        n["n"] = i
    return out[:24]


def code_findings(data: dict, statuses: dict[str, int], preview: str, *, ui: bool,
                  l10n: bool, locale: str | None, screen: str) -> list[dict]:
    """Findings the page's code is sure of, without the model."""
    out: list[dict] = []
    home = urlsplit(preview).netloc.lower()
    if ui:
        seen = set()
        for link in data.get("links") or []:
            href = link.get("h") or ""
            if href in seen:
                continue
            seen.add(href)
            if link.get("missing"):
                out.append({"kind": "broken_link", "what": f"Link \"{link.get('t') or href}\" points to a "
                            "part of the page that does not exist", "quote": link.get("t") or "",
                            "fix": "Point it at an existing section or remove it",
                            "severity": "low", "b": link["b"], "url": href})
                continue
            problem = link_problem(statuses.get(href), urlsplit(href).netloc.lower() == home)
            if problem:
                out.append({"kind": "broken_link", "what": f"Link \"{link.get('t') or href}\": {problem.lower()}",
                            "quote": link.get("t") or "", "fix": "Fix the address or remove the link",
                            "severity": "medium" if urlsplit(href).netloc.lower() == home else "low",
                            "b": link["b"], "url": href})
        for img in data.get("imgs") or []:
            if img.get("broken"):
                out.append({"kind": "broken_image", "what": f"Image {img.get('a') or img.get('s', '')[-60:]} does not load",
                            "quote": img.get("a") or "", "fix": "Fix the image address",
                            "severity": "medium", "b": img["b"], "url": img.get("s")})
        if data.get("wide") and screen in ("phone", "tablet"):
            first = data["wide"][0]
            out.append({"kind": "sideways_scroll", "what": f"The page is {data.get('pageWidth')} px wide on a "
                        f"{data.get('vw')} px screen, so it scrolls sideways",
                        "quote": "", "fix": f"Keep the {first['tag']} sticking out within the screen",
                        "severity": "medium", "b": first["b"]})
    if l10n and (locale or "").split("-")[0].lower() in RTL and data.get("dir") != "rtl":
        out.append({"kind": "direction", "what": f"{_lang(locale)} reads right to left, but the page is laid out "
                    "left to right", "quote": "", "fix": "Set dir=\"rtl\" for right-to-left languages",
                    "severity": "medium", "b": None})
    return out


async def judge(page: dict, cands: list[dict], *, ui: bool, l10n: bool, place: dict | None,
                locale: str | None, screen_words: str, usage: dict) -> dict | None:
    from PIL import Image
    img = Image.open(page["png"])
    if img.height > MAX_HEIGHT:
        img = img.crop((0, 0, img.width, MAX_HEIGHT))
    marked = draw_boxes(img, [(c["n"], c["b"]) for c in cands])
    small = fit(marked, width=1000)
    if small.height > 2600:
        small = small.crop((0, 0, small.width, 2600))
    texts = page["data"].get("texts") or []
    listing = "\n".join(f"T{i + 1}. <{t['tag']}> {t['t']}" for i, t in enumerate(texts[:180]))
    attrs = page["data"].get("attrs") or []
    if attrs:
        listing += "\n" + "\n".join(f"A{i + 1}. [{a['tag']} label] {a['t']}" for i, a in enumerate(attrs[:40]))
    what, kinds = [], []
    if ui:
        what.append(UI_WHAT)
        kinds += [k for k in UI_KINDS if k not in ("broken_image", "broken_link", "sideways_scroll")]
    if l10n:
        country = (place or {}).get("name") or "the country of the browser's language"
        what.append(L10N_WHAT.format(country=country, language=_lang(locale), locale=locale or "en-US",
                                     tz=(place or {}).get("timezone") or "unchanged"))
        kinds += [k for k in L10N_KINDS if k != "direction"]
    where = ""
    if place:
        where = (f"The browser is in {place.get('name')} ({place.get('city') or ''}): language "
                 f"{locale or 'unchanged'}, time zone {place.get('timezone') or 'unchanged'}.")
    elif locale:
        where = f"The browser's language is {_lang(locale)} ({locale})."
    facts = (f"The page says its language is \"{page['data'].get('lang') or 'not set'}\" and its "
             f"direction {page['data'].get('dir') or 'ltr'}.\n")
    prompt = PROMPT.format(
        url=page["url"], title=page["data"].get("title") or "", screen=screen_words, place=where,
        what="\n".join(what),
        candidates="\n".join(f"{c['n']}. [{c['kind']}] {c['what']}" for c in cands) or "(none)",
        texts=listing or "(no text)", facts=facts,
        l10n_rule=("Untranslated means the visitor's language was expected and another appears; "
                   "a word that is normal in the visitor's language (OK, Email, a brand) is not."
                   if l10n else "Judge the page's own language; do not ask for translations."),
        kinds="|".join(kinds))
    return await ask_json(prompt, [data_url(small, quality=78)], usage, max_tokens=10000)


async def review_pages(browser, *, pages: list[tuple[str, str]], preview: str, headers: dict,
                       ui: bool, l10n: bool, locale: str | None, place: dict | None,
                       workdir: Path, upload, usage: dict, steps, slot, deadline: float,
                       use_screen, screen_words) -> list[dict]:
    """Review the (screen, url) pages the tester visited. Returns one record per page for the
    backend: the picture, its size and the findings with boxes as fractions."""
    if not pages or not (ui or l10n):
        return []
    tag = re.sub(r"[^a-z0-9]+", "-", slot(pages[0][0]).lower())
    collected = []
    current = None
    for i, (screen, url) in enumerate(pages[:MAX_PAGES]):
        if time.monotonic() > deadline - 75:
            break
        if screen != current:
            await use_screen(browser, screen)
            current = screen
        png = f"/tmp/review-{tag}-{i}.png"
        try:
            data = await collect(browser, url, png)
        except Exception as err:  # noqa: BLE001 - one page must not stop the others
            log.info("review: %s failed: %s", url, err)
            continue
        if not data:
            continue
        local = workdir / f"review-{tag}-{i}.png"
        try:
            await browser.download(png, str(local))
        except Exception as err:  # noqa: BLE001
            log.info("review: picture of %s: %s", url, err)
            continue
        collected.append({"screen": screen, "url": data["url"], "png": str(local), "data": data, "i": i})
    if not collected:
        return []
    if steps:
        what = " and ".join(x for x in ("layout, wording and links" if ui else "",
                                        f"{_lang(locale)} for {place['name']}" if l10n and place
                                        else "translation and formats" if l10n else "") if x)
        steps.add("page", f"Reviewing {len(collected)} page{'s' if len(collected) != 1 else ''} "
                  f"for {what}", screen=slot(collected[0]["screen"]))
    links = []
    if ui:
        for p in collected:
            for link in p["data"].get("links") or []:
                href = link.get("h") or ""
                if href.startswith(("http://", "https://")) and href not in links \
                        and not link.get("missing"):
                    links.append(href.split("#")[0] if urlsplit(href).fragment else href)
        links = list(dict.fromkeys(links))[:MAX_LINKS]
    statuses = await check_links(browser, links, preview, headers) if links else {}
    sem = asyncio.Semaphore(3)

    async def one(p: dict) -> dict | None:
        cands = candidates(p["data"]) if ui else []
        async with sem:
            answer = await judge(p, cands, ui=ui, l10n=l10n, place=place, locale=locale,
                                 screen_words=screen_words(p["screen"]), usage=usage)
        out_img = workdir / f"review-{tag}-{p['i']}.webp"
        width, height = to_webp(p["png"], out_img)
        try:
            path = await upload(str(out_img), f"review-{tag}-{p['i']}.webp", "image/webp")
        except Exception as err:  # noqa: BLE001 - findings stand without the picture
            log.warning("review picture upload failed: %s", err)
            path = None
        texts = p["data"].get("texts") or []
        findings = []
        for f in code_findings(p["data"], statuses, preview, ui=ui, l10n=l10n, locale=locale,
                               screen=p["screen"]):
            f["source"] = "code"
            findings.append(f)
        by_n = {c["n"]: c for c in cands}
        summary = ""
        if answer and isinstance(answer.get("findings"), list):
            summary = " ".join(str(answer.get("summary") or "").split())[:300]
            for f in answer["findings"][:20]:
                if not isinstance(f, dict):
                    continue
                kind = f.get("kind") if f.get("kind") in UI_KINDS + L10N_KINDS else None
                what = " ".join(str(f.get("what") or "").split())
                if not kind or not what:
                    continue
                boxes = [by_n[n]["b"] for n in (f.get("candidates") or []) if isinstance(n, int) and n in by_n]
                for ref in f.get("texts") or []:
                    m = re.match(r"T(\d+)$", str(ref).strip())
                    if m and 0 < int(m.group(1)) <= len(texts):
                        boxes.append(texts[int(m.group(1)) - 1]["b"])
                b = None
                if boxes:
                    x0, y0 = min(x["x"] for x in boxes), min(x["y"] for x in boxes)
                    x1 = max(x["x"] + x["w"] for x in boxes)
                    y1 = max(x["y"] + x["h"] for x in boxes)
                    b = {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}
                elif f.get("box"):
                    try:
                        fx, fy, fw, fh = (float(v) for v in f["box"][:4])
                        if max(fx, fy, fw, fh) <= 1.5:
                            b = {"x": fx * width, "y": fy * height, "w": fw * width, "h": fh * height}
                    except (TypeError, ValueError):
                        b = None
                findings.append({"kind": kind, "what": what[:240],
                                 "quote": " ".join(str(f.get("quote") or "").split())[:200],
                                 "fix": " ".join(str(f.get("fix") or "").split())[:200],
                                 "severity": f.get("severity") if f.get("severity") in
                                 ("high", "medium", "low") else "medium",
                                 "b": b, "source": "model"})
        # Same kind on the same text once.
        seen, kept = set(), []
        for f in findings:
            key = (f["kind"], (f.get("quote") or f["what"]).lower()[:80])
            if key in seen:
                continue
            seen.add(key)
            f["box"] = _frac(f.pop("b"), width, height) if f.get("b") else None
            f.pop("b", None)
            f["category"] = "l10n" if f["kind"] in L10N_KINDS else "ui"
            kept.append(f)
        kept.sort(key=lambda f: ({"high": 0, "medium": 1, "low": 2}[f["severity"]],
                                 (f.get("box") or {}).get("y", 1)))
        for n, f in enumerate(kept, 1):
            f["n"] = n
        return {"url": p["url"], "screen": slot(p["screen"]), "imagePath": path,
                "width": width, "height": height, "title": p["data"].get("title") or "",
                "lang": p["data"].get("lang") or "", "locale": locale,
                "place": (place or {}).get("id"), "ui": ui, "l10n": l10n,
                "summary": summary, "findings": kept}

    results = await asyncio.gather(*(one(p) for p in collected), return_exceptions=True)
    out = []
    for r in results:
        if isinstance(r, BaseException):
            log.warning("review of a page failed: %r", r)
        elif r:
            out.append(r)
    if steps:
        n = sum(len(r["findings"]) for r in out)
        steps.add("check", f"Page review found {n} problem{'s' if n != 1 else ''}" if n
                  else "Page review found nothing to fix", ok=not n,
                  screen=slot(collected[0]["screen"]))
    return out

