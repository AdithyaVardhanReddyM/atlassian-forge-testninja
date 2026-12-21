"""Spec pages that no longer match the app.

A work item's linked Confluence pages describe how the product should behave. When a pull
request that TestNinja tested is merged, the app now behaves as that run saw it, and a sentence
in a spec page may describe the old behaviour. TestNinja reads each linked page against the
run's results (what each check expected and what the tester saw, and which failures were
intended changes), and for every sentence the app now clearly contradicts it leaves an inline
comment on that sentence: what the app does now, the pull request, and the recording.

People can also ask for it from the panel ("Check linked spec pages") and from a sentence check
in Confluence ("Comment on this sentence"). Each sentence is commented on once per page.
"""

from __future__ import annotations

import html
import json
import logging
import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .confluence import Confluence, ConfluenceUnavailable, adf_text
from .forge_auth import ForgeContext, forge_context

log = logging.getLogger("testninja.specdrift")
router = APIRouter()

MAX_PAGES = 3
MAX_FINDINGS = 4

PROMPT = """\
You compare a product spec page with what the app actually does now. A change to the app was
tested and merged; the test results below show how the app behaves after it.

Spec page "{title}":
---
{page}
---

Work item {key}: {summary}
Test results after the change (criterion, result, what the tester expected, what it saw):
{results}

Find sentences in the spec page that the app now clearly contradicts, judging only from these
test results. A sentence qualifies only when a result shows the app doing something different
from what the sentence says (a different label, rule, limit, order, default or outcome). Do not
flag sentences the results say nothing about, sentences that are merely incomplete, or wording
differences that mean the same.

Quote each sentence exactly as it appears in the page, character for character, without
markdown. At most {limit}.

Answer JSON only:
{{"findings": [{{"sentence": "exact sentence from the page",
                "nowDoes": "what the app does instead, one short plain sentence",
                "criterion": 2}}]}}
An empty list when nothing qualifies: {{"findings": []}}"""


def _text_nodes(adf) -> list[str]:
    out: list[str] = []

    def walk(n):
        if isinstance(n, list):
            for x in n:
                walk(x)
        elif isinstance(n, dict):
            if n.get("type") == "text":
                out.append(n.get("text") or "")
            walk(n.get("content"))
    walk(adf)
    return out


def selection(adf, quote: str) -> tuple[str, int] | None:
    """The text to anchor an inline comment on, and how often it occurs in the page. Confluence
    anchors a selection inside the page's text, so it must be found word for word; a quote that
    spans formatting is cut to its longest plain part."""
    quote = re.sub(r"\s+", " ", (quote or "").strip().strip('"“”'))
    if len(quote) < 8:
        return None
    nodes = _text_nodes(adf)
    whole = "\n".join(nodes)
    if any(quote in n for n in nodes):
        return quote, whole.count(quote)
    best = max((n.strip() for n in nodes if len(n.strip()) >= 20 and n.strip() in quote),
               key=len, default=None)
    if best:
        return best, whole.count(best)
    return None


async def _results(conn, run_id: str) -> tuple[dict | None, list[dict]]:
    cur = await conn.execute(
        """select r.installation_id, r.issue_key, r.ticket_summary, r.pull_request_id,
                  r.pull_request, r.repository, r.host
           from runs r where r.id = %s""", (run_id,))
    row = await cur.fetchone()
    if not row:
        return None, []
    run = dict(zip([c.name for c in cur.description], row))
    cur = await conn.execute(
        """select c.position, c.criterion, c.status, c.expected, c.observed, c.blocker,
                  f.category
           from criterion_results c
           left join failure_analyses f on f.run_id = c.run_id and f.position = c.position
           where c.run_id = %s and c.status in ('passed', 'failed', 'overridden')
           order by c.position""", (run_id,))
    cols = [c.name for c in cur.description]
    return run, [dict(zip(cols, r)) for r in await cur.fetchall()]


def _comment_storage(f: dict, source: str | None, watch: str | None) -> str:
    e = html.escape
    now = (f.get("nowDoes") or "").strip().rstrip(".")
    rec = f' <a href="{e(watch)}">Watch the recording</a>.' if watch else ""
    return (f"<p>This no longer matches the app. <strong>Now:</strong> {e(now)}."
            f"{(' ' + source + '.') if source else ''}{rec} Update this line?</p>")


def _source(run: dict, pr_url: str | None) -> str:
    """"Changed by KAN-3 (pull request #12)", as HTML."""
    e = html.escape
    pr = ""
    if run.get("pull_request"):
        label = f"pull request #{e(str(run['pull_request']))}"
        pr = f' (<a href="{e(pr_url)}">{label}</a>)' if pr_url else f" ({label})"
    return f"Changed by {e(run['issue_key'])}{pr}"


