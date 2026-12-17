"""Design drift: a Figma frame against the screen the team built.

Where designs come from: a Figma link in the work item (its description, or a link on it), or a
Figma frame linked to a screen on the app map. Every run or explorer that reaches a linked screen
checks it; a test run also checks the frames its work item links to, on the page that matches
them best.

How it is checked (the runner's design.py): Figma's API gives the frame as a picture and its
layers (each text with its font, size, weight and colour, and its place in the frame). The runner
opens the built screen at the frame's width, reads the page's own elements the same way, matches
texts, and lists what differs: wording, letter case, font size and weight, colour, spacing and
position, texts missing from either side. A pixel comparison alone would flag everything, since
real data and fonts never match a mockup exactly. The model then looks at both pictures once to
describe each difference plainly, mark the ones that are only placeholder content, and add what
texts cannot show (an icon, an image, a border).

The team's Figma access is a personal access token with read-only file access, kept sealed like
test account passwords. A person accepts a difference as intended or rejects it; with the merge
rule on, unreviewed differences need a reason to approve.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Annotated, Literal
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, launcher
from .accounts import require_settings
from .forge_auth import ForgeContext, forge_context

log = logging.getLogger("testninja.design")
router = APIRouter()

FIGMA_API = "https://api.figma.com/v1"
FIGMA_URL = re.compile(r"https://(?:www\.)?figma\.com/(?:design|file|proto)/[A-Za-z0-9]+[^\s)\]>\"']*",
                       re.I)
MAX_FRAMES = 6
MAX_TEXTS = 160
MAX_BOXES = 80
GATES = ("report", "review_drift")


# ---------------------------------------------------------------- Figma

def parse_figma_url(url: str | None) -> tuple[str, str] | None:
    """(file key, node id) from a Figma link to a frame; None when the link names no frame.
    Branch links use the branch's key."""
    if not url:
        return None
    try:
        u = urlsplit(url.strip())
    except ValueError:
        return None
    if not (u.hostname or "").endswith("figma.com"):
        return None
    parts = [p for p in u.path.split("/") if p]
    if len(parts) < 2 or parts[0] not in ("design", "file", "proto"):
        return None
    key = parts[1]
    if len(parts) >= 4 and parts[2] == "branch":
        key = parts[3]
    node = (parse_qs(u.query).get("node-id") or [""])[0]
    node = unquote(node).replace("-", ":").strip()
    if not re.fullmatch(r"[A-Za-z0-9]+", key) or not re.fullmatch(r"I?\d+:\d+(;\d+:\d+)*", node):
        return None
    return key, node


def figma_links(*texts: str | None) -> list[str]:
    out: list[str] = []
    for text in texts:
        for m in FIGMA_URL.finditer(text or ""):
            url = m.group(0).rstrip(".,;")
            if parse_figma_url(url) and url not in out:
                out.append(url)
    return out


class FigmaError(Exception):
    pass


class Figma:
    def __init__(self, token: str):
        self.headers = {"X-Figma-Token": token}

    async def get(self, path: str, **params) -> dict:
        async with httpx.AsyncClient(timeout=25) as http:
            r = await http.get(f"{FIGMA_API}{path}", headers=self.headers, params=params)
        if r.status_code in (401, 403):
            raise FigmaError("Figma refused the token, or it cannot open this file. Check the "
                             "token in TestNinja's settings (Design tab) and that its owner can "
                             "open the file.")
        if r.status_code == 404:
            raise FigmaError("Figma has no such file or frame. Copy the link again with the "
                             "frame selected (Copy link to selection).")
        if r.status_code == 429:
            raise FigmaError("Figma asked TestNinja to slow down. Try again in a minute.")
        if r.status_code >= 400:
            raise FigmaError(f"Figma answered {r.status_code}.")
        return r.json()

    async def me(self) -> dict:
        return await self.get("/me")

    async def nodes(self, file_key: str, ids: list[str]) -> dict:
        data = await self.get(f"/files/{file_key}/nodes", ids=",".join(ids))
        return {k: (v or {}).get("document") for k, v in (data.get("nodes") or {}).items()}

    async def images(self, file_key: str, ids: list[str], scale: float = 1) -> dict:
        data = await self.get(f"/images/{file_key}", ids=",".join(ids), format="png",
                              scale=str(scale))
        if data.get("err"):
            raise FigmaError(f"Figma could not draw the frame: {data['err']}")
        return data.get("images") or {}


