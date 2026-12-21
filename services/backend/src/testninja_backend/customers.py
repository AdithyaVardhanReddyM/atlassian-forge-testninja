"""Customer reports from Jira Service Management: support, development and testing in one loop.

On a service request ("Search doesn't find Milk"), the TestNinja panel:

1. Plan:       reads the customer's words and proposes the steps they took and what should
               happen, as checks (editable).
2. Reproduce:  runs those checks on the live app (the site's live address, else the staging
               address) in a real browser, as a reproduction run (purpose "repro", kept out of
               the team's pass rates). A failed check means the problem is reproduced, with the
               recording of it; TestNinja adds an internal note to the request saying so.
               When nothing fails, it drafts a reply asking the customer for more detail.
3. File the bug: creates the bug in a software project, written for developers: the
               customer's steps, what should happen and what happens, the recording and a
               screenshot, linked to the request, with the checks as its acceptance criteria. So
               when a developer opens a pull request for it, TestNinja tests the fix against
               exactly what the customer needed.
4. Fixed:      when that pull request merges after TestNinja tested its commit (and it was
               approved), TestNinja adds an internal note to the request: what was fixed, the
               pull request, "3 of 3 passed" with the recording, who approved it; and drafts the
               reply to the customer.
5. Reply:      the agent reads, edits and sends the reply from the panel. It is posted as the
               agent, as a public comment the customer sees in the portal and by email.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens

log = logging.getLogger("testninja.customers")
router = APIRouter()

MAX_CHECKS = 5

PLAN = """\
A customer reported a problem with a web app through the service desk. Turn their words into a
reproduction a tester can run in a browser.

Request {key}: {summary}
What the customer wrote:
{body}

Answer JSON only:
{{"steps": ["what the customer did, one short step each, in order (2-6 steps)"],
 "criteria": ["what should happen, one plain sentence each, that the customer's problem breaks
              (1-{n}); a tester checks each on the app"],
 "summary": "a bug title for developers, under 12 words, naming the screen and the problem"}}

Write the criteria as the correct behaviour ("Searching for 'milk' lists the task 'Milk'"),
not as the problem, so a failed check means the problem is reproduced."""

REPLY_FIXED = """\
Write the reply a support agent sends to a customer whose reported problem is now fixed. Plain,
warm, short (3-4 sentences), no internal details (no pull requests, no tools, no names of
developers). Say what was wrong in the customer's own terms, that it is fixed and was tested,
and when they will see it: "{when}". Sign off as "The support team".

Customer's request: {summary}
What they wrote: {body}
What was fixed: {fixed}

Answer JSON only: {{"reply": "..."}}"""

def signed(reply) -> str | None:
    """The model's reply with the sign-off on its own line (it often runs it into the last
    sentence: "...next release. The support team")."""
    text = str(reply or "").strip()
    if not text:
        return None
    return re.sub(r"[ \t]*\n*[ \t]*(?:[-–—][ \t]*)?(The support team)\.?\s*$", r"\n\n\1", text)


REPLY_MORE = """\
Write the reply a support agent sends to a customer when the team tried their steps and could
not reproduce the problem. Plain, polite, short (3-4 sentences). Say what was tried, and ask
for the one or two details that would help most (for example the exact text they searched
for, the page address, the browser, or a screenshot). Sign off as "The support team".

Customer's request: {summary}
What they wrote: {body}
What we tried: {tried}
What happened when we tried: {seen}