async def check_run(run_id: str, *, comment: bool = True) -> list[dict]:
    """Compare the run's work item's linked spec pages with the run. Returns new findings."""
    from .guidance import linked_pages
    from .impact import json_completion
    async with db.pool.connection() as conn:
        run, results = await _results(conn, run_id)
    if not run or not results:
        return []
    installation_id, key = run["installation_id"], run["issue_key"]
    page_ids = (await linked_pages(installation_id, key))[:MAX_PAGES]
    if not page_ids:
        return []
    try:
        cf = await Confluence.for_installation(installation_id)
    except ConfluenceUnavailable as err:
        log.info("spec check of %s: %s", key, err)
        return []
    from .media import watch_url
    watch = watch_url(run_id)
    pr_url = None
    if run.get("pull_request_id"):
        from .pullrequests import load_pr, pr_url as url_of
        async with db.pool.connection() as conn:
            pr = await load_pr(conn, str(run["pull_request_id"]))
        pr_url = url_of(pr) if pr else None
    lines = "\n".join(
        f"{r['position']}. {r['criterion']} | {r['status']}"
        + (" (intended change)" if r.get("category") == "intended_change" else "")
        + f" | expected: {(r.get('expected') or '')[:200]} | saw: {(r.get('observed') or '')[:300]}"
        for r in results)
    found: list[dict] = []
    for pid in page_ids:
        page = await cf.page(pid)
        if not page or not page.get("adf"):
            continue
        text = adf_text(page["adf"], 9000)
        try:
            answer = await json_completion(PROMPT.format(
                title=page["title"], page=text, key=key, summary=run.get("ticket_summary") or "",
                results=lines, limit=MAX_FINDINGS), max_tokens=4000,
                site=installation_id)
        except Exception as err:  # noqa: BLE001
            log.warning("spec check of page %s failed: %s", pid, err)
            continue
        for item in (answer.get("findings") or [])[:MAX_FINDINGS]:
            if not isinstance(item, dict) or not item.get("nowDoes"):
                continue
            sel = selection(page["adf"], str(item.get("sentence") or ""))
            if not sel:
                continue
            sentence, count = sel
            position = item.get("criterion") if isinstance(item.get("criterion"), int) else None
            async with db.pool.connection() as conn:
                row = await (await conn.execute(
                    """insert into spec_findings (installation_id, issue_key, page_id,
                                                  page_title, page_url, sentence, now_does,
                                                  run_id, pull_request_id, position)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                       on conflict do nothing returning id""",
                    (installation_id, key, pid, page["title"], page.get("url"), sentence,
                     str(item["nowDoes"])[:400], run_id, run.get("pull_request_id"),
                     position))).fetchone()
            if not row:
                continue                                   # commented on before
            f = {"id": str(row[0]), "pageId": pid, "pageTitle": page["title"],
                 "pageUrl": page.get("url"), "sentence": sentence,
                 "nowDoes": str(item["nowDoes"])[:400], "count": max(count, 1)}
            if comment:
                await post_inline(cf, f, _source(run, pr_url), watch)
            found.append(f)
    return found


async def post_inline(cf: Confluence, f: dict, source: str | None, watch: str | None) -> None:
    body = {"pageId": f["pageId"],
            "body": {"representation": "storage",
                     "value": _comment_storage(f, source, watch)},
            "inlineCommentProperties": {"textSelection": f["sentence"],
                                        "textSelectionMatchCount": f["count"],
                                        "textSelectionMatchIndex": 0}}
    comment_id = url = error = None
    try:
        r = await cf.request("POST", "/wiki/api/v2/inline-comments", json=body)
        if r.status_code >= 400:
            error = f"Confluence answered {r.status_code}: {r.text[:200]}"
        else:
            data = r.json()
            comment_id = data.get("id")
            links = data.get("_links") or {}
            url = (links.get("base") or "") + (links.get("webui") or "") or None
    except Exception as err:  # noqa: BLE001
        error = str(err)[:300]
    if error:
        log.warning("inline comment on page %s: %s", f["pageId"], error)
    async with db.pool.connection() as conn:
        await conn.execute(
            """update spec_findings set comment_id = %s, comment_url = %s, comment_error = %s
               where id = %s""", (comment_id, url, error, f["id"]))
    f.update(commentId=comment_id, commentUrl=url, commentError=error)


