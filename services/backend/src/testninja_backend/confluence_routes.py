"""TestNinja in Confluence, and the Confluence part of the settings page.

Confluence modules (manifest):
  byline (confluence:contentBylineItem)  "4 of 6 passed" on pages that mention work items or are
                                          TestNinja report pages; opens the list
  macro "TestNinja results"               live results of a work item, an epic, a release or a
                                          JQL search, in any page
  context menu "Check on the app"         checks a selected sentence on the team's app (staging),
                                          with a recording, without a work item

Settings (Jira admin page, Confluence tab): the space for report pages, which pages to keep,
the testing guide page, and the default address for checks from a page.
"""

from __future__ import annotations

import logging
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .accounts import require_settings
from .confluence import Confluence, ConfluenceUnavailable
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, forge_tokens

log = logging.getLogger("testninja.confluence_routes")
router = APIRouter()

KEY = re.compile(r"/browse/([A-Z][A-Z0-9_]+-\d+)")
BARE_KEY = re.compile(r"\b([A-Z][A-Z0-9_]{1,9}-\d{1,7})\b")

GUIDE_TITLE = "Testing guide"


async def _remember(ctx: ForgeContext, tokens: ForgeTokens) -> None:
    from .pullrequests import remember
    await remember(ctx, tokens)


async def _cf(installation_id: str) -> Confluence:
    try:
        return await Confluence.for_installation(installation_id)
    except ConfluenceUnavailable as err:
        raise HTTPException(409, {"error": str(err)}) from err


# ---------------------------------------------------------------- settings

