"""Add a work item's TestNinja results to any Confluence page, from the panel's menu.

A release checklist, a sprint review or a spec page gets one section at its end: the work item
as a smart link, the summary sentence, where and when it was tested, a table with every
criterion and its result, the screenshot of each failure, and links to the recording and the
results in Jira. It is ordinary page content, so it exports, searches and versions like the rest
of the page and stays as it was when it was added (a snapshot); the "TestNinja results" macro is
the live alternative. The page keeps a version note saying TestNinja added it.

Pages to pick from: the work item's own linked pages and report page first, then a title search.
"""

from __future__ import annotations

import asyncio
import io
import logging
from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, launcher
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, forge_tokens

log = logging.getLogger("testninja.pageadd")
router = APIRouter()

RESULT = {"passed": ("Passed", "green"), "failed": ("Failed", "red"),
          "could_not_verify": ("Could not verify", "yellow"), "not_tested": ("Not tested", "neutral"),
          "overridden": ("Accepted", "purple"), "pending": ("Waiting", "neutral")}
SCREEN = {"desktop": "Desktop", "tablet": "Tablet", "phone": "Phone", "firefox": "Firefox",
          "edge": "Edge", "safari": "Safari on iPhone", "android": "Android", "ios": "iPhone"}
MAX_SHOTS = 4


class PageSearch(BaseModel):
    issueKey: str
    query: str = Field(default="", max_length=200)


class AddToPage(BaseModel):
    issueKey: str
    pageId: str = Field(max_length=30, pattern=r"^\d+$")
    runId: str | None = None


