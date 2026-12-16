"""Data for TestNinja's dashboard gadgets and its page in Jira.

  awaiting   pull requests whose current commit was tested and waits for a reviewer
  failed     work items in the open sprint (or the last N days) whose latest run has problems
  passrate   by sprint: work items tested, passed on the first run, passing now
  merged     pull requests merged without a finished run or an approval on their last commit

Lists are cut down to the work items the viewer can see (their own token, through JQL).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from . import db, insights
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens

log = logging.getLogger("testninja.dashboards")
router = APIRouter()

SPRINT_FIELD = "com.pyxis.greenhopper.jira:gh-sprint"
_sprint_field: dict[str, str | None] = {}


class DashboardRequest(BaseModel):
    kind: Literal["awaiting", "failed", "passrate", "merged", "page"]
    project: str | None = Field(default=None, max_length=30)
    days: int = Field(default=14, ge=1, le=180)
    sprints: int = Field(default=6, ge=1, le=12)


def _jira(ctx: ForgeContext, tokens: ForgeTokens) -> JiraClient | None:
    token = tokens.user or tokens.system
    return JiraClient(ctx.cloud_id, token) if token and ctx.cloud_id else None


@router.post("/forge/jira/dashboard")
async def dashboard(body: DashboardRequest, ctx: Annotated[ForgeContext, Depends(forge_context)],
                    tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    from .runs import upsert_installation
    await upsert_installation(ctx)
    jira = _jira(ctx, tokens)
    project = (body.project or "").strip().upper() or None
    if body.kind == "page":
        awaiting = await awaiting_list(ctx, jira, project)
        failed = await failed_list(ctx, jira, project, body.days)
        merged = await merged_list(ctx, jira, project, body.days)
        return {"awaiting": awaiting, "failed": failed, "merged": merged,
                "recent": await recent_runs(ctx, jira, project), "site": ctx.site_url}
    if body.kind == "awaiting":
        return {"items": await awaiting_list(ctx, jira, project), "site": ctx.site_url}
    if body.kind == "failed":
        return {"items": await failed_list(ctx, jira, project, body.days),
                "site": ctx.site_url}
    if body.kind == "merged":
        return {"items": await merged_list(ctx, jira, project, body.days), "site": ctx.site_url}
    return {"sprints": await pass_rate(ctx, jira, project, body.sprints), "site": ctx.site_url}


async def _only_visible(jira: JiraClient | None, items: list[dict]) -> list[dict]:
    seen = await insights.visible(jira, [i["key"] for i in items])
    out = []
    for i in items:
        if i["key"] in seen:
            out.append({**i, "issueSummary": seen[i["key"]].get("summary"),
                        "issueStatus": seen[i["key"]].get("status")})
    return out


async def awaiting_list(ctx, jira, project) -> list[dict]:
    return await _only_visible(jira, await insights.awaiting_approval(ctx.installation_id,
                                                                      project))


async def failed_list(ctx, jira, project, days: int) -> list[dict]:
    keys = await insights.sprint_keys(jira, project) if jira else None
    since = None if keys else datetime.now(UTC) - timedelta(days=days)
    items = await insights.failures(ctx.installation_id, keys=keys, since=since,
                                    project=project, limit=50)
    out = await _only_visible(jira, items)
    for i in out:
        i["scope"] = "sprint" if keys else f"last {days} days"
    return out


async def merged_list(ctx, jira, project, days: int) -> list[dict]:
    from .pullrequests import pr_url
    since = datetime.now(UTC) - timedelta(days=days)
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select * from pull_requests where jira_installation = %s and state = 'merged'
               and issue_key is not null and updated_at >= %s order by updated_at desc
               limit 200""", (ctx.installation_id, since))
        cols = [c.name for c in cur.description]
        out = []
        for row in await cur.fetchall():
            pr = dict(zip(cols, row))
            if project and not pr["issue_key"].startswith(f"{project}-"):
                continue
            run = await (await conn.execute(
                """select state from runs where pull_request_id = %s and commit_sha = %s
                   and purpose = 'test' order by created_at desc limit 1""",
                (pr["id"], pr["head_commit"]))).fetchone()
            approved = await (await conn.execute(
                """select 1 from approvals where pull_request_id = %s and commit_sha = %s
                   and decision = 'approved' limit 1""",
                (pr["id"], pr["head_commit"]))).fetchone()
            if run and run[0] == "finished" and approved:
                continue
            reason = ("Never tested" if not run else
                      "Last commit not tested to the end" if run[0] != "finished" else
                      "Merged without approval")
            out.append({"key": pr["issue_key"], "pullRequest": pr["pr_number"],
                        "repository": pr["repo_full_name"], "title": pr["title"],
                        "commit": (pr["head_commit"] or "")[:7], "url": pr_url(pr),
                        "host": pr["host"], "reason": reason,
                        "mergedAt": pr["updated_at"].isoformat()})
    return await _only_visible(jira, out)


