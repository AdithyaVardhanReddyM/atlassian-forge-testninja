"""Blast radius: what a pull request's changes reach, and which tests TestNinja picks for it.

Before a pull request run starts, TestNinja reads the files the pull request changes (GitHub or
Bitbucket), the work item, and the team's test suites with the pages their exploring found, and
asks the model one question: which areas of the app do these files touch, and which suite tests
check those areas? The picked suite tests join the run after the acceptance criteria, so a change
to checkout also re-checks the checkout flows the team keeps, and nothing else.

The answer is kept per pull request and commit as a graph (the pull request, changed files,
areas, tests; picked ones highlighted), drawn in the Jira panel, on the TestNinja page, and as a
picture in the pull request comment.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import json
import logging
import math
import os
import random
import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from . import db

log = logging.getLogger("testninja.impact")
router = APIRouter()

MAX_PICKED = 8          # suite tests added to one pull request run
PROMPT = """\
You map a pull request's changes to the parts of a web app they can affect, to decide which
existing tests to run. Answer with JSON only.

Pull request: {title}
Work item: {ticket}

Changed files (path, lines added/removed, start of the patch when known):
{files}

Acceptance criteria of the work item (always tested):
{criteria}

Screens of the app (path, and title when known) that TestNinja's runs and suites found:
{pages}

Tests in the team's suites (pick from these):
{tests}

