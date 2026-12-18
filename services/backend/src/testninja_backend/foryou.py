"""The personal view on the TestNinja page ("For you"), and the first-open welcome.

For you, oldest first where waiting matters:
- questions TestNinja asked you (questions.py), with the draft to confirm;
- checks waiting for you to do by hand (personchecks.py);
- pull requests waiting for a reviewer: those on work items you reported or watch first ("yours
  to review"), then the rest you can approve;
- your work items in progress, with their latest TestNinja result;
- customers waiting for a reply, when you work on service requests.

The welcome shows until the site has its first run or someone picks a path: connect Bitbucket,
connect GitHub, or try the sample project.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from . import db, insights
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens

log = logging.getLogger("testninja.foryou")
router = APIRouter()


class ForYou(BaseModel):
    project: str | None = Field(default=None, max_length=20)


@router.post("/forge/jira/for-you")
async def for_you(body: ForYou, ctx: Annotated[ForgeContext, Depends(forge_context)],
                  tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    from . import personchecks, questions
    me = ctx.account_id
    token = tokens.user or tokens.system
    jira = JiraClient(ctx.cloud_id, token) if ctx.cloud_id and token else None
    project = (body.project or "").strip().upper() or None
    async with db.pool.connection() as conn:
        asked = await questions.asked_of(conn, ctx.installation_id, me) if me else []
        checks = await personchecks.waiting_for(conn, ctx.installation_id, me) if me else []
        replies = await (await conn.execute(
            """select request_key, fix, updated_at from customer_reports
               where installation_id = %s and state = 'fixed' and replied_at is null
               order by updated_at limit 10""", (ctx.installation_id,))).fetchall()
    waiting = await insights.awaiting_approval(ctx.installation_id, project)
    mine_keys: set[str] = set()
    work: list[dict] = []
    if jira:
        keys = [w["key"] for w in waiting]
        if keys:
            try:
                found = await jira.search(
                    f"{insights._keys_jql(keys[:100])} AND (reporter = currentUser() OR "
                    "watcher = currentUser())", fields="summary", limit=100)
                mine_keys = {i["key"] for i in found}
            except Exception as err:  # noqa: BLE001
                log.info("for-you reviewer lookup: %s", err)
        try:
            jql = ("assignee = currentUser() AND statusCategory != Done"
                   + (f" AND project = {project}" if project else "")
                   + " ORDER BY updated DESC")
            for issue in await jira.search(jql, fields="summary,status", limit=15):
                f = issue.get("fields") or {}
                work.append({"key": issue["key"], "summary": f.get("summary"),
                             "jiraStatus": (f.get("status") or {}).get("name")})
        except Exception as err:  # noqa: BLE001
            log.info("for-you work items: %s", err)
    visible = await insights.visible(jira, [w["key"] for w in waiting] + [q["issueKey"] for q in
                                                                          asked]
                                     + [c["issueKey"] for c in checks])
    if work:
        async with db.pool.connection() as conn:
            rows = await (await conn.execute(
                """select issue_key, status, approval, failed, passed, total, synced_at
                   from work_item_status where installation_id = %s and issue_key = any(%s)""",
                (ctx.installation_id, [w["key"] for w in work]))).fetchall()
        state = {r[0]: r for r in rows}
        for w in work:
            r = state.get(w["key"])
            w.update({"status": r[1] if r else "Not tested", "approval": r[2] if r else None,
                      "failed": r[3] if r else 0, "passed": r[4] if r else 0,
                      "total": r[5] if r else 0,
                      "testedAt": r[6].isoformat() if r and r[6] else None})
    for w in waiting:
        w["summary"] = (visible.get(w["key"]) or {}).get("summary") or w.get("title")
        w["yours"] = w["key"] in mine_keys
    waiting = [w for w in waiting if w["key"] in visible]
    waiting.sort(key=lambda w: (not w["yours"], w.get("waitingSince") or ""))
    for q in asked:
        q["summary"] = (visible.get(q["issueKey"]) or {}).get("summary")
    return {"me": me, "today": datetime.now(UTC).isoformat(),
            "questions": [q for q in asked if q["issueKey"] in visible],
            "checks": [c for c in checks if c["issueKey"] in visible],
            "reviews": waiting, "workItems": work,
            "replies": [{"requestKey": k, "bug": (f or {}).get("bug"),
                         "since": at.isoformat()} for k, f, at in replies],
            "site": ctx.site_url}


# ---------------------------------------------------------------- the welcome

async def welcome_state(conn, installation_id: str) -> dict:
    row = await (await conn.execute(
        """select welcome_done_at,
                  exists(select 1 from runs where installation_id = %s),
                  exists(select 1 from installations b
                         where b.linked_jira_installation = %s),
                  exists(select 1 from github_installations g
                         where g.linked_jira_installation = %s and g.removed_at is null)
           from installations where installation_id = %s""",
        (installation_id, installation_id, installation_id, installation_id))).fetchone()
    if not row:
        return {"show": True, "hasRuns": False, "bitbucket": False, "github": False}
    done, runs, bitbucket, github = row
    return {"show": not done and not runs, "hasRuns": runs, "bitbucket": bitbucket,
            "github": github}


@router.post("/forge/jira/welcome")
async def welcome(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .runs import upsert_installation
    await upsert_installation(ctx)
    async with db.pool.connection() as conn:
        return await welcome_state(conn, ctx.installation_id)


@router.post("/forge/jira/welcome/done")
async def welcome_done(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        await conn.execute(
            "update installations set welcome_done_at = now() where installation_id = %s",
            (ctx.installation_id,))
    return {"show": False}
