"""UI review and localization of the pages a run visited (runner review.py).

After the criteria, the tester looks over each page it reached like a careful QA person: typos,
placeholder text, text cut off or overlapping, misaligned elements, broken links and images,
sideways scrolling on phones (UI review); and, for a run in another language or from another
country, text left untranslated, mixed languages, prices and formats from another country, and
right-to-left layout (localization).

This module keeps what it found per page (`page_reviews`), puts each finding on the app map as a
problem (so it can be filed as a Jira bug, handed to a coding agent or dismissed, and counted
again when a later run sees it), and shows both to the results view.
"""

from __future__ import annotations

import json
import logging

from . import launcher

log = logging.getLogger("testninja.reviews")

UI_KINDS = {"typo": "Typo", "grammar": "Grammar", "placeholder": "Placeholder text",
            "cut_off": "Text cut off", "overflow": "Sticks out", "overlap": "Overlap",
            "misaligned": "Out of line", "confusing": "Misleading", "broken_image":
            "Broken image", "broken_link": "Broken link", "sideways_scroll": "Scrolls sideways"}
L10N_KINDS = {"untranslated": "Not translated", "mixed_language": "Mixed languages",
              "format": "Wrong format", "currency": "Wrong currency", "truncated":
              "Translation cut off", "direction": "Wrong direction"}
# Which map problem each finding becomes.
PROBLEM_KIND = {"typo": "wording", "grammar": "wording", "placeholder": "content",
                "confusing": "behaviour", "cut_off": "layout", "overflow": "layout",
                "overlap": "layout", "misaligned": "layout", "sideways_scroll": "layout",
                "broken_image": "visual", "broken_link": "broken_link",
                **{k: "translation" for k in L10N_KINDS}}


def _clean(f: dict) -> dict | None:
    kind = f.get("kind")
    if kind not in UI_KINDS and kind not in L10N_KINDS:
        return None
    box = f.get("box")
    if isinstance(box, dict):
        try:
            box = {k: max(0.0, min(1.0, float(box[k]))) for k in ("x", "y", "w", "h")}
        except (KeyError, TypeError, ValueError):
            box = None
    else:
        box = None
    return {"n": int(f.get("n") or 0), "kind": kind,
            "category": "l10n" if kind in L10N_KINDS else "ui",
            "what": str(f.get("what") or "")[:240], "quote": str(f.get("quote") or "")[:200],
            "fix": str(f.get("fix") or "")[:200],
            "severity": f.get("severity") if f.get("severity") in ("high", "medium", "low")
            else "medium", "box": box, "source": f.get("source") if f.get("source") in
            ("code", "model") else "model", "url": str(f.get("url") or "")[:600] or None}


