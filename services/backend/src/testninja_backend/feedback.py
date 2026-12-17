"""What people do with one criterion's result, from the TestNinja panel.

- comment on it, or say the result is wrong (tracked, so the tester's accuracy can be measured);
- accept a failure as a known issue (the result becomes "accepted", with the reason);
- keep a passing check as a standing check, tested on every run in the project;
- create a bug from a failure, prefilled with the steps, what was expected and what happened,
  after showing similar open bugs; TestNinja comments on the bug when a re-test passes;
- copy a prompt that tells a coding agent how to fix the failure, or post it on the pull
  request for the coding agent the team uses ("@claude", "@copilot", "@codex").

Bugs are created with the person's own Jira token (they are the reporter and Jira checks
they may create work items there); everything else is TestNinja's own data.
"""

from __future__ import annotations

import logging
import re
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens

log = logging.getLogger("testninja.feedback")
router = APIRouter()

MAX_STANDING = 8
STOP = set("""a an and are as at be by can do does for from has have if in into is it its of on
or should shows that the then this to under when where which while will with without you your
user users""".split())


# ---------------------------------------------------------------- reading a criterion

async def criterion(conn, installation_id: str, run_id: str, position: int) -> dict:
    cur = await conn.execute(
        """select r.issue_key, r.preview_url, r.commit_sha, r.repository, r.pull_request,
                  r.pull_request_id, r.state, r.viewport, r.ticket_summary, r.host, r.app_builds,
                  c.position, c.criterion, c.status, c.expected, c.observed, c.blocker,
                  c.screen, c.steps, c.screenshot_path, c.started_at_s, c.judged_at_s,
                  e.console_errors, e.failed_requests, i.site_url
           from criterion_results c join runs r on r.id = c.run_id
           join installations i on i.installation_id = r.installation_id
           left join run_evidence e on e.run_id = r.id
           where c.run_id = %s and c.position = %s and r.installation_id = %s""",
        (run_id, position, installation_id))
    row = await cur.fetchone()
    if not row:
        raise HTTPException(404, {"error": "That result no longer exists."})
    return dict(zip([c.name for c in cur.description], row))


async def is_latest(conn, installation_id: str, run_id: str, issue_key: str) -> bool:
    row = await (await conn.execute(
        """select id from runs where installation_id = %s and issue_key = %s
           and purpose = 'test' order by created_at desc limit 1""",
        (installation_id, issue_key))).fetchone()
    return bool(row and str(row[0]) == str(run_id))


def plain(text: str | None) -> str:
    """Markdown from the tester (quotes, backticks, bold) as plain text."""
    return re.sub(r"\*\*|`", "", text or "").strip()


async def after_change(conn, installation_id: str, issue_key: str, pr_id: str | None) -> None:
    """Results changed: refresh the work item's fields and the pull request comment."""
    from . import workitems
    from .pullrequests import load_pr, update_comment
    workitems.later(installation_id, issue_key)
    if pr_id:
        pr = await load_pr(conn, str(pr_id))
        if pr:
            await update_comment(conn, pr)


# ---------------------------------------------------------------- notes, disputes, known issues

class CriterionRef(BaseModel):
    runId: str
    position: int = Field(ge=1)


class NoteRequest(CriterionRef):
    kind: Literal["comment", "wrong"] = "comment"
    body: str = Field(min_length=1, max_length=2000)