def _hex(paint: dict | None) -> str | None:
    if not paint or paint.get("type") != "SOLID" or paint.get("visible") is False:
        return None
    c = paint.get("color") or {}
    a = (c.get("a", 1) or 1) * (paint.get("opacity", 1) if paint.get("opacity") is not None else 1)
    rgb = "".join(f"{round(max(0, min(1, c.get(k, 0))) * 255):02x}" for k in "rgb")
    return f"#{rgb}" + (f"{round(a * 255):02x}" if a < 0.99 else "")


def flatten(frame: dict) -> dict:
    """A frame's layers as the runner compares them: every visible text with its words, font
    and colour, and the coloured boxes (buttons, cards, inputs), each placed within the frame."""
    box = frame.get("absoluteBoundingBox") or {}
    ox, oy = box.get("x", 0), box.get("y", 0)
    texts: list[dict] = []
    boxes: list[dict] = []

    def place(n: dict) -> dict | None:
        b = n.get("absoluteBoundingBox")
        if not b:
            return None
        return {"x": round(b["x"] - ox, 1), "y": round(b["y"] - oy, 1),
                "w": round(b.get("width", 0), 1), "h": round(b.get("height", 0), 1)}

    def walk(n: dict, depth: int = 0) -> None:
        if n.get("visible") is False or depth > 40:
            return
        kind = n.get("type")
        where = place(n)
        if kind == "TEXT" and where and (n.get("characters") or "").strip():
            st = n.get("style") or {}
            fills = [f for f in n.get("fills") or [] if f.get("visible") is not False]
            texts.append({"text": n["characters"][:400], "box": where, "name": n.get("name"),
                          "font": {"family": st.get("fontFamily"),
                                   "size": st.get("fontSize"), "weight": st.get("fontWeight"),
                                   "case": st.get("textCase"),
                                   "lineHeight": st.get("lineHeightPx")},
                          "color": _hex(fills[0]) if fills else None})
        elif kind in ("RECTANGLE", "FRAME", "INSTANCE", "COMPONENT", "ELLIPSE") and where \
                and depth > 0 and where["w"] >= 8 and where["h"] >= 8:
            fills = [f for f in n.get("fills") or [] if f.get("visible") is not False]
            strokes = [f for f in n.get("strokes") or [] if f.get("visible") is not False]
            fill, stroke = (_hex(fills[0]) if fills else None), (_hex(strokes[0]) if strokes else None)
            if fill or stroke:
                boxes.append({"name": n.get("name"), "kind": kind.lower(), "box": where,
                              "fill": fill, "stroke": stroke,
                              "radius": n.get("cornerRadius")})
        for child in n.get("children") or []:
            walk(child, depth + 1)
    walk(frame)
    texts.sort(key=lambda t: (t["box"]["y"], t["box"]["x"]))
    return {"name": frame.get("name"), "width": round(box.get("width", 0)),
            "height": round(box.get("height", 0)), "texts": texts[:MAX_TEXTS],
            "boxes": boxes[:MAX_BOXES],
            "background": _hex((frame.get("fills") or [None])[0]) if frame.get("fills") else None}


async def figma_for(conn, installation_id: str) -> Figma | None:
    row = await (await conn.execute(
        "select figma_token from installations where installation_id = %s",
        (installation_id,))).fetchone()
    if not row or not row[0]:
        return None
    from .secrets_box import unseal
    try:
        return Figma(unseal(installation_id, row[0]))
    except RuntimeError:
        return None