async def save_reviews(conn, run_id: str, items: list[dict]) -> None:
    from .appmap import add_problem
    from .coverage import screen_path
    from .places import BUILTIN
    from .platforms import _app
    inst, app = await _app(conn, run_id)
    await conn.execute("delete from page_reviews where run_id = %s", (run_id,))
    for it in items[:16]:
        if not isinstance(it, dict) or not it.get("url"):
            continue
        findings = [c for c in (_clean(f) for f in (it.get("findings") or [])[:30]) if c]
        path = screen_path(it["url"])
        place = it.get("place")
        where = (BUILTIN.get(place) or {}).get("name") if place else None
        screen = str(it.get("screen") or "desktop")[:60]
        for f in findings:
            if not app or not path:
                continue
            label = (UI_KINDS | L10N_KINDS)[f["kind"]]
            title = f"{label}: {f['quote'] or f['what']}"[:200]
            if f["category"] == "l10n" and where:
                title = f"{label} in {where}: {f['quote'] or f['what']}"[:200]
            try:
                async with conn.transaction():
                    f["problemId"] = await add_problem(
                        conn, inst, app, path,
                        {"problemKind": PROBLEM_KIND[f["kind"]], "severity": f["severity"],
                         "title": title, "detail": " ".join(x for x in (
                             f["what"], f"Fix: {f['fix']}" if f["fix"] else "") if x),
                         "key": f"{f['kind']}:{place or ''}:{(f['quote'] or f['what']).lower()[:120]}",
                         "key_exact": True,
                         "evidence": {"imagePath": it.get("imagePath"), "width": it.get("width"),
                                      "height": it.get("height"), "url": it["url"],
                                      "box": f["box"]}},
                        run_id=run_id, exploration_id=None, platform="web",
                        device=screen.split("@")[0])
            except Exception as err:  # noqa: BLE001 - the review stands without the map
                log.warning("review finding not put on the map: %s", err)
        await conn.execute(
            """insert into page_reviews (run_id, installation_id, app, url, path, screen, place,
                                         locale, image_path, width, height, title, summary, ui,
                                         l10n, findings)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (run_id, inst, app, it["url"][:2000], path, screen, place,
             (str(it.get("locale") or "")[:20] or None), it.get("imagePath"), it.get("width"),
             it.get("height"), str(it.get("title") or "")[:200] or None,
             str(it.get("summary") or "")[:400] or None, bool(it.get("ui")),
             bool(it.get("l10n")), json.dumps(findings)))


async def for_run(conn, run_id: str, with_links: bool = True) -> dict | None:
    cur = await conn.execute(
        """select id, url, path, screen, place, locale, image_path, width, height, title,
                  summary, ui, l10n, findings
           from page_reviews where run_id = %s order by created_at, url""", (run_id,))
    cols = [c.name for c in cur.description]
    rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
    if not rows:
        return None
    ids = [f["problemId"] for r in rows for f in (r["findings"] or []) if f.get("problemId")]
    states = {}
    if ids:
        for pid, state, bug in await (await conn.execute(
                "select id::text, state, bug_key from map_problems where id = any(%s::uuid[])",
                (ids,))).fetchall():
            states[pid] = {"state": state, "bugKey": bug}
    links = await launcher.signed_urls([r["image_path"] for r in rows]) if with_links else {}
    pages, counts = [], {"ui": 0, "l10n": 0, "high": 0}
    kinds: dict[str, int] = {}
    for r in rows:
        findings = []
        for f in r["findings"] or []:
            st = states.get(f.get("problemId") or "", {})
            f = {**f, "label": (UI_KINDS | L10N_KINDS).get(f["kind"], f["kind"]),
                 "state": st.get("state") or "open", "bugKey": st.get("bugKey")}
            findings.append(f)
            if f["state"] != "dismissed":
                counts[f["category"]] += 1
                counts["high"] += f["severity"] == "high"
                kinds[f["kind"]] = kinds.get(f["kind"], 0) + 1
        pages.append({"id": str(r["id"]), "url": r["url"], "path": r["path"],
                      "screen": r["screen"], "place": r["place"], "locale": r["locale"],
                      "imageUrl": links.get(r["image_path"]) if r["image_path"] else None,
                      "width": r["width"], "height": r["height"], "title": r["title"],
                      "summary": r["summary"], "ui": r["ui"], "l10n": r["l10n"],
                      "findings": findings})
    return {"pages": pages, "summary": {**counts, "kinds": kinds,
                                        "uiPages": sum(1 for p in pages if p["ui"]),
                                        "l10nPages": sum(1 for p in pages if p["l10n"])}}


def comment_line(review: dict | None) -> str | None:
    """One line for the pull request comment."""
    if not review:
        return None
    s = review["summary"]
    parts = []
    if s["uiPages"]:
        parts.append(f"UI review: {s['ui']} problem{'s' if s['ui'] != 1 else ''} on "
                     f"{s['uiPages']} page{'s' if s['uiPages'] != 1 else ''}" if s["ui"]
                     else f"UI review: nothing to fix on {s['uiPages']} page"
                     f"{'s' if s['uiPages'] != 1 else ''}")
    if s["l10nPages"]:
        parts.append(f"localization: {s['l10n']} problem{'s' if s['l10n'] != 1 else ''}"
                     if s["l10n"] else "localization: nothing to fix")
    if not parts:
        return None
    top = sorted(s["kinds"].items(), key=lambda kv: -kv[1])[:3]
    detail = ", ".join(f"{n} {(UI_KINDS | L10N_KINDS).get(k, k).lower()}" for k, n in top)
    return "; ".join(parts) + (f" ({detail})" if detail else "")