async def on_merged(pr: dict) -> None:
    """A tested pull request merged: check its work item's spec pages against its last run."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select id from runs where pull_request_id = %s and purpose = 'test'
                 and state = 'finished' and commit_sha = %s
               order by created_at desc limit 1""",
            (pr["id"], pr.get("head_commit") or ""))).fetchone()
    if row:
        try:
            await check_run(str(row[0]))
        except Exception:  # noqa: BLE001
            log.exception("spec check after merging %s", pr["id"])


async def for_issue(conn, installation_id: str, issue_key: str) -> list[dict]:
    cur = await conn.execute(
        """select id, page_id, page_title, page_url, sentence, now_does, comment_url,
                  comment_error, state, created_at, position
           from spec_findings where installation_id = %s and issue_key = %s
           order by created_at desc limit 20""", (installation_id, issue_key))
    return [{"id": str(i), "pageId": p, "pageTitle": t, "pageUrl": u, "sentence": s,
             "nowDoes": n, "commentUrl": cu, "commentError": ce, "state": st,
             "createdAt": at.isoformat(), "position": pos}
            for i, p, t, u, s, n, cu, ce, st, at, pos in await cur.fetchall()]


class CheckRequest(BaseModel):
    runId: str = Field(max_length=40)


@router.post("/forge/jira/spec/check")
async def check_now(body: CheckRequest, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """"Check linked spec pages" in the panel: runs in the background; the panel reloads."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select 1 from runs where id = %s and installation_id = %s",
            (body.runId, ctx.installation_id))).fetchone()
    if not row:
        raise HTTPException(404, {"error": "That run no longer exists."})
    from .guidance import linked_pages
    async with db.pool.connection() as conn:
        key = (await (await conn.execute("select issue_key from runs where id = %s",
                                         (body.runId,))).fetchone())[0]
    if not await linked_pages(ctx.installation_id, key):
        raise HTTPException(400, {"error": "This work item links no Confluence pages. Link the "
                                           "spec page under Confluence pages, then check again."})
    from .pullrequests import in_background
    in_background(check_run(body.runId))
    return {"started": True}


class Dismiss(BaseModel):
    id: str = Field(max_length=40)


@router.post("/forge/jira/spec/dismiss")
async def dismiss(body: Dismiss, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        await conn.execute(
            "update spec_findings set state = 'dismissed' where id = %s and installation_id = %s",
            (body.id, ctx.installation_id))
    return {"ok": True}


class SentenceComment(BaseModel):
    pageId: str = Field(max_length=40)
    sentence: str = Field(min_length=8, max_length=1000)
    runId: str = Field(max_length=40)


@router.post("/forge/confluence/check/comment")
async def comment_on_sentence(body: SentenceComment,
                              ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """From "Check on the app" in Confluence: the sentence failed; comment on it in place."""
    async with db.pool.connection() as conn:
        run, results = await _results(conn, body.runId)
    if not run or run["installation_id"] != ctx.installation_id:
        raise HTTPException(404, {"error": "That check no longer exists."})
    bad = next((r for r in results if r["status"] == "failed"), None)
    if not bad:
        raise HTTPException(409, {"error": "The app matched this sentence; nothing to comment."})
    try:
        cf = await Confluence.for_installation(ctx.installation_id)
    except ConfluenceUnavailable as err:
        raise HTTPException(409, {"error": str(err)}) from err
    page = await cf.page(body.pageId)
    if not page or not page.get("adf"):
        raise HTTPException(404, {"error": "TestNinja can't read this page."})
    sel = selection(page["adf"], body.sentence)
    if not sel:
        raise HTTPException(409, {"error": "That text spans formatting, so Confluence can't "
                                           "anchor a comment on it. Select plain text."})
    observed = re.sub(r"\*\*|`", "", bad.get("observed") or "the app behaves differently")
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """insert into spec_findings (installation_id, issue_key, page_id, page_title,
                                          page_url, sentence, now_does, run_id)
               values (%s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (installation_id, page_id, md5(sentence)) do update
                 set now_does = excluded.now_does, run_id = excluded.run_id
               returning id""",
            (ctx.installation_id, run["issue_key"], body.pageId, page["title"], page.get("url"),
             sel[0], observed[:400], body.runId))).fetchone()
    from .media import watch_url
    f = {"id": str(row[0]), "pageId": body.pageId, "sentence": sel[0], "nowDoes": observed[:400],
         "count": max(sel[1], 1)}
    await post_inline(cf, f, "Found by a check on the app with TestNinja", watch_url(body.runId))
    if f.get("commentError"):
        raise HTTPException(502, {"error": "Confluence did not take the comment: "
                                           + f["commentError"][:200]})
    return {"ok": True, "commentUrl": f.get("commentUrl")}