async def frames(figma: Figma, wanted: list[dict]) -> list[dict]:
    """Each wanted frame ({fileKey, nodeId, ...}) with its picture's address and its layers.
    Frames Figma cannot give are left out (with the reason logged)."""
    by_file: dict[str, list[dict]] = {}
    for w in wanted:
        by_file.setdefault(w["fileKey"], []).append(w)
    out = []
    for key, items in by_file.items():
        ids = list(dict.fromkeys(w["nodeId"] for w in items))
        try:
            docs, images = await asyncio.gather(figma.nodes(key, ids), figma.images(key, ids))
        except FigmaError as err:
            log.info("figma %s: %s", key, err)
            continue
        for w in items:
            doc, image = docs.get(w["nodeId"]), images.get(w["nodeId"])
            if not doc or not image:
                continue
            flat = flatten(doc)
            if not flat["width"] or not flat["height"]:
                continue
            out.append({**w, "name": w.get("name") or flat["name"], "imageUrl": image,
                        "width": flat["width"], "height": flat["height"],
                        "texts": flat["texts"], "boxes": flat["boxes"],
                        "background": flat["background"]})
    return out


# ---------------------------------------------------------------- what a run checks

async def runner_designs(conn, run_id: str) -> list[dict]:
    """The designs a run compares the built app with: frames its work item links to, and frames
    linked to screens of its app (checked only where the run goes). [] when the team has no
    Figma access, turned design checks off, or the run has no web address."""
    try:
        cur = await conn.execute(
            """select r.*, i.design_checks, i.figma_token is not null as has_figma
               from runs r join installations i on i.installation_id = r.installation_id
               where r.id = %s""", (run_id,))
        row = await cur.fetchone()
        if not row:
            return []
        run = dict(zip([c.name for c in cur.description], row))
        if run["purpose"] not in ("test", "map", "design") or not run["preview_url"] \
                or not run["design_checks"] or not run["has_figma"]:
            return []
        figma = await figma_for(conn, run["installation_id"])
        if not figma:
            return []
        wanted: list[dict] = []
        if run["purpose"] == "test":
            for url in figma_links(run.get("ticket_summary"), run.get("ticket_context"))[:4]:
                key, node = parse_figma_url(url)
                wanted.append({"fileKey": key, "nodeId": node, "url": url, "source": "work_item"})
        app = run.get("app")
        if not app:
            from .coverage import resolve_app
            app = await resolve_app(conn, run["installation_id"], run)
        only = None
        if run["purpose"] == "design":
            only = (run.get("ticket_context") or "").strip() or None      # the screen asked for
        links = await (await conn.execute(
            """select path, file_key, node_id, url, name from design_links
               where installation_id = %s and app = %s
               and (%s::text is null or path = %s)""",
            (run["installation_id"], app, only, only))).fetchall()
        for path, key, node, url, name in links:
            if not any(w["fileKey"] == key and w["nodeId"] == node for w in wanted):
                wanted.append({"fileKey": key, "nodeId": node, "url": url, "name": name,
                               "path": path, "source": "screen"})
        if not wanted:
            return []
        return await frames(figma, wanted[:MAX_FRAMES])
    except Exception:  # noqa: BLE001  (a run goes on without design checks)
        log.exception("designs for run %s", run_id)
        return []


async def save_checks(conn, run_id: str, items: list[dict]) -> None:
    from .platforms import _app
    inst, app = await _app(conn, run_id)
    await conn.execute("delete from design_checks where run_id = %s", (run_id,))
    for c in items[:MAX_FRAMES]:
        if not isinstance(c, dict) or not c.get("fileKey"):
            continue
        diffs = []
        for i, d in enumerate(c.get("differences") or [], 1):
            if isinstance(d, dict):
                diffs.append({**{k: d.get(k) for k in ("kind", "what", "severity", "design",
                                                        "built", "content", "detail")},
                              "n": d.get("n") or i})
        state = c.get("state") if c.get("state") in ("match", "drift", "failed", "no_page") else (
            "drift" if any(not d.get("content") for d in diffs) else "match")
        await conn.execute(
            """insert into design_checks (run_id, installation_id, app, path, file_key, node_id,
                                          figma_url, frame_name, page_url, screen, source,
                                          design_path, built_path, width, height, built_height,
                                          state, note, differences, summary)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s, %s)""",
            (run_id, inst, app, c.get("path"), c["fileKey"], c.get("nodeId"), c.get("url"),
             (c.get("name") or None), (c.get("pageUrl") or None), c.get("screen") or "desktop",
             "screen" if c.get("source") == "screen" else "work_item", c.get("designPath"),
             c.get("builtPath"), c.get("width"), c.get("height"), c.get("builtHeight"), state,
             (str(c.get("note") or "")[:400] or None), json.dumps(diffs[:40]),
             (str(c.get("summary") or "")[:600] or None)))