@router.post("/forge/jira/criteria/note")
async def add_note(body: NoteRequest,
                   ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        c = await criterion(conn, ctx.installation_id, body.runId, body.position)
        await conn.execute(
            """insert into criterion_notes (run_id, position, kind, body, account_id)
               values (%s, %s, %s, %s, %s)""",
            (body.runId, body.position, body.kind, body.body.strip(), ctx.account_id))
        if body.kind == "wrong":
            await conn.execute(
                "update criterion_results set disputed = true where run_id = %s and position = %s",
                (body.runId, body.position))
        return {"notes": await notes_for(conn, body.runId, body.position),
                "issueKey": c["issue_key"]}


class AcceptRequest(CriterionRef):
    reason: str = Field(min_length=3, max_length=2000)


@router.post("/forge/jira/criteria/accept")
async def accept_known_issue(body: AcceptRequest,
                             ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Accept a failure (or an unverified check) as a known issue on the latest run. It then
    counts as accepted, not failed, for approval and for the move-to-Done rule."""
    async with db.pool.connection() as conn:
        c = await criterion(conn, ctx.installation_id, body.runId, body.position)
        if c["status"] not in ("failed", "could_not_verify"):
            raise HTTPException(409, {"error": "Only a failed or unverified result can be "
                                               "accepted as a known issue."})
        if not await is_latest(conn, ctx.installation_id, body.runId, c["issue_key"]):
            raise HTTPException(409, {"error": "Accept known issues on the latest run."})
        if c["pull_request_id"]:
            from .pullrequests import check_approver_group
            await check_approver_group(conn, ctx)
        async with conn.transaction():
            await conn.execute(
                """update criterion_results set status = 'overridden', override_reason = %s,
                          overridden_by = %s where run_id = %s and position = %s""",
                (body.reason.strip(), ctx.account_id, body.runId, body.position))
            await conn.execute(
                """insert into criterion_notes (run_id, position, kind, body, account_id)
                   values (%s, %s, 'known_issue', %s, %s)""",
                (body.runId, body.position, body.reason.strip(), ctx.account_id))
            from .summary import summary_sentence
            rows = await (await conn.execute(
                "select status, observed, blocker, screen from criterion_results "
                "where run_id = %s", (body.runId,))).fetchall()
            await conn.execute("update runs set summary = %s where id = %s",
                               (summary_sentence([{"status": s, "observed": o, "blocker": b,
                                                   "screen": sc} for s, o, b, sc in rows],
                                                 c["state"]), body.runId))
        await after_change(conn, ctx.installation_id, c["issue_key"], c["pull_request_id"])
    return {"ok": True}


async def notes_for(conn, run_id: str, position: int | None = None) -> list[dict]:
    q = ("select position, kind, body, account_id, created_at from criterion_notes "
         "where run_id = %s" + (" and position = %s" if position else "")
         + " order by created_at")
    rows = await (await conn.execute(q, (run_id, position) if position else (run_id,))).fetchall()
    return [{"position": p, "kind": k, "body": b, "accountId": a, "at": t.isoformat()}
            for p, k, b, a, t in rows]


# ---------------------------------------------------------------- standing checks

@router.post("/forge/jira/standing-checks/add")
async def add_standing_check(body: CriterionRef,
                             ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        c = await criterion(conn, ctx.installation_id, body.runId, body.position)
        if c["status"] not in ("passed", "overridden"):
            raise HTTPException(409, {"error": "Only a passing check can be kept as a "
                                               "standing check."})
        project = c["issue_key"].split("-")[0]
        have = await (await conn.execute(
            """select id, criterion from standing_checks where installation_id = %s
               and project_key = %s and archived_at is null""",
            (ctx.installation_id, project))).fetchall()
        if any(h[1].strip().lower() == c["criterion"].strip().lower() for h in have):
            return {"ok": True, "already": True, "project": project}
        if len(have) >= MAX_STANDING:
            raise HTTPException(409, {"error": f"{project} already has {MAX_STANDING} standing "
                                               "checks. Remove one in TestNinja settings first."})
        await conn.execute(
            """insert into standing_checks (installation_id, project_key, criterion,
                                            source_issue_key, created_by)
               values (%s, %s, %s, %s, %s)""",
            (ctx.installation_id, project, c["criterion"], c["issue_key"], ctx.account_id))
    return {"ok": True, "project": project}


async def standing_for(conn, installation_id: str, issue_key: str) -> list[dict]:
    project = issue_key.split("-")[0]
    rows = await (await conn.execute(
        """select id, criterion from standing_checks where installation_id = %s
           and project_key = %s and archived_at is null order by created_at""",
        (installation_id, project))).fetchall()
    return [{"id": str(i), "criterion": c} for i, c in rows]


@router.post("/forge/settings/standing-checks/list")
async def list_standing(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select id, project_key, criterion, source_issue_key, created_at
               from standing_checks where installation_id = %s and archived_at is null
               order by project_key, created_at""", (ctx.installation_id,))).fetchall()
    return {"checks": [{"id": str(i), "project": p, "criterion": c, "from": s,
                        "createdAt": t.isoformat()} for i, p, c, s, t in rows]}