@router.post("/forge/jira/confluence/pages")
async def pages(body: PageSearch, ctx: Annotated[ForgeContext, Depends(forge_context)],
                tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Pages to add results to: the work item's own pages first, then a title search."""
    from .confluence import Confluence, ConfluenceUnavailable
    try:
        cf = await Confluence.for_installation(ctx.installation_id)
    except ConfluenceUnavailable as err:
        return {"unavailable": str(err), "suggested": [], "found": []}
    suggested: list[dict] = []
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select page_id, title from report_pages where installation_id = %s
               and (ref = %s or ref = split_part(%s, '-', 1)) limit 3""",
            (ctx.installation_id, body.issueKey, body.issueKey))).fetchall()
    for page_id, title in rows:
        suggested.append({"id": str(page_id), "title": title, "why": "TestNinja report page"})
    try:
        from .comment import ticket_info
        from .reports import site
        from .jira import JiraClient
        cloud_id, token, _ = await site(ctx.installation_id)
        if cloud_id and (tokens.user or token):
            info = await ticket_info(JiraClient(cloud_id, tokens.user or token),
                                     ctx.installation_id, body.issueKey)
            for link in info.get("links") or []:
                pid = _page_id(link.get("url") or "")
                if link.get("confluence") and pid and all(x["id"] != pid for x in suggested):
                    suggested.append({"id": pid, "title": link.get("title"),
                                      "why": "Linked from the work item"})
    except Exception as err:  # noqa: BLE001  (suggestions are a nicety)
        log.info("linked pages of %s: %s", body.issueKey, err)
    found = []
    try:
        found = await cf.search_pages(body.query, limit=10)
    except Exception as err:  # noqa: BLE001
        log.info("page search: %s", err)
    return {"suggested": suggested[:5], "found": found}


def _page_id(url: str) -> str | None:
    import re
    m = re.search(r"/pages/(\d+)", url) or re.search(r"pageId=(\d+)", url)
    return m.group(1) if m else None


@router.post("/forge/jira/confluence/add")
async def add(body: AddToPage, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .confluence import Confluence, ConfluenceUnavailable
    from .runs import load_run
    async with db.pool.connection() as conn:
        run_id = body.runId
        if not run_id:
            row = await (await conn.execute(
                """select id from runs where installation_id = %s and issue_key = %s
                   and purpose = 'test' and state = 'finished' order by created_at desc limit 1""",
                (ctx.installation_id, body.issueKey))).fetchone()
            run_id = str(row[0]) if row else None
        run = await load_run(conn, run_id, ctx.installation_id) if run_id else None
        if not run or run["issueKey"] != body.issueKey:
            raise HTTPException(404, {"error": "There is no finished run of this work item to add."})
        raw = await (await conn.execute(
            """select position, screenshot_path, status from criterion_results
               where run_id = %s""", (run_id,))).fetchall()
        pr = await (await conn.execute(
            """select p.pr_number, p.repo_full_name from runs r
               join pull_requests p on p.id = r.pull_request_id where r.id = %s""",
            (run_id,))).fetchone()
    if run["state"] != "finished":
        raise HTTPException(409, {"error": "Wait for the run to finish, then add it."})
    try:
        cf = await Confluence.for_installation(ctx.installation_id)
        page = await cf.page(body.pageId)
    except ConfluenceUnavailable as err:
        raise HTTPException(409, {"error": str(err)}) from err
    if not page or not page.get("adf"):
        raise HTTPException(404, {"error": "TestNinja cannot open that page. It may be "
                                           "restricted, or the app has no access to its space."})
    shots = await _screenshots(cf, body.pageId, body.issueKey,
                               [(p, path) for p, path, status in raw
                                if path and status in ("failed", "could_not_verify")][:MAX_SHOTS])
    site = (ctx.site_url or "").rstrip("/")
    section = build_section(run, site, shots, pr)
    adf = page["adf"]
    adf["content"] = (adf.get("content") or []) + section
    await cf.update_page(body.pageId, page["title"], adf, page["version"],
                         f"TestNinja added the results of {body.issueKey}")
    return {"url": page["url"], "title": page["title"]}


async def _screenshots(cf, page_id: str, key: str, items: list[tuple[int, str]]) -> dict[int, dict]:
    out: dict[int, dict] = {}

    async def one(position: int, path: str) -> None:
        try:
            raw = await asyncio.to_thread(lambda: launcher.bucket().blob(path).download_as_bytes())
            from PIL import Image
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            if img.width > 1200:
                img = img.resize((1200, round(img.height * 1200 / img.width)))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=84)
            got = await cf.put_attachment(page_id, f"testninja-{key.lower()}-{position}.jpg",
                                          buf.getvalue(), "image/jpeg")
            if got.get("fileId"):
                out[position] = {"fileId": got["fileId"], "collection": got["collection"],
                                 "width": img.width, "height": img.height}
        except Exception as err:  # noqa: BLE001  (the section goes in without this picture)
            log.info("screenshot %s of %s for the page: %s", position, key, err)
    await asyncio.gather(*(one(p, path) for p, path in items))
    return out


def build_section(run: dict, site: str, shots: dict[int, dict], pr) -> list[dict]:
    """The section TestNinja adds to the page, as ADF."""
    from datetime import datetime

    from .report_pages import card, h, p, status_lozenge, t, table
    key = run["issueKey"]
    when = datetime.fromisoformat(run["createdAt"]).astimezone(UTC).strftime("%d %b %Y, %H:%M UTC")
    screens = ", ".join(SCREEN.get(s, s) for s in run.get("screens") or [])
    where = [f"Tested {when}"]
    if screens:
        where.append(f"on {screens}")
    if run.get("commit"):
        where.append(f"at commit {run['commit'][:7]}")
    if pr:
        where.append(f"(pull request #{pr[0]}{' in ' + pr[1] if pr[1] else ''})")
    out: list[dict] = [{"type": "rule"}, h(f"TestNinja results: {key}")]
    if site:
        out.append({"type": "paragraph", "content": [card(f"{site}/browse/{key}")]})
    out.append(p(t(run["summary"] or "", "strong")))
    out.append(p(t(" ".join(where) + ".")))
    several = len({r.get("screen") for r in run["results"]}) > 1
    head = ["#", "Acceptance criterion", "Result"] + (["Screen"] if several else []) + \
        ["What the tester saw"]
    rows = []
    for r in sorted(run["results"], key=lambda r: (r["position"])):
        label, color = RESULT.get(r["status"], (r["status"], "neutral"))
        row = [[t(str(r.get("number") or r["position"]))], [t(r["criterion"][:400])],
               [status_lozenge(label, color)]]
        if several:
            row.append([t(SCREEN.get(r.get("screen") or "", r.get("screen") or ""))])
        seen = r.get("observed") if r["status"] != "passed" else ""
        row.append([t((seen or "")[:400])] if seen else [t("")])
        rows.append(row)
    out.append(table(head, rows))
    for r in run["results"]:
        pic = shots.get(r["position"])
        if not pic:
            continue
        label = RESULT.get(r["status"], ("", ""))[0]
        out.append(p(t(f"{label}: ", "strong"), t(r["criterion"][:300])))
        out.append({"type": "mediaSingle", "attrs": {"layout": "center", "width": 70},
                    "content": [{"type": "media", "attrs": {
                        "type": "file", "id": pic["fileId"], "collection": pic["collection"],
                        "width": pic["width"], "height": pic["height"]}}]})
    links = []
    if run.get("watchUrl"):
        links += [t("Watch the recording", href=run["watchUrl"]), t("   ")]
    if site:
        links.append(t(f"Full results of {key} in Jira", href=f"{site}/browse/{key}"))
    if links:
        out.append(p(*links))
    out.append(p(t("Added by TestNinja. This section is a snapshot; it does not change when "
                   "the work item is tested again.", "em")))
    return out