async def settings_view(installation_id: str) -> dict:
    from .report_pages import page_settings
    s = await page_settings(installation_id)
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select confluence_base_url, confluence_token_at, check_address
               from installations where installation_id = %s""",
            (installation_id,))).fetchone()
        pages = await (await conn.execute(
            """select kind, ref, page_id, title, updated_at, last_error from report_pages
               where installation_id = %s order by updated_at desc limit 30""",
            (installation_id,))).fetchall()
    out = {"connected": bool(row and row[0]), "lastConfluenceCall":
           row[1].isoformat() if row and row[1] else None,
           "checkAddress": row[2] if row else None,
           "spaceKey": s["spaceKey"], "spaceId": s["spaceId"], "reportEpics": s["epics"],
           "reportReleases": s["releases"], "readLinkedPages": s["readLinked"],
           "guide": None, "spaces": [], "error": None,
           "pages": [{"kind": k, "ref": r, "pageId": p, "title": t,
                      "updatedAt": u.isoformat(), "error": e} for k, r, p, t, u, e in pages]}
    if not out["connected"]:
        return out
    try:
        cf = await Confluence.for_installation(installation_id)
        out["spaces"] = await cf.spaces()
        if s["guidePageId"]:
            page = await cf.page(s["guidePageId"], body=False)
            out["guide"] = {"id": s["guidePageId"], "title": page["title"], "url": page["url"]} \
                if page else None
        base = await _wiki_base(installation_id)
        for pg in out["pages"]:
            pg["url"] = f"{base}/pages/viewpage.action?pageId={pg['pageId']}" if base else None
    except ConfluenceUnavailable as err:
        out["error"] = str(err)
    except Exception as err:  # noqa: BLE001
        log.exception("confluence settings")
        out["error"] = ("Confluence could not be read just now. Open any Confluence page once so "
                        "TestNinja gets a fresh token, then try again.")
    return out


async def _wiki_base(installation_id: str) -> str | None:
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select site_url from installations where installation_id = %s",
            (installation_id,))).fetchone()
    return f"{row[0].rstrip('/')}/wiki" if row and row[0] else None


@router.post("/forge/settings/confluence")
async def confluence_settings(ctx: Annotated[ForgeContext, Depends(forge_context)],
                              tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    await _remember(ctx, tokens)
    return await settings_view(ctx.installation_id)


class SaveConfluence(BaseModel):
    spaceKey: str | None = Field(default=None, max_length=255)
    reportEpics: bool = True
    reportReleases: bool = False
    readLinkedPages: bool = True
    checkAddress: str | None = Field(default=None, max_length=500)


@router.post("/forge/settings/confluence/save")
async def confluence_save(body: SaveConfluence,
                          ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    address = (body.checkAddress or "").strip() or None
    if address and not address.startswith(("https://", "http://")):
        raise HTTPException(400, {"error": "The address must start with https://"})
    space_id = None
    if body.spaceKey:
        cf = await _cf(ctx.installation_id)
        space = await cf.space(body.spaceKey)
        if not space:
            raise HTTPException(400, {"error": f"No Confluence space with key {body.spaceKey}."})
        space_id = space["id"]
    async with db.pool.connection() as conn:
        prev = await (await conn.execute(
            "select confluence_space_id from installations where installation_id = %s",
            (ctx.installation_id,))).fetchone()
        moved = prev and prev[0] != space_id
        await conn.execute(
            """update installations set confluence_space_id = %s, confluence_space_key = %s,
                      report_epics = %s, report_releases = %s, read_linked_pages = %s,
                      check_address = %s,
                      reports_parent_id = case when %s then null else reports_parent_id end
               where installation_id = %s""",
            (space_id, body.spaceKey if space_id else None, body.reportEpics,
             body.reportReleases, body.readLinkedPages, address, bool(moved),
             ctx.installation_id))
    return await settings_view(ctx.installation_id)


def guide_template(app_hint: str | None) -> dict:
    from .report_pages import bullets, h, p, panel, t
    return {"type": "doc", "version": 1, "content": [
        panel("info", p(t("TestNinja reads this page before every test run. Write what a new "
                          "tester would need to know about the app. Never put passwords here: "
                          "test accounts are kept in TestNinja's settings in Jira."))),
        h("The app"),
        p(t(f"Where it runs for testing: {app_hint}" if app_hint else
            "Where it runs for testing (staging address, preview addresses):")),
        h("Signing in"),
        bullets([[t("Which test account to use for which role, and how sign-in works (single "
                    "sign-on button, magic link, a second step to skip).")]]),
        h("Test data"),
        bullets([[t("Data that already exists and can be used (a project called Demo, a "
                    "customer with a past order).")],
                 [t("Data testers may create, and how to name it so it can be cleaned up.")]]),
        h("Leave alone"),
        bullets([[t("Actions that must not be taken on the test environment: payments, "
                    "emails to real people, deleting shared data.")]]),
        h("Good to know"),
        bullets([[t("Slow pages, feature flags, banners or pop-ups that appear on first "
                    "visit.")]])]}


@router.post("/forge/settings/confluence/guide/create")
async def guide_create(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    from .report_pages import ensure_parent, page_settings
    s = await page_settings(ctx.installation_id)
    if not s["spaceId"]:
        raise HTTPException(400, {"error": "Choose a Confluence space first."})
    cf = await _cf(ctx.installation_id)
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select check_address from installations where installation_id = %s",
            (ctx.installation_id,))).fetchone()
    existing = await cf.find_page(s["spaceId"], GUIDE_TITLE)
    if existing:
        page_id = existing["id"]
    else:
        parent = await ensure_parent(cf, ctx.installation_id, s)
        page_id = (await cf.create_page(s["spaceId"], GUIDE_TITLE,
                                        guide_template(row[0] if row else None), parent))["id"]
    async with db.pool.connection() as conn:
        await conn.execute("update installations set guide_page_id = %s where installation_id = %s",
                           (page_id, ctx.installation_id))
    return await settings_view(ctx.installation_id)


class GuidePick(BaseModel):
    pageId: str | None = Field(default=None, max_length=30)


@router.post("/forge/settings/confluence/guide/set")
async def guide_set(body: GuidePick, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    if body.pageId:
        cf = await _cf(ctx.installation_id)
        if not await cf.page(body.pageId, body=False):
            raise HTTPException(400, {"error": "TestNinja cannot open that page."})
    async with db.pool.connection() as conn:
        await conn.execute("update installations set guide_page_id = %s where installation_id = %s",
                           (body.pageId or None, ctx.installation_id))
    return await settings_view(ctx.installation_id)


class PageSearch(BaseModel):
    query: str = Field(default="", max_length=100)


@router.post("/forge/settings/confluence/pages")
async def page_search(body: PageSearch,
                      ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    cf = await _cf(ctx.installation_id)
    return {"pages": await cf.search_pages(body.query)}


class RefreshReport(BaseModel):
    issueKey: str


@router.post("/forge/settings/confluence/refresh")
async def refresh_reports(body: RefreshReport,
                          ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Write (or create) the report pages a work item belongs on, now."""
    from .report_pages import groups_for, write_report
    done = []
    for g in await groups_for(ctx.installation_id, body.issueKey):
        res = await write_report(ctx.installation_id, g)
        if res:
            done.append({**g, **res})
    return {"pages": done}