Answer JSON only: {{"reply": "..."}}"""


# ---------------------------------------------------------------- reading

def present(row: dict | None) -> dict | None:
    if not row:
        return None
    return {"id": str(row["id"]), "state": row["state"], "criteria": row["criteria"] or [],
            "steps": row["steps"] or [], "address": row["address"],
            "runId": str(row["run_id"]) if row.get("run_id") else None,
            "bugKey": row["bug_key"], "fix": row["fix"], "replyDraft": row["reply_draft"],
            "replyKind": row["reply_kind"], "noted": bool(row.get("note_comment_id")),
            "repliedAt": row["replied_at"].isoformat() if row.get("replied_at") else None,
            "repliedBy": row.get("replied_by"),
            "updatedAt": row["updated_at"].isoformat() if row.get("updated_at") else None}


async def _row(conn, installation_id: str, request_key: str) -> dict | None:
    cur = await conn.execute(
        "select * from customer_reports where installation_id = %s and request_key = %s",
        (installation_id, request_key))
    row = await cur.fetchone()
    return dict(zip([c.name for c in cur.description], row)) if row else None


async def addresses(conn, installation_id: str) -> dict:
    row = await (await conn.execute(
        "select live_address, check_address, bug_project from installations "
        "where installation_id = %s", (installation_id,))).fetchone()
    return {"live": row[0] if row else None, "staging": row[1] if row else None,
            "bugProject": row[2] if row else None}


def address_in(ticket: dict) -> str | None:
    """A web address the customer wrote in the request (the page where it went wrong)."""
    m = re.search(r"https?://[^\s<>()\"']+", f"{ticket.get('previewUrl') or ''} "
                  f"{ticket.get('context') or ''}")
    return m.group(0).rstrip(".,)") if m else None


async def for_issue(conn, installation_id: str, request_key: str, ticket: dict) -> dict:
    """The panel's view of a service request: the report so far, or where it would start."""
    report = present(await _row(conn, installation_id, request_key))
    where = await addresses(conn, installation_id)
    return {"report": report,
            # Where the customer says it happened, else where customers use the app.
            "defaultAddress": address_in(ticket) or where["live"] or where["staging"],
            "bugProject": where["bugProject"]}


async def request_for_bug(conn, installation_id: str, bug_key: str) -> dict | None:
    """On a bug TestNinja filed from a customer request: which request, and where it stands."""
    row = await (await conn.execute(
        """select request_key, state, replied_at from customer_reports
           where installation_id = %s and bug_key = %s""",
        (installation_id, bug_key))).fetchone()
    return {"requestKey": row[0], "state": row[1],
            "repliedAt": row[2].isoformat() if row[2] else None} if row else None


def _body_text(ticket: dict) -> str:
    return (ticket.get("context") or "") + ("\n" + "\n".join(
        f"- {c}" for c in ticket.get("criteria") or []) if ticket.get("criteria") else "")


# ---------------------------------------------------------------- comments on the request

def _t(text: str, *marks: str, href: str | None = None) -> dict:
    node: dict = {"type": "text", "text": text}
    m = [{"type": k} for k in marks]
    if href:
        m.append({"type": "link", "attrs": {"href": href}})
    if m:
        node["marks"] = m
    return node


def _p(*content: dict) -> dict:
    return {"type": "paragraph", "content": [c for c in content if c]}


def _doc(*content: dict) -> dict:
    return {"type": "doc", "version": 1, "content": list(content)}


def _plain_doc(text: str) -> dict:
    return _doc(*[_p(_t(par.strip())) for par in re.split(r"\n\s*\n", text.strip())
                  if par.strip()])