# ---------------------------------------------------------------- reading them

def check_view(row: dict, links: dict) -> dict:
    diffs = row["differences"] or []
    drift = [d for d in diffs if not d.get("content")]
    return {"id": str(row["id"]), "runId": str(row["run_id"]) if row.get("run_id") else None,
            "path": row["path"], "frame": row["frame_name"], "figmaUrl": row["figma_url"],
            "pageUrl": row["page_url"], "screen": row["screen"], "source": row["source"],
            "state": row["state"], "note": row["note"], "summary": row["summary"],
            "designUrl": links.get(row["design_path"]), "builtUrl": links.get(row["built_path"]),
            "width": row["width"], "height": row["height"], "builtHeight": row["built_height"],
            "differences": diffs, "counts": {"drift": len(drift), "content": len(diffs) - len(drift)},
            "review": row["review"],
            "createdAt": row["created_at"].isoformat() if row.get("created_at") else None}


async def _checks(conn, sql: str, args: tuple) -> list[dict]:
    cur = await conn.execute(sql, args)
    rows = [dict(zip([c.name for c in cur.description], r)) for r in await cur.fetchall()]
    links = await launcher.signed_urls([x for r in rows for x in (r["design_path"],
                                                                  r["built_path"])])
    return [check_view(r, links) for r in rows]


async def for_run(conn, run_id: str) -> list[dict]:
    return await _checks(conn, "select * from design_checks where run_id = %s order by created_at",
                         (run_id,))


async def screen_design(conn, installation_id: str, app: str, path: str) -> dict | None:
    cur = await conn.execute("""select * from design_links where installation_id = %s
                                and app = %s and path = %s""", (installation_id, app, path))
    row = await cur.fetchone()
    link = dict(zip([c.name for c in cur.description], row)) if row else None
    latest = await _checks(conn, """select * from design_checks where installation_id = %s
                                    and app = %s and path = %s order by created_at desc
                                    limit 1""", (installation_id, app, path))
    if not link and not latest:
        return None
    thumb = (await launcher.signed_urls([link["thumb_path"]])).get(link["thumb_path"]) \
        if link and link.get("thumb_path") else None
    return {"link": {"url": link["url"], "name": link["name"], "width": link["width"],
                     "height": link["height"], "thumbUrl": thumb,
                     "linkedBy": link["linked_by"],
                     "at": link["created_at"].isoformat()} if link else None,
            "latest": latest[0] if latest else None}


async def gate_reason(conn, run_id: str) -> str | None:
    """With the "design differences need a review" rule: why approving needs a reason."""
    row = await (await conn.execute(
        """select i.design_gate from runs r join installations i
           on i.installation_id = r.installation_id where r.id = %s""", (run_id,))).fetchone()
    if not row or row[0] != "review_drift":
        return None
    n = (await (await conn.execute(
        """select count(*) from design_checks where run_id = %s and state = 'drift'
           and (review is null or review->>'decision' is null)""", (run_id,))).fetchone())[0]
    if not n:
        return None
    return f"{n} design{'s' if n != 1 else ''} with differences from Figma nobody reviewed"


# ---------------------------------------------------------------- settings

async def settings(conn, installation_id: str) -> dict:
    row = await (await conn.execute(
        """select figma_token is not null, figma_user, design_checks, design_gate, explore_prs,
                  platform_checks from installations where installation_id = %s""",
        (installation_id,))).fetchone()
    if not row:
        return {"figma": {"connected": False, "user": None}, "designChecks": True,
                "gate": "report", "explorePrs": False, "platformChecks": True}
    return {"figma": {"connected": bool(row[0]), "user": row[1]}, "designChecks": row[2],
            "gate": row[3] or "report", "explorePrs": row[4], "platformChecks": row[5]}