# ---------------------------------------------------------------- page status (byline)

def keys_in(adf) -> list[str]:
    """Work item keys a page links to, mentions in a Jira macro, or names in its text."""
    found: list[str] = []

    def add(k):
        if k and k not in found:
            found.append(k)

    def walk(n):
        if isinstance(n, list):
            for x in n:
                walk(x)
            return
        if not isinstance(n, dict):
            return
        attrs = n.get("attrs") or {}
        for url in (attrs.get("url"), attrs.get("href")):
            if url:
                for k in KEY.findall(url):
                    add(k)
        for mark in n.get("marks") or []:
            href = (mark.get("attrs") or {}).get("href") or ""
            for k in KEY.findall(href):
                add(k)
        if n.get("type") in ("extension", "inlineExtension") and attrs.get("extensionKey") == "jira":
            params = ((attrs.get("parameters") or {}).get("macroParams") or {})
            k = (params.get("key") or {}).get("value")
            if k:
                add(k)
        walk(n.get("content"))

    walk(adf)
    return found


async def statuses(installation_id: str, keys: list[str]) -> list[dict]:
    from . import workitems
    from .summary import status_line
    out = []
    async with db.pool.connection() as conn:
        for key in keys[:60]:
            state = await workitems.compute(conn, installation_id, key)
            row = await (await conn.execute(
                """select id, state, summary, ticket_summary, created_at from runs
                   where installation_id = %s and issue_key = %s and purpose = 'test'
                   order by created_at desc limit 1""", (installation_id, key))).fetchone()
            line, title, at, summary = None, None, None, None
            if row:
                res = [{"status": s} for (s,) in await (await conn.execute(
                    "select status from criterion_results where run_id = %s",
                    (row[0],))).fetchall()]
                line, summary, title, at = (status_line(res, row[1]), row[2], row[3],
                                            row[4].isoformat())
            out.append({"key": key, "title": title, "status": state["status"],
                        "approval": state["approval"], "failed": state["failed"],
                        "passed": state["passed"], "total": state["total"],
                        "statusLine": line, "summary": summary, "testedAt": at})
    return out


class PageRef(BaseModel):
    pageId: str = Field(max_length=30)


@router.post("/forge/confluence/page-status")
async def page_status(body: PageRef, ctx: Annotated[ForgeContext, Depends(forge_context)],
                      tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Test results of the work items on a page, and the byline text for it."""
    await _remember(ctx, tokens)
    from .report_pages import BYLINE_PROPERTY, groups_for, jira_for, members  # noqa: F401
    cf = await _cf(ctx.installation_id)
    page = await cf.page(body.pageId)
    if not page:
        raise HTTPException(404, {"error": "Page not found"})
    report = None
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select kind, ref, title from report_pages where installation_id = %s
               and page_id = %s""", (ctx.installation_id, body.pageId))).fetchone()
    if row:
        found = await jira_for(ctx.installation_id)
        keys = [i["key"] for i in await members(found[0], {"kind": row[0], "ref": row[1]},
                                                ctx.installation_id)] if found else []
        report = {"kind": row[0], "ref": row[1]}
    else:
        keys = keys_in(page["adf"])
    items = await statuses(ctx.installation_id, keys)
    tested = [i for i in items if i["status"] != "Not tested"]
    passed = sum(1 for i in items if i["status"] == "Passed")
    title = (f"{passed} of {len(items)} passed" if tested else
             f"{len(items)} not tested" if items else "TestNinja")
    try:
        await cf.set_property(body.pageId, BYLINE_PROPERTY,
                              {"title": title, "tooltip": "TestNinja: test results of the work "
                                                          "items on this page"})
    except Exception:  # noqa: BLE001
        log.info("byline property", exc_info=True)
    site = (ctx.site_url or "").rstrip("/")
    return {"page": {"id": page["id"], "title": page["title"]}, "report": report,
            "items": items, "byline": title, "site": site}


