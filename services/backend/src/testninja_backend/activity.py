"""A work item's TestNinja history, for the TestNinja tab in Jira's Activity section
(jira:issueActivity) and the Bitbucket pull request card.

Everything that happened around the work item's testing, newest first and grouped by commit:
runs (who or what started them, on which screens and places, and how they ended), approvals
and change requests with their reasons, notes on single criteria ("this result is wrong",
known issues, comments), bugs filed from failures and fixed later, share links and how often
they were opened, pull requests opened, merged or declined, and the Confluence report pages
TestNinja keeps for it. Nothing here is new data: it is read from the tables the other
features already write, so the history is complete from the first run.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from . import db
from .forge_auth import ForgeContext, forge_context
from .summary import counts, summary_sentence

router = APIRouter()

STARTED = {
    "run": "started a run", "manual": "started a run", "rerun": "ran it again",
    "rerun_failed": "re-tested the failed criteria", "agent": "asked the TestNinja agent to test it",
    "comment": "asked for a run in a comment", "bulk": "tested it with other work items",
    "workflow": "moved it to a status that starts a run", "ai": "ran AI checks",
}
# Runs nobody started by hand: the sentence names what started them.
STARTED_BY_WHAT = {
    "pr": "The pull request started a run", "workflow": "A status change started a run",
    "mcp": "A coding agent started a run", "automation": "An automation rule started a run",
    "schedule": "The suite's schedule started a run", "suite": "A test suite run included it",
    "bulk": "A bulk run included it", "agent": "The TestNinja agent started a run",
}
NOTE = {"comment": "commented on", "wrong": "said this result is wrong:", "known_issue":
        "accepted as a known issue:"}


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


async def _fetch(conn, sql: str, args: tuple) -> list[dict]:
    cur = await conn.execute(sql, args)
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r)) for r in await cur.fetchall()]


async def history(conn, installation_id: str, issue_key: str, limit: int = 40) -> dict:
    runs = await _fetch(conn, """
        select r.id, r.trigger, r.triggered_by, r.state, r.summary, r.commit_sha, r.created_at,
               r.started_at, r.finished_at, r.screens, r.viewport, r.places, r.preset_name,
               r.steering, r.outdated, r.error, r.pull_request_id, r.suite_id, r.locale,
               r.color_scheme, a.label as account_label
          from runs r left join test_accounts a on a.id = r.test_account_id
         where r.installation_id = %s and r.issue_key = %s and r.purpose in ('test', 'ai')
           and r.baseline_of is null
         order by r.created_at desc limit %s""", (installation_id, issue_key, limit))
    run_ids = [r["id"] for r in runs]
    results: dict = {}
    if run_ids:
        for row in await _fetch(conn, """
                select run_id, position, criterion, status, screen from criterion_results
                 where run_id = any(%s) order by position""", (run_ids,)):
            results.setdefault(row["run_id"], []).append(row)
    prs = await _fetch(conn, """
        select id, host, repo_full_name, repo_slug, pr_number, title, state, head_commit,
               author_account_id, author_name, html_url, created_at, updated_at
          from pull_requests where jira_installation = %s and issue_key = %s""",
                       (installation_id, issue_key))
    pr_by_id = {p["id"]: p for p in prs}
    approvals = await _fetch(conn, """
        select a.decision, a.reason, a.account_id, a.created_at, a.commit_sha, a.pull_request_id
          from approvals a join pull_requests p on p.id = a.pull_request_id
         where p.jira_installation = %s and p.issue_key = %s
         order by a.created_at desc limit 60""", (installation_id, issue_key))
    notes = await _fetch(conn, """
        select n.kind, n.body, n.account_id, n.created_at, n.position, n.run_id,
               cr.criterion, r.commit_sha
          from criterion_notes n join runs r on r.id = n.run_id
          left join criterion_results cr on cr.run_id = n.run_id and cr.position = n.position
         where r.installation_id = %s and r.issue_key = %s
         order by n.created_at desc limit 60""", (installation_id, issue_key))
    bugs = await _fetch(conn, """
        select b.bug_key, b.criterion, b.created_by, b.created_at, b.fixed_reported_at,
               r.commit_sha
          from bug_links b left join runs r on r.id = b.run_id
         where b.installation_id = %s and b.issue_key = %s
         order by b.created_at desc limit 30""", (installation_id, issue_key))
    shares = await _fetch(conn, """
        select s.id, s.hint, s.created_by, s.created_at, s.expires_at, s.revoked_at,
               (select count(*) from share_views v where v.link_id = s.id) as views,
               (select max(viewed_at) from share_views v where v.link_id = s.id) as last_view
          from share_links s where s.installation_id = %s and s.issue_key = %s
         order by s.created_at desc limit 20""", (installation_id, issue_key))

    events: list[dict] = []
    for r in runs:
        res = results.get(r["id"], [])
        c = counts(res)
        screens = r["screens"] or [r["viewport"] or "desktop"]
        who = r["triggered_by"] if STARTED.get(r["trigger"]) else None
        text = STARTED[r["trigger"]] if who else STARTED_BY_WHAT.get(r["trigger"]) \
            or "A run started"
        pr = pr_by_id.get(r["pull_request_id"])
        if r["state"] in ("finished", "cancelled", "error"):
            outcome = ("failed" if c["failed"] else "unverified" if c["could_not_verify"]
                       else "passed" if c["passed"] or c["overridden"] else "neutral")
            if r["state"] != "finished":
                outcome = "neutral" if r["state"] == "cancelled" else "error"
        else:
            outcome = "running"
        events.append({
            "kind": "run", "at": _iso(r["created_at"]), "endedAt": _iso(r["finished_at"]),
            "accountId": who, "text": text, "runId": str(r["id"]), "state": r["state"],
            "outcome": outcome, "outdated": r["outdated"],
            "summary": r["summary"] or (summary_sentence(res, r["state"]) if res else None),
            "passed": c["passed"] + c["overridden"], "failed": c["failed"],
            "unverified": c["could_not_verify"], "total": len(res),
            # Once each, though a run on several screens or places checks it several times.
            "failedCriteria": list(dict.fromkeys(x["criterion"] for x in res
                                                 if x["status"] == "failed"))[:3],
            "screens": screens, "places": r["places"] or [], "preset": r["preset_name"],
            "account": r["account_label"], "steering": r["steering"],
            "commit": r["commit_sha"], "pullRequest": pr["pr_number"] if pr else None,
            "suite": bool(r["suite_id"]), "error": r["error"] if r["state"] == "error" else None,
        })
    for a in approvals:
        pr = pr_by_id.get(a["pull_request_id"])
        events.append({
            "kind": "approval", "at": _iso(a["created_at"]), "accountId": a["account_id"],
            "decision": a["decision"], "reason": a["reason"], "commit": a["commit_sha"],
            "pullRequest": pr["pr_number"] if pr else None,
            "text": (f"approved pull request #{pr['pr_number']}" if pr else "approved")
            if a["decision"] == "approved" else
            ("requested changes on pull request #" + str(pr["pr_number"]) if pr
             else "requested changes"),
        })
    for n in notes:
        events.append({
            "kind": "note", "at": _iso(n["created_at"]), "accountId": n["account_id"],
            "note": n["kind"], "text": NOTE.get(n["kind"], "commented on"),
            "criterion": n["criterion"], "body": n["body"], "commit": n["commit_sha"],
        })
    for b in bugs:
        events.append({
            "kind": "bug", "at": _iso(b["created_at"]), "accountId": b["created_by"],
            "bug": b["bug_key"], "criterion": b["criterion"], "commit": b["commit_sha"],
            "text": "filed a bug from a failed criterion",
        })
        if b["fixed_reported_at"]:
            events.append({
                "kind": "fixed", "at": _iso(b["fixed_reported_at"]), "bug": b["bug_key"],
                "criterion": b["criterion"], "commit": None,
                "text": "A re-test passed, so TestNinja told the bug it is fixed",
            })
    for s in shares:
        events.append({
            "kind": "share", "at": _iso(s["created_at"]), "accountId": s["created_by"],
            "text": "made a read-only share link", "hint": s["hint"], "views": s["views"],
            "lastView": _iso(s["last_view"]), "expiresAt": _iso(s["expires_at"]),
            "revokedAt": _iso(s["revoked_at"]), "commit": None,
        })
    for p in prs:
        events.append({
            "kind": "pr", "at": _iso(p["created_at"]), "accountId":
            p["author_account_id"] if p["host"] != "github" else None,
            "author": p["author_name"], "text": "opened", "host": p["host"],
            "pullRequest": p["pr_number"], "title": p["title"],
            "repo": p["repo_full_name"] or p["repo_slug"], "commit": None,
            "url": p["html_url"] or _pr_url(p),
        })
        if p["state"] in ("merged", "declined"):
            events.append({
                "kind": "pr", "at": _iso(p["updated_at"]), "text": p["state"], "host": p["host"],
                "pullRequest": p["pr_number"], "title": p["title"], "merged": p["state"] == "merged",
                "repo": p["repo_full_name"] or p["repo_slug"], "commit": p["head_commit"],
                "url": p["html_url"] or _pr_url(p),
            })
    events.sort(key=lambda e: e["at"] or "", reverse=True)
    commits = []
    for e in events:
        sha = e.get("commit")
        if sha and sha not in commits:
            commits.append(sha)
    return {"events": events[:120], "commits": commits,
            "counts": {"runs": len(runs), "approvals": sum(1 for a in approvals
                                                           if a["decision"] == "approved"),
                       "changes": sum(1 for a in approvals
                                      if a["decision"] == "changes_requested"),
                       "notes": len(notes), "bugs": len(bugs), "shares": len(shares)}}


def _pr_url(p: dict) -> str | None:
    if not p.get("repo_full_name"):
        return None
    if p["host"] == "github":
        return f"https://github.com/{p['repo_full_name']}/pull/{p['pr_number']}"
    return f"https://bitbucket.org/{p['repo_full_name']}/pull-requests/{p['pr_number']}"


class ActivityRequest(BaseModel):
    issueKey: str


@router.post("/forge/jira/activity")
async def activity(body: ActivityRequest,
                   ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        out = await history(conn, ctx.installation_id, body.issueKey.strip().upper())
    return {**out, "site": ctx.site_url, "accountId": ctx.account_id}