class Ref(BaseModel):
    id: str


@router.post("/forge/settings/standing-checks/remove")
async def remove_standing(body: Ref, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        await conn.execute(
            """update standing_checks set archived_at = now()
               where id = %s and installation_id = %s""", (body.id, ctx.installation_id))
    return await list_standing(ctx)


# ---------------------------------------------------------------- bugs

def keywords(text: str, limit: int = 6) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9'-]{2,}", plain(text))
    out: list[str] = []
    for w in words:
        lw = w.lower().strip("'")
        if lw not in STOP and lw not in out:
            out.append(lw)
    return out[:limit]


def bug_summary(c: dict) -> str:
    screen = f" on a {c['screen']}" if c.get("screen") and c["screen"] != "desktop" else ""
    text = plain(c["criterion"]).rstrip(".")
    return (f"Fails{screen}: {text}")[:240]


def _t(text: str, *marks: str, href: str | None = None) -> dict:
    node = {"type": "text", "text": text}
    m = [{"type": k} for k in marks]
    if href:
        m.append({"type": "link", "attrs": {"href": href}})
    if m:
        node["marks"] = m
    return node


def _p(*content: dict) -> dict:
    return {"type": "paragraph", "content": [c for c in content if c.get("text")]}


def _h(text: str) -> dict:
    return {"type": "heading", "attrs": {"level": 3}, "content": [_t(text)]}


def bug_adf(c: dict) -> dict:
    """The bug's description: where it was found, steps, expected, what happened, evidence."""
    site = (c.get("site_url") or "").rstrip("/")
    key = c["issue_key"]
    from .builds import describe
    on_build = describe(c.get("app_builds")) if c.get("screen") in ("android", "ios") else ""
    where = [_t("Found by TestNinja while testing "), _t(key, href=f"{site}/browse/{key}"),
             _t(" on "), _t(on_build) if on_build or not c.get("preview_url")
             else _t(c["preview_url"], href=c["preview_url"])]
    if c.get("commit_sha"):
        where.append(_t(f" (commit {c['commit_sha'][:7]}"
                        + (f", pull request #{c['pull_request']})" if c.get("pull_request")
                           else ")")))
    where.append(_t(f", {c.get('screen') or c.get('viewport') or 'desktop'} screen."))
    doc = [{"type": "paragraph", "content": where}, _h("Acceptance criterion"),
           _p(_t(plain(c["criterion"])))]
    steps = c.get("steps") or []
    if steps:
        doc += [_h("Steps to reproduce"),
                {"type": "orderedList", "content": [
                    {"type": "listItem", "content": [_p(_t(plain(s)))]} for s in steps]}]
    doc += [_h("Expected"), _p(_t(plain(c.get("expected")) or plain(c["criterion"]))),
            _h("What happened"), _p(_t(plain(c.get("observed") or c.get("blocker"))
                                       or "See the recording."))]
    a = c.get("analysis")
    if a:
        doc += [_h(f"Likely cause: {a.get('categoryLabel') or 'App bug'}"),
                _p(_t(a.get("explanation") or a.get("headline") or ""))]
        code = a.get("code")
        if code and code.get("lines"):
            doc.append(_p(_t("In "), _t(code["file"], "code"),
                          _t(f": {code['why']}" if code.get("why") else "")))
            doc.append({"type": "codeBlock", "content": [_t("\n".join(
                ("+ " if x.get("mark") == "added" else "- " if x.get("mark") == "removed"
                 else "  ") + x["text"] for x in code["lines"]))]})
        if a.get("fix"):
            doc.append(_p(_t("Suggested fix: ", "strong"), _t(a["fix"])))
    errors = [e.get("text") or e.get("message") or str(e)
              for e in (c.get("console_errors") or [])][:5]
    if errors:
        doc += [_h("Console errors"),
                {"type": "codeBlock", "content": [_t("\n".join(str(e)[:300] for e in errors))]}]
    doc.append(_p(_t("The recording and screenshots are in the TestNinja panel on "),
                  _t(key, href=f"{site}/browse/{key}"), _t(". TestNinja comments here when a "
                                                           "re-test of this check passes.")))
    return {"type": "doc", "version": 1, "content": doc}


@router.post("/forge/jira/bugs/draft")
async def bug_draft(body: CriterionRef, ctx: Annotated[ForgeContext, Depends(forge_context)],
                    tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """What a new bug would say, the bug types the person may create in the project, bugs
    already created from this check, and similar open bugs they can see."""
    async with db.pool.connection() as conn:
        c = await criterion(conn, ctx.installation_id, body.runId, body.position)
        existing = await (await conn.execute(
            """select bug_key, created_at from bug_links where installation_id = %s
               and issue_key = %s and lower(criterion) = lower(%s) order by created_at desc""",
            (ctx.installation_id, c["issue_key"], c["criterion"]))).fetchall()
    project = c["issue_key"].split("-")[0]
    types, similar = [], []
    token = tokens.user or tokens.system
    if token and ctx.cloud_id:
        jira = JiraClient(ctx.cloud_id, token)
        try:
            meta = await jira.get(f"/rest/api/3/issue/createmeta/{project}/issuetypes")
            types = [{"id": t["id"], "name": t["name"]}
                     for t in meta.get("issueTypes") or meta.get("values") or []
                     if not t.get("subtask")]
            types.sort(key=lambda t: (t["name"].lower() != "bug", t["name"]))
        except HTTPException as err:
            log.info("createmeta for %s: %s", project, err.detail)
        words = keywords(c["criterion"] + " " + (c.get("observed") or ""))
        if words:
            text = " ".join(words[:5]).replace('"', "")
            jql = (f'project = "{project}" AND statusCategory != Done AND '
                   f'text ~ "{text}" AND key != {c["issue_key"]} ORDER BY updated DESC')
            try:
                found = await jira.search(jql, fields="summary,status,issuetype", limit=5)
                similar = [{"key": i["key"], "summary": i["fields"].get("summary"),
                            "status": (i["fields"].get("status") or {}).get("name"),
                            "type": (i["fields"].get("issuetype") or {}).get("name")}
                           for i in found]
            except HTTPException as err:
                log.info("similar bugs search: %s", err.detail)
    return {"project": project, "summary": bug_summary(c), "issueTypes": types,
            "steps": c.get("steps") or [], "expected": c.get("expected"),
            "observed": c.get("observed") or c.get("blocker"),
            "existing": [{"key": k, "at": t.isoformat()} for k, t in existing],
            "similar": similar}


class CreateBug(CriterionRef):
    summary: str = Field(min_length=3, max_length=250)
    issueTypeId: str


@router.post("/forge/jira/bugs/create")
async def bug_create(body: CreateBug, ctx: Annotated[ForgeContext, Depends(forge_context)],
                     tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    if not tokens.user:
        raise HTTPException(403, {"error": "Jira did not let TestNinja act for you. Reload "
                                           "the page and allow access when asked."})
    async with db.pool.connection() as conn:
        c = await criterion(conn, ctx.installation_id, body.runId, body.position)
        from .analysis import for_run
        c["analysis"] = (await for_run(conn, body.runId)).get(body.position)
    project = c["issue_key"].split("-")[0]
    jira = JiraClient(ctx.cloud_id, tokens.user)
    created = await jira.post("/rest/api/3/issue", {"fields": {
        "project": {"key": project}, "issuetype": {"id": body.issueTypeId},
        "summary": body.summary.strip(), "description": bug_adf(c),
        "labels": ["testninja"]}})
    bug_key = created["key"]
    try:
        await jira.post("/rest/api/3/issueLink", {
            "type": {"name": "Relates"}, "inwardIssue": {"key": bug_key},
            "outwardIssue": {"key": c["issue_key"]}})
    except HTTPException as err:
        log.info("could not link %s to %s: %s", bug_key, c["issue_key"], err.detail)
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into bug_links (installation_id, issue_key, run_id, position, criterion,
                                      bug_key, created_by)
               values (%s, %s, %s, %s, %s, %s, %s)""",
            (ctx.installation_id, c["issue_key"], body.runId, body.position, c["criterion"],
             bug_key, ctx.account_id))
    if c.get("screenshot_path"):
        from .pullrequests import in_background
        in_background(attach_screenshot(ctx.cloud_id, tokens.user, bug_key,
                                        c["screenshot_path"]))
    site = (ctx.site_url or c.get("site_url") or "").rstrip("/")
    return {"key": bug_key, "url": f"{site}/browse/{bug_key}"}


async def attach_screenshot(cloud_id: str, token: str, bug_key: str, path: str) -> None:
    from . import launcher
    try:
        url = await launcher.signed_url(path, 10)
        async with httpx.AsyncClient(timeout=30) as http:
            img = await http.get(url)
            img.raise_for_status()
            r = await http.post(
                f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3/issue/{bug_key}/attachments",
                headers={"Authorization": f"Bearer {token}", "X-Atlassian-Token": "no-check"},
                files={"file": ("testninja-screenshot.png", img.content, "image/png")})
        if r.status_code >= 300:
            log.info("screenshot on %s: %s %s", bug_key, r.status_code, r.text[:200])
    except Exception:
        log.exception("could not attach the screenshot to %s", bug_key)


async def bugs_by_criterion(conn, installation_id: str, issue_key: str) -> dict[str, list[str]]:
    rows = await (await conn.execute(
        """select lower(criterion), bug_key from bug_links where installation_id = %s
           and issue_key = %s order by created_at""", (installation_id, issue_key))).fetchall()
    out: dict[str, list[str]] = {}
    for crit, key in rows:
        out.setdefault(crit, []).append(key)
    return out


# ---------------------------------------------------------------- fix prompts and coding agents

class FixRequest(BaseModel):
    runId: str
    position: int | None = Field(default=None, ge=1)    # None: every failure in the run


async def failures(conn, installation_id: str, run_id: str,
                   position: int | None) -> tuple[dict, list[dict]]:
    cur = await conn.execute(
        """select r.*, i.site_url, e.console_errors, e.failed_requests
           from runs r join installations i using (installation_id)
           left join run_evidence e on e.run_id = r.id
           where r.id = %s and r.installation_id = %s""", (run_id, installation_id))
    row = await cur.fetchone()
    if not row:
        raise HTTPException(404, {"error": "Run not found"})
    run = dict(zip([c.name for c in cur.description], row))
    cur = await conn.execute(
        """select position, criterion, status, expected, observed, blocker, screen, steps
           from criterion_results where run_id = %s
             and (%s::int is null and status in ('failed', 'could_not_verify')
                  or position = %s::int)
           order by position""", (run_id, position, position))
    items = [dict(zip([c.name for c in cur.description], r)) for r in await cur.fetchall()]
    if not items:
        raise HTTPException(409, {"error": "Nothing failed in this run."})
    from .analysis import for_run
    found = await for_run(conn, run_id)
    for it in items:
        it["analysis"] = found.get(it["position"])
    return run, items


def fix_prompt(run: dict, items: list[dict], pr: dict | None = None) -> str:
    site = (run.get("site_url") or "").rstrip("/")
    key = run["issue_key"]
    lines = []
    where = (f" in `{run['repository']}`" if run.get("repository") else "")
    branch = (pr or {}).get("source_branch")
    lines.append(f"Fix {'this failing acceptance check' if len(items) == 1 else 'these failing acceptance checks'}{where}"
                 + (f" on branch `{branch}`" if branch else "")
                 + (f" (tested at commit `{run['commit_sha'][:7]}`)" if run.get("commit_sha") else "")
                 + ".")
    lines.append("")
    lines.append(f"Work item: {key} \"{run.get('ticket_summary') or ''}\" {site}/browse/{key}")
    from .builds import where_tested
    lines.append(f"App tested: {where_tested(run.get('preview_url'), run.get('app_builds'))}")
    for it in items:
        lines.append("")
        state = "Failed" if it["status"] == "failed" else "Could not be verified"
        screen = f" (on a {it['screen']} screen)" if it.get("screen") not in (None, "desktop") else ""
        lines.append(f"## {state}{screen}: {plain(it['criterion'])}")
        if it.get("steps"):
            lines.append("Steps the tester took:")
            lines += [f"{i}. {plain(s)}" for i, s in enumerate(it["steps"], 1)]
        if it.get("expected"):
            lines.append(f"Expected: {plain(it['expected'])}")
        lines.append(f"What happened: {plain(it.get('observed') or it.get('blocker')) or '-'}")
        a = it.get("analysis")
        if a:
            lines.append(f"TestNinja's analysis ({a.get('categoryLabel')}, "
                         f"{a.get('confidence')} confidence): {a.get('explanation')}")
            if a.get("headline"):
                lines.append(f"Key error: {a['headline']}")
            code = a.get("code")
            if code and code.get("file"):
                focus = next((x for x in code.get("lines") or [] if x.get("focus")), {})
                lines.append(f"Likely place: {code['file']}"
                             + (f" line {focus['n']}" if focus.get("n") else "")
                             + (f" ({code['why']})" if code.get("why") else ""))
            if a.get("fix"):
                lines.append(f"Suggested fix: {a['fix']}")
    errors = [e.get("text") or e.get("message") or str(e)
              for e in (run.get("console_errors") or [])][:5]
    if errors:
        lines += ["", "Console errors during the run:"] + [f"- {str(e)[:300]}" for e in errors]
    failed = [f"- {r.get('method', 'GET')} {r.get('url', '')} → {r.get('status', '')}"
              for r in (run.get("failed_requests") or [])][:5]
    if failed:
        lines += ["", "Failed network requests:"] + failed
    lines += ["", "Find the cause in the code, fix it, and keep the change small. When the fix "
                  "is pushed, TestNinja tests the new commit on its preview and reports back "
                  "on the pull request."]
    return "\n".join(lines)


async def linked_pr(conn, run: dict) -> dict | None:
    from .pullrequests import load_pr
    if run.get("pull_request_id"):
        return await load_pr(conn, str(run["pull_request_id"]))
    row = await (await conn.execute(
        """select id from pull_requests where jira_installation = %s and issue_key = %s
           and state = 'open' order by updated_at desc limit 1""",
        (run["installation_id"], run["issue_key"]))).fetchone()
    return await load_pr(conn, str(row[0])) if row else None


@router.post("/forge/jira/fix-prompt")
async def get_fix_prompt(body: FixRequest,
                         ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        run, items = await failures(conn, ctx.installation_id, body.runId, body.position)
        pr = await linked_pr(conn, run)
        agent = await coding_agent(conn, ctx.installation_id)
    return {"prompt": fix_prompt(run, items, pr), "codingAgent": agent,
            "canHandOff": bool(agent and pr and pr["state"] == "open")}


async def coding_agent(conn, installation_id: str) -> str | None:
    row = await (await conn.execute(
        "select coding_agent from installations where installation_id = %s",
        (installation_id,))).fetchone()
    return (row[0] or None) if row else None


@router.post("/forge/jira/handoff")
async def hand_off(body: FixRequest, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Post the fix prompt on the work item's open pull request, addressed to the team's
    coding agent, which picks up mentions on pull requests."""
    from .pullrequests import host_for, pr_url
    async with db.pool.connection() as conn:
        run, items = await failures(conn, ctx.installation_id, body.runId, body.position)
        pr = await linked_pr(conn, run)
        agent = await coding_agent(conn, ctx.installation_id)
        if not agent:
            raise HTTPException(409, {"error": "No coding agent is set. A Jira admin can name "
                                               "one in TestNinja settings, under Agent."})
        if not pr or pr["state"] != "open":
            raise HTTPException(409, {"error": "This work item has no open pull request to "
                                               "post the fix request on."})
        host = await host_for(conn, pr)
        await host.new_comment(pr, f"{agent} {fix_prompt(run, items, pr)}")
    return {"ok": True, "agent": agent, "url": pr_url(pr)}