# ---------------------------------------------------------------- the results macro

class MacroRequest(BaseModel):
    # "link": a TestNinja link pasted into the page (the macro's autoConvert), turned into the
    # work item it is about.
    mode: Literal["issue", "epic", "release", "jql", "link"] = "issue"
    value: str = Field(default="", max_length=2000)


SHARE_LINK = re.compile(r"/share/([A-Za-z0-9_-]{16,})")
WATCH_LINK = re.compile(r"/watch/([0-9a-f-]{36})")


async def item_of_link(installation_id: str, link: str) -> str | None:
    """The work item a pasted TestNinja link is about: a share link or a recording link of a
    run on this site. Links from other sites, or revoked and expired share links, give None."""
    from .sharing import _hash
    async with db.pool.connection() as conn:
        m = SHARE_LINK.search(link)
        if m:
            row = await (await conn.execute(
                """select issue_key from share_links where token_hash = %s
                   and installation_id = %s and revoked_at is null and expires_at > now()""",
                (_hash(m.group(1)), installation_id))).fetchone()
            return row[0] if row else None
        m = WATCH_LINK.search(link)
        if m:
            row = await (await conn.execute(
                "select issue_key from runs where id = %s and installation_id = %s",
                (m.group(1), installation_id))).fetchone()
            return row[0] if row else None
    return None