Return:
{{"areas": [{{"name": "a user-facing area or flow, 1-3 words, e.g. Checkout",
             "files": ["changed file paths in this area"],
             "pages": ["screen paths this area shows on, from the list above, or routes the
                        file paths name (app/settings/billing/page.tsx is /settings/billing)"],
             "why": "under 12 words"}}],
 "criteria": [{{"n": 1, "areas": ["area names this criterion checks"]}}],
 "tests": [{{"ref": "T3", "areas": ["area names"], "why": "under 12 words"}}],
 "risk": "low|medium|high",
 "summary": "one plain sentence: what the change reaches"}}

Rules:
- 1 to 6 areas, named as a user would name them, not as code folders. Give each area the
  screens a person would open to see the change (at most 4); none when you cannot tell. Shared code (styles,
  utilities, API clients, auth) reaches every area that uses it.
- Pick a test only when a changed area is what it checks, or the change could plausibly break
  it. Pick at most {max_picked}. Picking none is fine when nothing in the suites is reached.
- Files that cannot change behaviour (docs, tests, lockfile-only, CI config) reach no area.
"""


def _key() -> bytes:
    from .media import _key as media_key
    return media_key()


def sign(impact_id: str) -> str:
    mac = hmac.new(_key(), f"impact/{impact_id}".encode(), hashlib.sha256).hexdigest()
    return mac[:32]


def image_url(impact_id: str) -> str:
    from .previews import public_url
    return f"{public_url()}/impact/{impact_id}.svg?k={sign(str(impact_id))}"


async def load_litellm():
    """litellm, imported off the event loop: its first import takes seconds of CPU (many more
    on a fresh Cloud Run instance), and every request waits while the loop is busy."""
    import importlib
    return await asyncio.to_thread(importlib.import_module, "litellm")


async def json_completion(prompt: str, max_tokens: int = 4000, *,
                          site: str | None = None) -> dict:
    """One model call that must answer JSON; {} when it does not. With `site`, the site's own
    model when it set one (own_model.py)."""
    litellm = await load_litellm()
    from .fallback import acompletion
    from .own_model import site_model
    own = await site_model(site)
    name = (os.environ.get("TESTNINJA_CHAT_MODEL") or os.environ.get("TESTNINJA_MODEL")
            or "deepseek/deepseek-v4.1-flash-1214").strip()
    name = name if "/" in name else f"google/{name}"
    if os.environ.get("TESTNINJA_MODEL_PROVIDER", "openrouter") == "vertex":
        model, extra = f"vertex_ai/{name.removeprefix('google/')}", {}
    else:
        model, extra = f"openrouter/{name}", {"extra_body": {"provider": {"data_collection":
                                                                          "deny"}}}
    if own:
        model, extra = own["model"], {k: v for k, v in own.items() if k != "model"}
    # The model thinks before it answers, and the thinking counts against max_tokens: when it
    # runs out before the answer, ask once more with room to spare.
    for attempt in (1, 2):
        res = await acompletion(litellm, model, extra, max_tokens=max_tokens, temperature=0.1,
                                response_format={"type": "json_object"},
                                messages=[{"role": "user", "content": prompt}])
        text = (res.choices[0].message.content or "").strip()
        text = re.sub(r"^```(?:json)?|```$", "", text).strip()
        try:
            return json.loads(text[text.find("{"):text.rfind("}") + 1])
        except (json.JSONDecodeError, ValueError):
            log.warning("model answer was not JSON (attempt %d, finish %s): %s", attempt,
                        res.choices[0].finish_reason, text[:200])
            max_tokens = min(12000, max_tokens * 2)
    return {}


async def candidate_suites(conn, installation_id: str, issue_key: str,
                           ticket: dict) -> list[dict]:
    """Suites that may run on this work item's pull requests: of its project (or of no
    project), not switched off for pull requests, with kept tests."""
    from .suites import _rows
    project = (issue_key or "").split("-")[0].upper()
    return await _rows(conn, """select * from test_suites where installation_id = %s
                                and on_pull_requests <> 'never'
                                and (project_key is null or project_key = %s)
                                and exists (select 1 from suite_tests t where t.suite_id = test_suites.id
                                            and t.status = 'active')
                                order by updated_at desc limit 6""", (installation_id, project))


async def analyze(conn, pr: dict, ticket: dict) -> dict | None:
    """The blast radius of the pull request's head commit: kept per commit. Returns
    {"id", "graph", "picked": [suite test rows]} or None when it cannot be worked out."""
    from .pullrequests import host_for
    from .suites import tests_of
    installation = pr["jira_installation"]
    commit = pr.get("head_commit")
    row = await (await conn.execute(
        """select id, graph from impact_maps where installation_id = %s and pull_request_id = %s
           and commit_sha = %s""", (installation, pr["id"], commit))).fetchone()
    suites = await candidate_suites(conn, installation, pr.get("issue_key") or "", ticket)
    tests: list[dict] = []
    for s in suites:
        for t in await tests_of(conn, str(s["id"]), ("active",)):
            tests.append({**t, "suite_name": s["name"], "always": s["on_pull_requests"] == "all"})
    if row:
        graph = row[1]
        picked_ids = {n["ref"] for n in graph.get("nodes", []) if n.get("kind") == "test"
                      and n.get("picked") and n.get("suite")}
        return {"id": str(row[0]), "graph": graph,
                "picked": [t for t in tests if str(t["id"]) in picked_ids]}
    try:
        host = await host_for(conn, pr)
        files = await host.changed_files(pr)
    except Exception as err:
        log.info("changed files of %s unavailable: %s", pr.get("id"), err)
        return None
    if not files:
        return None
    refs = {f"T{i}": t for i, t in enumerate(tests[:100], 1)}
    from .coverage import known_screens
    app = f"{pr.get('host')}:{(pr.get('repo_full_name') or '').lower()}"
    screens = await known_screens(conn, installation, app, 50)
    pages = [{"title": s["title"] or "", "url": s["path"]} for s in screens]
    pages += [p for s in suites for p in (s.get("pages") or [])][:max(0, 60 - len(pages))]
    prompt = PROMPT.format(
        title=pr.get("title") or f"#{pr.get('pr_number')}",
        ticket=f"{pr.get('issue_key')} {ticket.get('summary') or ''}",
        files="\n".join(f"- {f['path']} (+{f['added']} -{f['removed']})"
                        + (f"\n  {f['patch'][:500]}" if f.get("patch") and len(files) <= 25
                           else "") for f in files[:150]),
        criteria="\n".join(f"{i}. {c}" for i, c in enumerate(ticket.get("criteria") or [], 1))
        or "(none)",
        pages="\n".join(f"- {p.get('url')}" + (f" ({p['title']})" if p.get("title") else "")
                        for p in pages) or "(none yet)",
        tests="\n".join(f"{ref}: [{t['suite_name']} / {t['group_name']}] {t['title']}"
                        for ref, t in refs.items()) or "(no suites yet)",
        max_picked=MAX_PICKED)
    try:
        answer = await json_completion(prompt, site=installation)
    except Exception as err:
        log.warning("impact analysis failed: %s", err)
        answer = {}
    import asyncio
    graph = await asyncio.to_thread(build_graph, pr, files, ticket, answer, refs)
    picked = [refs[n["code"]] for n in graph["nodes"]
              if n.get("kind") == "test" and n.get("picked") and n.get("code") in refs]
    picked += [t for t in tests if t["always"] and t not in picked]
    picked = picked[:MAX_PICKED]
    graph["pickedCount"] = len(picked) + len(ticket.get("criteria") or [])
    row = await (await conn.execute(
        """insert into impact_maps (installation_id, pull_request_id, commit_sha, issue_key,
                                    graph, summary)
           values (%s, %s, %s, %s, %s, %s)
           on conflict (installation_id, pull_request_id, commit_sha)
             do update set graph = excluded.graph, summary = excluded.summary
           returning id""",
        (installation, pr["id"], commit, pr.get("issue_key"), json.dumps(graph),
         graph.get("summary")))).fetchone()
    return {"id": str(row[0]), "graph": graph, "picked": picked}


def build_graph(pr: dict, files: list[dict], ticket: dict, answer: dict,
                refs: dict[str, dict]) -> dict:
    """Nodes and links with fixed positions (the same picture in Jira and in the comment)."""
    nodes: list[dict] = [{"id": "pr", "kind": "pr", "label": f"#{pr.get('pr_number')}",
                          "hit": True}]
    links: list[dict] = []
    areas = [a for a in (answer.get("areas") or []) if isinstance(a, dict) and a.get("name")][:6]
    area_ids: dict[str, str] = {}
    for i, a in enumerate(areas):
        aid = f"a{i}"
        area_ids[a["name"].strip().lower()] = aid
        nodes.append({"id": aid, "kind": "area", "label": a["name"].strip()[:30],
                      "why": (a.get("why") or "")[:120], "hit": True,
                      "pages": [str(x)[:200] for x in (a.get("pages") or [])
                                if isinstance(x, str) and x.strip()][:4]})
    shown_files = []
    for f in files[:40]:
        fid = f"f{len(shown_files)}"
        shown_files.append(f["path"])
        in_area = [area_ids[a["name"].strip().lower()] for a in areas
                   if f["path"] in (a.get("files") or [])]
        nodes.append({"id": fid, "kind": "file", "label": f["path"].split("/")[-1][:40],
                      "path": f["path"], "added": f["added"], "removed": f["removed"],
                      "hit": bool(in_area)})
        links.append({"from": "pr", "to": fid, "hit": True})
        for aid in in_area:
            links.append({"from": fid, "to": aid, "hit": True})
    # Areas with no file listed (shared code): reached from the pull request itself.
    for a in areas:
        aid = area_ids[a["name"].strip().lower()]
        if not any(lk["to"] == aid for lk in links):
            links.append({"from": "pr", "to": aid, "hit": True})
    # Acceptance criteria: always tested.
    crit_areas = {c.get("n"): c.get("areas") or [] for c in answer.get("criteria") or []
                  if isinstance(c, dict)}
    for i, c in enumerate(ticket.get("criteria") or [], 1):
        cid = f"c{i}"
        nodes.append({"id": cid, "kind": "test", "label": c[:60], "picked": True,
                      "criterion": i, "hit": True})
        targets = [area_ids.get(str(a).strip().lower()) for a in crit_areas.get(i, [])]
        targets = [t for t in targets if t] or (["a0"] if areas else ["pr"])
        for t in targets:
            links.append({"from": t, "to": cid, "hit": True})
    # Suite tests: picked ones linked to their areas; the others form the faint background,
    # grouped under their suite group.
    picked = {}
    for t in answer.get("tests") or []:
        if isinstance(t, dict) and t.get("ref") in refs:
            picked[t["ref"]] = t
    groups: dict[str, str] = {}
    for ref, test in refs.items():
        tid = f"t{ref[1:]}"
        hit = ref in picked
        node = {"id": tid, "kind": "test", "label": test["title"][:60], "code": ref,
                "ref": str(test["id"]), "suite": test["suite_name"],
                "group": test["group_name"], "picked": hit, "hit": hit,
                "why": (picked.get(ref) or {}).get("why")}
        nodes.append(node)
        if hit:
            targets = [area_ids.get(str(a).strip().lower())
                       for a in picked[ref].get("areas") or []]
            for t in [x for x in targets if x] or (["a0"] if areas else ["pr"]):
                links.append({"from": t, "to": tid, "hit": True})
        else:
            gkey = f"{test['suite_name']}/{test['group_name']}".lower()
            if gkey not in groups:
                gid = f"g{len(groups)}"
                groups[gkey] = gid
                nodes.append({"id": gid, "kind": "group", "label": test["group_name"][:30],
                              "hit": False})
            links.append({"from": groups[gkey], "to": tid, "hit": False})
    gids = [n["id"] for n in nodes if n["kind"] == "group"]
    for a, b in zip(gids, gids[1:] + gids[:1]) if len(gids) > 2 else []:
        links.append({"from": a, "to": b, "hit": False})
    layout(nodes, links)
    picked_tests = [n for n in nodes if n["kind"] == "test" and n.get("picked")]
    return {"pr": {"number": pr.get("pr_number"), "title": pr.get("title"),
                   "repo": pr.get("repo_full_name"), "commit": (pr.get("head_commit") or "")[:7],
                   "host": pr.get("host")},
            "nodes": nodes, "links": links,
            "areas": [n["label"] for n in nodes if n["kind"] == "area"],
            "files": len(files), "suiteTests": len(refs),
            "pickedSuite": sum(1 for n in picked_tests if n.get("suite")),
            "risk": answer.get("risk") if answer.get("risk") in ("low", "medium", "high") else None,
            "summary": (answer.get("summary") or "")[:300] or None}


def layout(nodes: list[dict], links: list[dict], width: float = 560,
           height: float = 330) -> None:
    """Fixed positions, the same for the same pull request: the pull request in the middle,
    the areas it reaches around it, changed files on the way, picked tests fanned out from
    their area, and the rest of the suites as a faint outer ring."""
    rnd = random.Random(7)
    tau = math.tau
    pos: dict[str, list[float]] = {"pr": [0.0, 0.0]}
    kind = {n["id"]: n["kind"] for n in nodes}
    parent: dict[str, str] = {}
    for lk in links:
        if kind.get(lk["to"]) in ("test", "file") and lk["to"] not in parent:
            parent[lk["to"]] = lk["from"]
        if kind.get(lk["to"]) == "area" and kind.get(lk["from"]) == "file":
            parent.setdefault(lk["from"] + ">area", lk["to"])
    areas = [n["id"] for n in nodes if n["kind"] == "area"]
    groups = [n["id"] for n in nodes if n["kind"] == "group"]
    base = rnd.random() * tau
    for i, a in enumerate(areas):
        ang = base + tau * i / max(1, len(areas))
        pos[a] = [math.cos(ang) * 120, math.sin(ang) * 95]
    for n in nodes:
        if n["kind"] != "file":
            continue
        area = parent.get(n["id"] + ">area")
        if area and area in pos:
            t = 0.45 + 0.2 * rnd.random()
            pos[n["id"]] = [pos[area][0] * t + rnd.uniform(-14, 14),
                            pos[area][1] * t + rnd.uniform(-14, 14)]
        else:
            ang = rnd.random() * tau
            pos[n["id"]] = [math.cos(ang) * 45, math.sin(ang) * 38]
    off = base + tau / max(2, len(groups) * 2)
    for i, g in enumerate(groups):
        ang = off + tau * i / max(1, len(groups))
        pos[g] = [math.cos(ang) * 255, math.sin(ang) * 175]
    kids: dict[str, list[str]] = {}
    for n in nodes:
        if n["kind"] == "test" and n["id"] in parent:
            kids.setdefault(parent[n["id"]], []).append(n["id"])
    for p_id, children in kids.items():
        px, py = pos.get(p_id, [0.0, 0.0])
        out = math.atan2(py, px) if (px or py) else rnd.random() * tau
        spread = min(math.pi * 1.1, 0.42 * len(children) + 0.3)
        radius = 40 if kind.get(p_id) == "group" else 58
        for j, c in enumerate(children):
            ang = out - spread / 2 + spread * (j + 0.5) / len(children)
            r = radius + (j % 2) * 14
            pos[c] = [px + math.cos(ang) * r, py + math.sin(ang) * r]
    for n in nodes:
        pos.setdefault(n["id"], [rnd.uniform(-60, 60), rnd.uniform(-40, 40)])
    # Push apart what overlaps; the pull request stays in the middle.
    ids = list(pos)
    for _ in range(80):
        moved = False
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                dx, dy = pos[a][0] - pos[b][0], pos[a][1] - pos[b][1]
                d = math.hypot(dx, dy) or 0.01
                if d < 16:
                    push = (16 - d) / 2
                    ux, uy = dx / d, dy / d
                    if a != "pr":
                        pos[a][0] += ux * push
                        pos[a][1] += uy * push
                    if b != "pr":
                        pos[b][0] -= ux * push
                        pos[b][1] -= uy * push
                    moved = True
        if not moved:
            break
    # Fit to the canvas.
    xs, ys = [v[0] for v in pos.values()], [v[1] for v in pos.values()]
    span_x, span_y = max(max(xs) - min(xs), 1), max(max(ys) - min(ys), 1)
    scale = min((width - 40) / span_x, (height - 40) / span_y, 1.6)
    mid_x, mid_y = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    for n in nodes:
        x, y = pos[n["id"]]
        n["x"] = round(width / 2 + (x - mid_x) * scale, 1)
        n["y"] = round(height / 2 + (y - mid_y) * scale, 1)


# ---------------------------------------------------------------- the picture

BRAND, HIT, FAINT, LINE, INK, MUTED = "#c4420a", "#e0763f", "#c9c6c4", "#edeae9", "#1e1f21", \
    "#6d6e6f"


def svg(graph: dict) -> str:
    """The blast radius card as an SVG, for the pull request comment (also readable alone)."""
    w, top = 600, 96
    gh = 330
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{top + gh + 70}" '
           f'viewBox="0 0 {w} {top + gh + 70}" font-family="Inter,Segoe UI,Helvetica,Arial,'
           'sans-serif">',
           f'<rect x="0.5" y="0.5" width="{w - 1}" height="{top + gh + 69}" rx="16" '
           f'fill="#fff" stroke="{LINE}"/>']
    pr = graph.get("pr") or {}
    tested = graph.get("pickedCount") or 0
    out.append(f'<text x="24" y="38" font-size="14" fill="{MUTED}">Blast radius  #'
               f'{html.escape(str(pr.get("number") or ""))}  {html.escape(pr.get("commit") or "")}'
               '</text>')
    out.append(f'<text x="24" y="74" font-size="30" font-weight="700" fill="{INK}">{tested}'
               f'<tspan font-size="16" font-weight="500" fill="{MUTED}" dx="8">'
               f'{"check" if tested == 1 else "checks"} selected, {graph.get("files", 0)} files '
               'changed</tspan></text>')
    ox, oy = 20, top
    for lk in graph.get("links", []):
        a, b = nodes.get(lk["from"]), nodes.get(lk["to"])
        if not a or not b:
            continue
        colour, wdt, op = (BRAND, 1.6, 0.85) if lk.get("hit") else (FAINT, 0.8, 0.45)
        out.append(f'<line x1="{a["x"] + ox}" y1="{a["y"] + oy}" x2="{b["x"] + ox}" '
                   f'y2="{b["y"] + oy}" stroke="{colour}" stroke-width="{wdt}" '
                   f'stroke-opacity="{op}"/>')
    for n in graph.get("nodes", []):
        x, y = n["x"] + ox, n["y"] + oy
        if n["kind"] == "pr":
            out.append(f'<circle cx="{x}" cy="{y}" r="17" fill="{BRAND}"/>')
            out.append(f'<text x="{x}" y="{y + 4}" font-size="11" font-weight="700" '
                       f'text-anchor="middle" fill="#fff">{html.escape(n["label"])}</text>')
        elif n["kind"] == "area":
            out.append(f'<circle cx="{x}" cy="{y}" r="11" fill="#fff" stroke="{HIT}" '
                       f'stroke-width="2"/><circle cx="{x}" cy="{y}" r="5" fill="{BRAND}"/>')
        elif n["kind"] == "file":
            out.append(f'<rect x="{x - 3}" y="{y - 3}" width="6" height="6" rx="1.5" '
                       f'fill="{BRAND if n.get("hit") else FAINT}"/>')
        elif n["kind"] == "group":
            out.append(f'<circle cx="{x}" cy="{y}" r="7" fill="#fff" stroke="{FAINT}" '
                       'stroke-width="1.4"/>')
        else:
            out.append(f'<circle cx="{x}" cy="{y}" r="{4.5 if n.get("picked") else 3}" '
                       f'fill="{BRAND if n.get("picked") else FAINT}"/>')
    # Area names last, so no line or node covers them.
    for n in graph.get("nodes", []):
        if n["kind"] == "area":
            out.append(f'<text x="{n["x"] + ox}" y="{n["y"] + oy - 18}" font-size="12" '
                       f'font-weight="600" text-anchor="middle" fill="{INK}" stroke="#fff" '
                       f'stroke-width="4" stroke-linejoin="round" paint-order="stroke">'
                       f'{html.escape(n["label"])}</text>')
    areas = graph.get("areas") or []
    if areas:
        y = top + gh + 30
        out.append(f'<line x1="0" y1="{top + gh + 8}" x2="{w}" y2="{top + gh + 8}" '
                   f'stroke="{LINE}"/>')
        out.append(f'<text x="24" y="{y + 5}" font-size="14" fill="{MUTED}">Areas</text>')
        x = 78
        for a in areas[:5]:
            width = 18 + 7.6 * len(a)
            out.append(f'<rect x="{x}" y="{y - 13}" width="{width}" height="28" rx="14" '
                       f'fill="#fff" stroke="{LINE}" stroke-width="1.5"/>'
                       f'<text x="{x + width / 2}" y="{y + 5}" font-size="13" '
                       f'text-anchor="middle" fill="{INK}">{html.escape(a)}</text>')
            x += width + 8
    out.append("</svg>")
    return "".join(out)


@router.get("/impact/{impact_id}.svg")
async def impact_svg(impact_id: str, k: str = "") -> Response:
    if not hmac.compare_digest(k or "", sign(impact_id)):
        raise HTTPException(404)
    async with db.pool.connection() as conn:
        try:
            row = await (await conn.execute("select graph from impact_maps where id = %s",
                                            (impact_id,))).fetchone()
        except Exception as err:
            raise HTTPException(404) from err
    if not row:
        raise HTTPException(404)
    return Response(svg(row[0]), media_type="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=3600"})


async def for_run(conn, impact_id: str | None) -> dict | None:
    """The graph for the results view, with its picture's address."""
    if not impact_id:
        return None
    row = await (await conn.execute("select graph from impact_maps where id = %s",
                                    (impact_id,))).fetchone()
    if not row:
        return None
    return {**row[0], "id": str(impact_id), "imageUrl": image_url(str(impact_id))}