async def recent_runs(ctx, jira, project, limit: int = 15) -> list[dict]:
    from .summary import status_line
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select id, issue_key, state, summary, created_at, trigger, ticket_summary
               from runs where installation_id = %s and purpose = 'test'
                 and (%s::text is null or issue_key like %s)
               order by created_at desc limit 40""",
            (ctx.installation_id, project, f"{project}-%" if project else None))).fetchall()
        items = []
        for rid, key, state, summary, at, trigger, title in rows:
            res = [{"status": s} for (s,) in await (await conn.execute(
                "select status from criterion_results where run_id = %s", (rid,))).fetchall()]
            items.append({"key": key, "runId": str(rid), "state": state, "summary": summary,
                          "statusLine": status_line(res, state), "createdAt": at.isoformat(),
                          "trigger": trigger, "title": title})
    return (await _only_visible(jira, items))[:limit]


async def sprint_field_id(jira: JiraClient, cloud_id: str) -> str | None:
    if cloud_id in _sprint_field:
        return _sprint_field[cloud_id]
    found = None
    try:
        for f in await jira.get("/rest/api/3/field"):
            if (f.get("schema") or {}).get("custom") == SPRINT_FIELD:
                found = f["id"]
                break
    except Exception as err:  # noqa: BLE001
        log.info("field list: %s", err)
    _sprint_field[cloud_id] = found
    return found


async def pass_rate(ctx, jira, project, sprint_count: int) -> list[dict]:
    """Per sprint (newest last): work items tested, passed on their first run, passing now."""
    if not jira:
        return []
    field = await sprint_field_id(jira, ctx.cloud_id)
    if not field:
        return []
    jql = ("sprint is not EMPTY AND updated >= -120d"
           + (f' AND project = "{project}"' if project else ""))
    try:
        issues = await jira.search(jql, fields=f"summary,{field}", limit=600)
    except Exception as err:  # noqa: BLE001
        log.info("sprint search: %s", err)
        return []
    sprints: dict[int, dict] = {}
    for issue in issues:
        values = (issue.get("fields") or {}).get(field) or []
        if not values:
            continue
        last = values[-1]                 # the sprint the work item ended up in
        sp = sprints.setdefault(last["id"], {"id": last["id"], "name": last.get("name"),
                                             "state": last.get("state"),
                                             "start": last.get("startDate"),
                                             "end": last.get("endDate"), "keys": []})
        sp["keys"].append(issue["key"])
    chosen = sorted(sprints.values(), key=lambda s: (s["start"] or "9999", s["id"]))
    chosen = [s for s in chosen if s["state"] in ("active", "closed")][-sprint_count:]
    out = []
    async with db.pool.connection() as conn:
        for sp in chosen:
            rows = await (await conn.execute(
                """select issue_key, array_agg(id order by created_at) from runs
                   where installation_id = %s and issue_key = any(%s) and purpose = 'test'
                     and state = 'finished' group by issue_key""",
                (ctx.installation_id, sp["keys"]))).fetchall()
            first_pass = now_pass = 0
            for _, ids in rows:
                firsts = await _all_passed(conn, ids[0])
                lasts = firsts if len(ids) == 1 else await _all_passed(conn, ids[-1])
                first_pass += firsts
                now_pass += lasts
            tested = len(rows)
            out.append({"id": sp["id"], "name": sp["name"], "state": sp["state"],
                        "items": len(sp["keys"]), "tested": tested,
                        "passedFirstRun": first_pass, "passingNow": now_pass,
                        "firstRunRate": round(100 * first_pass / tested) if tested else None,
                        "passRate": round(100 * now_pass / tested) if tested else None})
    return out


async def _all_passed(conn, run_id) -> bool:
    row = await (await conn.execute(
        """select count(*) filter (where status in ('passed', 'overridden')), count(*)
           from criterion_results where run_id = %s""", (run_id,))).fetchone()
    return bool(row and row[1] and row[0] == row[1])