@router.post("/forge/confluence/macro")
async def macro_data(body: MacroRequest, ctx: Annotated[ForgeContext, Depends(forge_context)],
                     tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    await _remember(ctx, tokens)
    from .report_pages import jira_for
    from .runs import load_run
    value = body.value.strip()
    if not value:
        return {"items": [], "configured": False}
    found = await jira_for(ctx.installation_id)
    if not found:
        raise HTTPException(409, {"error": "TestNinja is not connected to Jira on this site yet."})
    jira, site = found
    if body.mode == "link":
        key = await item_of_link(ctx.installation_id, value)
        if not key:
            return {"items": [], "configured": True, "site": site, "run": None,
                    "linkProblem": "This TestNinja link is from another site, or it expired or "
                                   "was revoked. Edit the macro to pick work items instead."}
        body = MacroRequest(mode="issue", value=key)
        value = key
    names: dict[str, str] = {}
    if body.mode == "issue":
        keys = [k for k in re.split(r"[\s,]+", value.upper()) if BARE_KEY.fullmatch(k)][:20]
    else:
        jql = {"epic": f"parent = {value.upper()} ORDER BY rank",
               "release": f'fixVersion = "{value.replace(chr(34), "")}" ORDER BY rank',
               "jql": value}[body.mode]
        try:
            found_items = await jira.search(jql, fields="summary", limit=100)
            keys = [i["key"] for i in found_items]
            names = {i["key"]: (i.get("fields") or {}).get("summary") for i in found_items}
        except HTTPException as err:
            detail = err.detail if isinstance(err.detail, dict) else {}
            raise HTTPException(400, {"error": "Jira could not run that search: "
                                               + str(detail.get("detail") or "")[:200]}) from err
    items = await statuses(ctx.installation_id, keys)
    for it in items:  # work items with no run yet still show their Jira title
        if not it.get("title") and names.get(it["key"]):
            it["title"] = names[it["key"]]
    detail = None
    if body.mode == "issue" and len(keys) == 1:
        async with db.pool.connection() as conn:
            row = await (await conn.execute(
                """select id from runs where installation_id = %s and issue_key = %s
                   and purpose = 'test' order by created_at desc limit 1""",
                (ctx.installation_id, keys[0]))).fetchone()
            if row:
                detail = await load_run(conn, str(row[0]), ctx.installation_id)
    return {"items": items, "run": detail, "site": site, "configured": True}


# ---------------------------------------------------------------- checking a sentence

class SpotCheck(BaseModel):
    pageId: str = Field(max_length=30)
    text: str = Field(min_length=3, max_length=1000)
    previewUrl: str | None = Field(default=None, max_length=1000)
    testAccountId: str | None = None
    screen: Literal["desktop", "tablet", "phone"] = "desktop"


@router.post("/forge/confluence/check/options")
async def check_options(ctx: Annotated[ForgeContext, Depends(forge_context)],
                        tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Where a sentence can be checked: the default address, recent ones, test accounts."""
    await _remember(ctx, tokens)
    from .accounts import list_accounts
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select check_address from installations where installation_id = %s",
            (ctx.installation_id,))).fetchone()
        recent = [r[0] for r in await (await conn.execute(
            """select preview_url from runs where installation_id = %s
               group by preview_url order by max(created_at) desc limit 5""",
            (ctx.installation_id,))).fetchall()]
    default = row[0] if row and row[0] else None
    accounts = [{"id": a["id"], "label": a["label"], "isDefault": a["isDefault"]}
                for a in await list_accounts(ctx.installation_id)]
    return {"default": default, "recent": [u for u in recent if u != default],
            "accounts": accounts}


@router.post("/forge/confluence/check")
async def spot_check(body: SpotCheck, ctx: Annotated[ForgeContext, Depends(forge_context)],
                     tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Check one sentence from a page on the team's app, as a test with one criterion."""
    await _remember(ctx, tokens)
    from .accounts import default_account_id
    from .confluence import adf_text
    from .runs import insert_and_launch, load_run
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select check_address from installations where installation_id = %s",
            (ctx.installation_id,))).fetchone()
    url = (body.previewUrl or (row[0] if row else None) or "").strip()
    if not url.startswith(("https://", "http://")):
        raise HTTPException(400, {"error": "Give the address of the app to check, such as your "
                                           "staging site."})
    title, excerpt = None, None
    try:
        cf = await Confluence.for_installation(ctx.installation_id)
        page = await cf.page(body.pageId)
        if page:
            title = page["title"]
            text = adf_text(page["adf"], 30000) if page.get("adf") else ""
            at = text.find(body.text[:60])
            start = max(0, at - 1200) if at >= 0 else 0
            excerpt = text[start:start + 3000]
    except Exception:  # noqa: BLE001  (the check works without the page's context)
        log.info("page context for a check", exc_info=True)
    ticket = {"id": None, "summary": f"Check from the Confluence page \"{title}\"" if title
              else "Check from a Confluence page",
              "context": (f"The sentence comes from the Confluence page \"{title}\". Nearby "
                          f"text on the page:\n{excerpt}") if excerpt else None}
    async with db.pool.connection() as conn:
        if body.testAccountId == "none":
            account = None
        elif body.testAccountId:
            ok = await (await conn.execute(
                "select 1 from test_accounts where id = %s and installation_id = %s",
                (body.testAccountId, ctx.installation_id))).fetchone()
            account = body.testAccountId if ok else None
        else:
            account = await default_account_id(conn, ctx.installation_id)
        run_id = await insert_and_launch(
            conn, installation_id=ctx.installation_id, issue_key=f"page:{body.pageId}",
            ticket=ticket, preview=url, criteria=[" ".join(body.text.split())],
            trigger="confluence", triggered_by=ctx.account_id, viewport=body.screen,
            account_id=account, purpose="spot", screens=[body.screen])
        await conn.execute("update runs set page_id = %s, page_title = %s where id = %s",
                           (body.pageId, title, run_id))
        return {"run": await load_run(conn, run_id, ctx.installation_id)}


class RunRef(BaseModel):
    runId: str


@router.post("/forge/confluence/check/get")
async def spot_check_get(body: RunRef,
                         ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .runs import load_run
    async with db.pool.connection() as conn:
        run = await load_run(conn, body.runId, ctx.installation_id)
    if not run:
        raise HTTPException(404, {"error": "Run not found"})
    return {"run": run}


class PageChecks(BaseModel):
    pageId: str = Field(max_length=30)


@router.post("/forge/confluence/check/list")
async def spot_checks_on_page(body: PageChecks,
                              ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Earlier checks of sentences on this page, newest first."""
    from .summary import status_line
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select r.id, r.state, r.preview_url, r.created_at, c.criterion, c.status
               from runs r join criterion_results c on c.run_id = r.id
               where r.installation_id = %s and r.page_id = %s and r.purpose = 'spot'
               order by r.created_at desc limit 10""",
            (ctx.installation_id, body.pageId))).fetchall()
    return {"checks": [{"runId": str(i), "state": st, "address": u, "at": at.isoformat(),
                        "text": crit, "status": cs,
                        "statusLine": status_line([{"status": cs}], st)}
                       for i, st, u, at, crit, cs in rows]}