async def comment(installation_id: str, key: str, body: dict, *, internal: bool,
                  token: str | None = None) -> str | None:
    """A comment on a service request: internal (agents only) or public (the customer sees it).
    As TestNinja unless a person's token is given."""
    from .reports import site
    cloud_id, app_token, _ = await site(installation_id)
    token = token or app_token
    if not cloud_id or not token:
        return None
    url = f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3/issue/{key}/comment"
    payload = {"body": body, "properties": [
        {"key": "sd.public.comment", "value": {"internal": internal}}]}
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(url, json=payload, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/json"})
    if r.status_code >= 400:
        log.warning("comment on %s refused: %s %s", key, r.status_code, r.text[:300])
        if r.status_code in (401, 403):
            raise HTTPException(403, {"error": "Jira did not let this comment through. Only "
                                               "agents of this service space can reply."})
        return None
    return r.json().get("id")


async def _save(conn, installation_id: str, key: str, **fields) -> dict:
    cols = ", ".join(f"{k} = %s" for k in fields)
    vals = [json.dumps(v) if k in ("criteria", "steps", "fix") else v for k, v in fields.items()]
    cur = await conn.execute(
        f"""update customer_reports set {cols}, updated_at = now()
            where installation_id = %s and request_key = %s returning *""",
        (*vals, installation_id, key))
    row = await cur.fetchone()
    return dict(zip([c.name for c in cur.description], row))


# ---------------------------------------------------------------- 1. plan

class KeyRef(BaseModel):
    issueKey: str = Field(max_length=40)


@router.post("/forge/jira/customer/plan")
async def plan(body: KeyRef, ctx: Annotated[ForgeContext, Depends(forge_context)],
               tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    from .impact import json_completion
    from .runs import read_ticket
    ticket = await read_ticket(ctx, tokens, body.issueKey)
    answer = await json_completion(PLAN.format(
        key=body.issueKey, summary=ticket.get("summary") or "",
        body=_body_text(ticket)[:3000] or "(no description)", n=MAX_CHECKS), max_tokens=3000,
        site=ctx.installation_id)
    steps = [str(s).strip() for s in answer.get("steps") or [] if str(s).strip()][:8]
    criteria = [str(c).strip() for c in answer.get("criteria") or [] if str(c).strip()]
    criteria = criteria[:MAX_CHECKS]
    if not criteria:
        raise HTTPException(502, {"error": "TestNinja could not turn this request into checks. "
                                           "Write what should happen yourself."})
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into customer_reports (installation_id, request_key, criteria, steps,
                                             created_by)
               values (%s, %s, %s, %s, %s)
               on conflict (installation_id, request_key) do update
                 set criteria = excluded.criteria, steps = excluded.steps, updated_at = now()
                 where customer_reports.state in ('new', 'not_reproduced', 'reproduced')""",
            (ctx.installation_id, body.issueKey, json.dumps(criteria), json.dumps(steps),
             ctx.account_id))
        report = await _row(conn, ctx.installation_id, body.issueKey)
    return {"report": present(report), "bugSummary": str(answer.get("summary") or "")[:120]}


# ---------------------------------------------------------------- 2. reproduce

class Reproduce(BaseModel):
    issueKey: str = Field(max_length=40)
    criteria: list[str] = Field(min_length=1, max_length=MAX_CHECKS)
    steps: list[str] = Field(default_factory=list, max_length=8)
    address: str = Field(max_length=500)
    testAccountId: str | None = None
    remember: bool = True


@router.post("/forge/jira/customer/reproduce")
async def reproduce(body: Reproduce, ctx: Annotated[ForgeContext, Depends(forge_context)],
                    tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    from .accounts import default_account_id
    from .runs import insert_and_launch, load_run, read_ticket
    address = body.address.strip()
    if not address.startswith(("https://", "http://")):
        raise HTTPException(400, {"error": "Give the address of the live app, starting with "
                                           "https://"})
    criteria = [re.sub(r"\s+", " ", c).strip() for c in body.criteria if c.strip()]
    steps = [s.strip() for s in body.steps if s.strip()]
    ticket = await read_ticket(ctx, tokens, body.issueKey)
    steering = ("A customer reported a problem through the service desk. Reproduce it: "
                + (("first do what they did: " + "; ".join(x.rstrip(". ") for x in steps)
                    + ". ") if steps else "")
                + "Then check each criterion exactly as written and report what the app does. "
                "A criterion fails when you see the customer's problem; describe what you saw "
                "in the customer's terms.")
    async with db.pool.connection() as conn:
        account = None if body.testAccountId == "none" else (
            body.testAccountId or await default_account_id(conn, ctx.installation_id))
        if body.remember:
            await conn.execute(
                """update installations set live_address = %s where installation_id = %s
                     and live_address is null""", (address, ctx.installation_id))
        run_id = await insert_and_launch(
            conn, installation_id=ctx.installation_id, issue_key=body.issueKey,
            ticket={"id": ticket.get("id"), "summary": ticket.get("summary"),
                    "context": f"Customer report.\n{_body_text(ticket)[:1800]}"},
            preview=address, criteria=criteria, trigger="reproduce",
            triggered_by=ctx.account_id, steering=steering, account_id=account,
            purpose="repro")
        await conn.execute(
            """insert into customer_reports (installation_id, request_key, criteria, steps,
                                             created_by)
               values (%s, %s, %s, %s, %s) on conflict (installation_id, request_key) do nothing""",
            (ctx.installation_id, body.issueKey, json.dumps(criteria), json.dumps(steps),
             ctx.account_id))
        report = await _save(conn, ctx.installation_id, body.issueKey, state="reproducing",
                             criteria=criteria, steps=steps, address=address, run_id=run_id,
                             reply_draft=None, reply_kind=None)
        run = await load_run(conn, run_id, ctx.installation_id)
    return {"report": present(report), "run": run}


async def after_run(run_id: str) -> None:
    """A reproduction finished: reproduced (a check failed) or not; note it on the request."""
    from .media import has_recording, watch_url
    from .runs import load_run
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select installation_id, issue_key, purpose, state from runs where id = %s",
            (run_id,))).fetchone()
        if not row or row[2] != "repro":
            return
        installation_id, key = row[0], row[1]
        report = await _row(conn, installation_id, key)
        if not report or str(report.get("run_id")) != str(run_id):
            return
        run = await load_run(conn, run_id, installation_id, with_links=False)
    failed = [r for r in run["results"] if r["status"] == "failed"]
    unclear = [r for r in run["results"] if r["status"] == "could_not_verify"]
    watch = watch_url(run_id) if has_recording(run) else None
    if row[3] != "finished":
        state, note = "new", None
    elif failed:
        state = "reproduced"
        r = failed[0]
        note = _doc(
            _p(_t("TestNinja reproduced this on ", "strong"), _t(run["previewUrl"] or "the app",
                                                                 "strong"), _t(".")),
            _p(_t("Should: ", "strong"), _t(r["criterion"])),
            _p(_t("Does: ", "strong"), _t(re.sub(r"\*\*|`", "", r.get("observed") or "")[:600])),
            _p(_t("Watch the recording", href=watch) if watch else _t(""),
               _t(". " if watch else ""), _t("File the bug for developers from the TestNinja "
                                             "panel on this request.")))
    else:
        state = "not_reproduced"
        seen = "; ".join(re.sub(r"\*\*|`", "", r.get("observed") or r.get("blocker") or "")[:200]
                         for r in run["results"])
        note = _doc(
            _p(_t("TestNinja could not reproduce this ", "strong"),
               _t(f"on {run['previewUrl']}: " + ("the app behaved as it should" if not unclear
                                                 else "some checks could not be verified")
                  + f". {seen[:500]}")),
            _p(_t("Watch the recording", href=watch) if watch else _t(""),
               _t(". " if watch else ""),
               _t("A reply asking the customer for more detail is drafted in the TestNinja "
                  "panel.")))
    draft, kind = None, None
    if state == "not_reproduced":
        from .impact import json_completion
        try:
            ticket = await _ticket(installation_id, key)
            answer = await json_completion(REPLY_MORE.format(
                summary=ticket.get("summary") or "", body=_body_text(ticket)[:2000],
                tried="; ".join(report.get("steps") or []) + " / "
                + "; ".join(report.get("criteria") or []),
                seen=seen[:800]), max_tokens=2000, site=installation_id)
            draft, kind = signed(answer.get("reply")), "more_info"
        except Exception:  # noqa: BLE001
            log.exception("drafting a reply for %s", key)
    note_id = None
    if note:
        try:
            note_id = await comment(installation_id, key, note, internal=True)
        except HTTPException:
            note_id = None
    async with db.pool.connection() as conn:
        await _save(conn, installation_id, key, state=state, reply_draft=draft, reply_kind=kind,
                    note_comment_id=note_id or report.get("note_comment_id"))


async def _ticket(installation_id: str, key: str) -> dict:
    from .runs import site_ticket
    return await site_ticket(installation_id, key)


# ---------------------------------------------------------------- 3. the bug

@router.post("/forge/jira/customer/projects")
async def projects(ctx: Annotated[ForgeContext, Depends(forge_context)],
                   tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Software projects the person can create bugs in."""
    jira = JiraClient(ctx.cloud_id, tokens.user or tokens.system)
    data = await jira.get("/rest/api/3/project/search", action="create", maxResults=50,
                          typeKey="software")
    async with db.pool.connection() as conn:
        where = await addresses(conn, ctx.installation_id)
    return {"projects": [{"key": p["key"], "name": p["name"]} for p in data.get("values") or []],
            "default": where["bugProject"]}


class FileBug(BaseModel):
    issueKey: str = Field(max_length=40)
    projectKey: str = Field(max_length=20)
    summary: str = Field(min_length=3, max_length=200)


def bug_adf(request_key: str, site: str, report: dict, run: dict, watch: str | None) -> dict:
    failed = [r for r in run["results"] if r["status"] == "failed"]
    content = [
        _p(_t("Reported by a customer in "), _t(request_key, href=f"{site}/browse/{request_key}"),
           _t(". TestNinja reproduced it on "), _t(run.get("previewUrl") or "the live app"),
           _t(".")),
        {"type": "heading", "attrs": {"level": 3}, "content": [_t("Steps the customer took")]},
        {"type": "orderedList", "attrs": {"order": 1}, "content": [
            {"type": "listItem", "content": [_p(_t(s))]} for s in report.get("steps") or
            ["See the customer's request"]]},
    ]
    for r in failed[:3]:
        content += [_p(_t("Expected: ", "strong"), _t(r["criterion"])),
                    _p(_t("Actual: ", "strong"),
                       _t(re.sub(r"\*\*|`", "", r.get("observed") or "")[:800]))]
    if watch:
        content.append(_p(_t("Recording of the problem", href=watch)))
    content += [
        {"type": "heading", "attrs": {"level": 3}, "content": [_t("Acceptance criteria")]},
        {"type": "bulletList", "content": [
            {"type": "listItem", "content": [_p(_t(c))]} for c in report.get("criteria") or []]},
        _p(_t("TestNinja tests the fix's pull request against these, and tells the customer's "
              "request when it is fixed.", "em")),
    ]
    return _doc(*content)


@router.post("/forge/jira/customer/bug")
async def file_bug(body: FileBug, ctx: Annotated[ForgeContext, Depends(forge_context)],
                   tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    from .media import has_recording, watch_url
    from .runs import load_run
    if not tokens.user:
        raise HTTPException(403, {"error": "Jira did not let TestNinja act for you. Reload the "
                                           "page and allow access when asked."})
    async with db.pool.connection() as conn:
        report = await _row(conn, ctx.installation_id, body.issueKey)
        if not report or not report.get("run_id"):
            raise HTTPException(409, {"error": "Reproduce the problem first."})
        if report.get("bug_key"):
            raise HTTPException(409, {"error": f"The bug is {report['bug_key']} already."})
        run = await load_run(conn, str(report["run_id"]), ctx.installation_id, with_links=False)
    jira = JiraClient(ctx.cloud_id, tokens.user)
    types = await jira.get(f"/rest/api/3/issue/createmeta/{body.projectKey}/issuetypes")
    kinds = types.get("issueTypes") or types.get("values") or []
    bug = next((t for t in kinds if (t.get("name") or "").lower() == "bug"), None) \
        or next((t for t in kinds if not t.get("subtask")), None)
    if not bug:
        raise HTTPException(400, {"error": f"{body.projectKey} has no work type for bugs."})
    site = (ctx.site_url or "").rstrip("/")
    watch = watch_url(str(report["run_id"])) \
        if has_recording(run) else None
    created = await jira.post("/rest/api/3/issue", {"fields": {
        "project": {"key": body.projectKey}, "issuetype": {"id": bug["id"]},
        "summary": body.summary.strip(),
        "description": bug_adf(body.issueKey, site, report, run, watch),
        "labels": ["testninja", "customer-reported"]}})
    bug_key = created["key"]
    try:
        await jira.post("/rest/api/3/issueLink", {
            "type": {"name": "Relates"}, "inwardIssue": {"key": body.issueKey},
            "outwardIssue": {"key": bug_key}})
    except HTTPException as err:
        log.info("could not link %s to %s: %s", bug_key, body.issueKey, err.detail)
    shot = next((r for r in run["results"] if r["status"] == "failed"), None)
    if shot:
        async with db.pool.connection() as conn:
            path = (await (await conn.execute(
                """select screenshot_path from criterion_results where run_id = %s
                   and position = %s""", (report["run_id"], shot["position"]))).fetchone()
                    or [None])[0]
        if path:
            from .feedback import attach_screenshot
            from .pullrequests import in_background
            in_background(attach_screenshot(ctx.cloud_id, tokens.user, bug_key, path))
    async with db.pool.connection() as conn:
        report = await _save(conn, ctx.installation_id, body.issueKey, state="bug_filed",
                             bug_key=bug_key)
        await conn.execute("update installations set bug_project = %s where installation_id = %s",
                           (body.projectKey, ctx.installation_id))
    try:
        await comment(ctx.installation_id, body.issueKey, _doc(_p(
            _t("TestNinja: ", "strong"), _t("filed "),
            _t(bug_key, href=f"{site}/browse/{bug_key}"),
            _t(" for developers, with the customer's steps, the recording and what should "
               "happen. This request hears back when the fix is tested and merged."))),
            internal=True)
    except HTTPException:
        pass
    return {"report": present(report), "bugKey": bug_key, "url": f"{site}/browse/{bug_key}"}


# ---------------------------------------------------------------- 4. fixed

async def on_merged(pr: dict) -> None:
    """The bug's pull request merged. If TestNinja tested its commit, tell the request."""
    installation_id = pr["jira_installation"]
    async with db.pool.connection() as conn:
        report = await (await conn.execute(
            """select request_key from customer_reports
               where installation_id = %s and bug_key = %s
                 and state in ('bug_filed', 'reproduced')""",
            (installation_id, pr["issue_key"]))).fetchone()
        if not report:
            return
        key = report[0]
        run = await (await conn.execute(
            """select id from runs where pull_request_id = %s and purpose = 'test'
                 and state = 'finished' order by (commit_sha = %s) desc, created_at desc
               limit 1""", (pr["id"], pr.get("head_commit") or ""))).fetchone()
        approval = await (await conn.execute(
            """select account_id, created_at from approvals where pull_request_id = %s
                 and decision = 'approved' and commit_sha = %s order by created_at desc limit 1""",
            (pr["id"], pr.get("head_commit") or ""))).fetchone()
    await fixed(installation_id, key, pr, str(run[0]) if run else None,
                approval[0] if approval else None)


async def fixed(installation_id: str, key: str, pr: dict, run_id: str | None,
                approved_by: str | None) -> None:
    from .impact import json_completion
    from .media import has_recording, watch_url
    from .pullrequests import pr_url
    from .runs import load_run
    from .reports import site
    run = None
    if run_id:
        async with db.pool.connection() as conn:
            run = await load_run(conn, run_id, installation_id, with_links=False)
    counts = (run or {}).get("counts") or {}
    total = len((run or {}).get("results") or [])
    passed = counts.get("passed", 0) + counts.get("overridden", 0)
    watch = watch_url(run_id) if run and has_recording(run) \
        else None
    url = pr_url(pr)
    _, _, site_url = await site(installation_id)
    bug = pr["issue_key"]
    fix = {"prId": str(pr["id"]), "host": pr["host"], "repo": pr.get("repo_full_name"),
           "number": pr["pr_number"], "url": url, "runId": run_id, "approvedBy": approved_by,
           "passed": passed, "total": total, "bug": bug}
    tested = (f"TestNinja tested the fix on its preview: {passed} of {total} passed"
              if run else "TestNinja did not test the final commit")
    parts = [_t("Fixed: ", "strong"),
             _t(bug, href=f"{(site_url or '').rstrip('/')}/browse/{bug}"),
             _t(", pull request "),
             _t(f"#{pr['pr_number']}", href=url) if url else _t(f"#{pr['pr_number']}"),
             _t(" was merged. "), _t(tested), _t(".")]
    content = [_p(*parts)]
    if watch:
        content.append(_p(_t("Watch the recording of the fix", href=watch)))
    if approved_by:
        content.append(_p(_t("Approved by "), {"type": "mention", "attrs": {"id": approved_by}},
                          _t(". A reply for the customer is drafted in the TestNinja panel.")))
    else:
        content.append(_p(_t("A reply for the customer is drafted in the TestNinja panel.")))
    note_id = None
    try:
        note_id = await comment(installation_id, key, _doc(*content), internal=True)
    except HTTPException:
        pass
    draft = None
    try:
        ticket = await _ticket(installation_id, key)
        fixed_what = "; ".join(r["criterion"] for r in (run or {}).get("results") or [])[:600] \
            or (pr.get("title") or "")
        answer = await json_completion(REPLY_FIXED.format(
            when="with our next release", summary=ticket.get("summary") or "",
            body=_body_text(ticket)[:2000], fixed=fixed_what), max_tokens=2000,
            site=installation_id)
        draft = signed(answer.get("reply"))
    except Exception:  # noqa: BLE001
        log.exception("drafting the fixed reply for %s", key)
    async with db.pool.connection() as conn:
        await _save(conn, installation_id, key, state="fixed", fix=fix, reply_draft=draft,
                    reply_kind="fixed", note_comment_id=note_id)
    try:
        from . import notify
        await notify.customer_fixed(installation_id, key,
                                    f"{bug} merged. {tested}. A reply is drafted for the "
                                    "customer.")
    except Exception:  # noqa: BLE001
        log.info("no chat message for %s", key)


# ---------------------------------------------------------------- 5. reply

class Reply(BaseModel):
    issueKey: str = Field(max_length=40)
    text: str = Field(min_length=3, max_length=5000)


@router.post("/forge/jira/customer/reply")
async def reply(body: Reply, ctx: Annotated[ForgeContext, Depends(forge_context)],
                tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Send the reply to the customer, as the agent who clicked (a public comment)."""
    if not tokens.user:
        raise HTTPException(403, {"error": "Jira did not let TestNinja act for you. Reload the "
                                           "page and allow access when asked."})
    comment_id = await comment(ctx.installation_id, body.issueKey, _plain_doc(body.text),
                               internal=False, token=tokens.user)
    if not comment_id:
        raise HTTPException(502, {"error": "Jira did not accept the reply. Try again."})
    async with db.pool.connection() as conn:
        report = await _row(conn, ctx.installation_id, body.issueKey)
        if report:
            report = await _save(conn, ctx.installation_id, body.issueKey,
                                 state="replied" if report["state"] == "fixed"
                                 else report["state"], reply_draft=body.text,
                                 replied_by=ctx.account_id)
            await conn.execute(
                """update customer_reports set replied_at = now()
                   where installation_id = %s and request_key = %s""",
                (ctx.installation_id, body.issueKey))
            report = await _row(conn, ctx.installation_id, body.issueKey)
    return {"report": present(report)}


class AddressSetting(BaseModel):
    address: str | None = Field(default=None, max_length=500)


@router.post("/forge/settings/live-address")
async def set_live_address(body: AddressSetting,
                           ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    address = (body.address or "").strip() or None
    if address and not address.startswith(("https://", "http://")):
        raise HTTPException(400, {"error": "The address must start with https://"})
    async with db.pool.connection() as conn:
        await conn.execute("update installations set live_address = %s where installation_id = %s",
                           (address, ctx.installation_id))
    return {"address": address}