@router.post("/forge/settings/design")
async def design_settings(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        return await settings(conn, ctx.installation_id)


class DesignSettings(BaseModel):
    designChecks: bool
    gate: Literal["report", "review_drift"] = "report"
    explorePrs: bool = False
    platformChecks: bool = True


@router.post("/forge/settings/design/save")
async def save_settings(body: DesignSettings,
                        ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    from .runs import upsert_installation
    await upsert_installation(ctx)
    async with db.pool.connection() as conn:
        await conn.execute(
            """update installations set design_checks = %s, design_gate = %s, explore_prs = %s,
                      platform_checks = %s where installation_id = %s""",
            (body.designChecks, body.gate, body.explorePrs, body.platformChecks,
             ctx.installation_id))
        return await settings(conn, ctx.installation_id)


class FigmaToken(BaseModel):
    token: str = Field(min_length=20, max_length=200)


@router.post("/forge/settings/design/figma")
async def connect_figma(body: FigmaToken,
                        ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Keep the team's Figma token after checking it works. It goes in and never comes back."""
    require_settings(ctx)
    token = body.token.strip()
    try:
        me = await Figma(token).me()
    except FigmaError as err:
        raise HTTPException(400, {"error": "Figma did not accept this token. Make a personal "
                                           "access token with read access to files, and paste "
                                           "it whole."}) from err
    except httpx.HTTPError as err:
        raise HTTPException(502, {"error": "Figma could not be reached. Try again."}) from err
    who = me.get("email") or me.get("handle") or "a Figma user"
    from .runs import upsert_installation
    from .secrets_box import seal
    await upsert_installation(ctx)
    async with db.pool.connection() as conn:
        await conn.execute("""update installations set figma_token = %s, figma_user = %s
                              where installation_id = %s""",
                           (seal(ctx.installation_id, token), who[:200], ctx.installation_id))
        return await settings(conn, ctx.installation_id)


@router.post("/forge/settings/design/figma/remove")
async def disconnect_figma(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    async with db.pool.connection() as conn:
        await conn.execute("""update installations set figma_token = null, figma_user = null
                              where installation_id = %s""", (ctx.installation_id,))
        return await settings(conn, ctx.installation_id)


# ---------------------------------------------------------------- linking a frame to a screen

class LinkIn(BaseModel):
    app: str = Field(max_length=300)
    path: str = Field(max_length=300)
    url: str = Field(max_length=1000)


@router.post("/forge/map/design/link")
async def link(body: LinkIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Link a Figma frame to a screen of the map: checked whenever a run or explorer gets there."""
    parsed = parse_figma_url(body.url)
    if not parsed:
        raise HTTPException(400, {"error": "Paste a Figma link to a frame: in Figma, select the "
                                           "frame and use Copy link to selection."})
    key, node = parsed
    async with db.pool.connection() as conn:
        figma = await figma_for(conn, ctx.installation_id)
    if not figma:
        raise HTTPException(409, {"error": "Connect Figma first: a Jira admin adds a Figma token "
                                           "in TestNinja's settings (Design tab)."})
    try:
        docs, images = await asyncio.gather(figma.nodes(key, [node]),
                                            figma.images(key, [node], 0.5))
    except FigmaError as err:
        raise HTTPException(409, {"error": str(err)}) from err
    doc = docs.get(node)
    if not doc:
        raise HTTPException(409, {"error": "Figma has no such frame in that file."})
    flat = flatten(doc)
    thumb = None
    if images.get(node):
        try:
            async with httpx.AsyncClient(timeout=30) as http:
                r = await http.get(images[node])
            if r.status_code == 200 and r.content:
                thumb = f"{ctx.installation_id}/designs/{key}-{node.replace(':', '-')}.png"
                blob = launcher.bucket().blob(thumb)
                await asyncio.to_thread(blob.upload_from_string, r.content,
                                        content_type="image/png")
        except Exception as err:  # noqa: BLE001  (the link stands without its picture)
            log.info("figma thumbnail: %s", err)
            thumb = None
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into design_links (installation_id, app, path, file_key, node_id, url, name,
                                         width, height, thumb_path, linked_by)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (installation_id, app, path) do update
                 set file_key = excluded.file_key, node_id = excluded.node_id,
                     url = excluded.url, name = excluded.name, width = excluded.width,
                     height = excluded.height, thumb_path = excluded.thumb_path,
                     linked_by = excluded.linked_by, created_at = now()""",
            (ctx.installation_id, body.app, body.path, key, node, body.url.strip(),
             (flat["name"] or "")[:200] or None, flat["width"], flat["height"], thumb,
             ctx.account_id))
        return {"design": await screen_design(conn, ctx.installation_id, body.app, body.path)}


class ScreenIn(BaseModel):
    app: str = Field(max_length=300)
    path: str = Field(max_length=300)


@router.post("/forge/map/design/unlink")
async def unlink(body: ScreenIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        await conn.execute("""delete from design_links where installation_id = %s and app = %s
                              and path = %s""", (ctx.installation_id, body.app, body.path))
        return {"design": await screen_design(conn, ctx.installation_id, body.app, body.path)}


@router.post("/forge/map/design/check")
async def check_now(body: ScreenIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Compare a screen with its design now: a short run that opens the screen and checks it."""
    from .appmap import on_address
    from .coverage import best_address
    from .runs import insert_and_launch
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select l.url, s.example_url from design_links l
               left join app_screens s on s.installation_id = l.installation_id
                    and s.app = l.app and s.path = l.path
               where l.installation_id = %s and l.app = %s and l.path = %s""",
            (ctx.installation_id, body.app, body.path))).fetchone()
        if not row:
            raise HTTPException(404, {"error": "Link a Figma frame to this screen first."})
        base = await best_address(conn, ctx.installation_id, body.app)
        address = on_address(row[1] or body.path, base) if base else row[1]
        if not address or not address.startswith("http"):
            raise HTTPException(409, {"error": "TestNinja does not know an address for this "
                                               "screen yet. Explore the app or run a test first."})
        busy = await (await conn.execute(
            """select id from runs where installation_id = %s and purpose = 'design'
               and app = %s and ticket_context = %s and state in ('queued', 'running')
               limit 1""", (ctx.installation_id, body.app, body.path))).fetchone()
        if busy:
            return {"runId": str(busy[0])}
        from .accounts import default_account_id
        run_id = await insert_and_launch(
            conn, installation_id=ctx.installation_id, issue_key=f"map:design",
            ticket={"summary": f"Checking {body.path} against its design",
                    "context": body.path},
            preview=address, criteria=[], trigger="map", triggered_by=ctx.account_id,
            account_id=await default_account_id(conn, ctx.installation_id), purpose="design",
            screens=["desktop"], app=body.app)
    return {"runId": run_id}


class ReviewIn(BaseModel):
    checkId: str = Field(max_length=60)
    decision: Literal["accepted", "rejected", "clear"]
    note: str | None = Field(default=None, max_length=500)


@router.post("/forge/jira/design/review")
async def review(body: ReviewIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Accept a design's differences as intended, or reject them for the developer."""
    from datetime import UTC, datetime
    value = None if body.decision == "clear" else {
        "decision": body.decision, "by": ctx.account_id, "note": (body.note or "").strip() or None,
        "at": datetime.now(UTC).isoformat()}
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """update design_checks set review = %s where id::text = %s and installation_id = %s
               returning run_id""",
            (json.dumps(value) if value else None, body.checkId, ctx.installation_id))
        ).fetchone()
        if not row:
            raise HTTPException(404, {"error": "That design check no longer exists."})
        checks = await for_run(conn, str(row[0])) if row[0] else []
        pr = await (await conn.execute(
            "select installation_id, issue_key, pull_request_id from runs where id = %s",
            (row[0],))).fetchone() if row[0] else None
        if pr and pr[2]:
            from .feedback import after_change
            await after_change(conn, pr[0], pr[1], str(pr[2]))
    return {"checks": checks}
