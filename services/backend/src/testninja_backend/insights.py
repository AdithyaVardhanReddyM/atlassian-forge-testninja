"""Answers about many work items at once, for Rovo chat (chat.py) and other agents (mcp.py):
what failed, and what is waiting for someone to approve.

Every list is cut down to the work items the person asking can see in Jira (their own token,
through JQL), so chat never shows results from a project they cannot open.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from . import db
from .jira import JiraClient

log = logging.getLogger("testninja.insights")


def _keys_jql(keys: list[str]) -> str:
    return "key in (" + ",".join(keys) + ")"


async def visible(jira: JiraClient | None, keys: list[str]) -> dict[str, dict]:
    """{key: {summary, status}} for the keys this Jira token can see. None jira: no check."""
    keys = list(dict.fromkeys(keys))
    if not keys:
        return {}
    if jira is None:
        return {k: {} for k in keys}
    out: dict[str, dict] = {}
    for i in range(0, len(keys), 50):
        try:
            for issue in await jira.search(_keys_jql(keys[i:i + 50])):
                f = issue.get("fields") or {}
                out[issue["key"]] = {"summary": f.get("summary"),
                                     "status": (f.get("status") or {}).get("name")}
        except Exception as err:  # noqa: BLE001  (a key that no longer exists fails the query)
            log.warning("visibility check failed: %s", err)
            for k in keys[i:i + 50]:
                try:
                    found = await jira.search(f"key = {k}")
                except Exception:  # noqa: BLE001
                    continue
                for issue in found:
                    f = issue.get("fields") or {}
                    out[issue["key"]] = {"summary": f.get("summary"),
                                         "status": (f.get("status") or {}).get("name")}
    return out


async def sprint_keys(jira: JiraClient, project: str | None = None) -> list[str] | None:
    """Keys in the open sprints (of one project); None when the site has no open sprint."""
    jql = "sprint in openSprints()" + (f" and project = \"{project}\"" if project else "")
    try:
        issues = await jira.search(jql, fields="summary", limit=500)
    except Exception as err:  # noqa: BLE001  (no Jira Software, or no sprints at all)
        log.info("no open sprints: %s", err)
        return None
    return [i["key"] for i in issues] or None


async def failures(installation_id: str, *, keys: list[str] | None = None,
                   since: datetime | None = None, project: str | None = None,
                   limit: int = 50) -> list[dict]:
    """Work items whose latest test run has failed or unverified checks."""
    where = ["installation_id = %s", "purpose = 'test'", "state in ('finished', 'error')"]
    args: list = [installation_id]
    if keys is not None:
        where.append("issue_key = any(%s)")
        args.append(keys)
    if since:
        where.append("created_at >= %s")
        args.append(since)
    if project:
        where.append("issue_key like %s")
        args.append(f"{project.upper()}-%")
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            f"""select distinct on (issue_key) issue_key, id, state, summary, finished_at,
                       commit_sha, pull_request, repository, outdated, screens
                from runs where {' and '.join(where)}
                order by issue_key, created_at desc""", args)
        latest = [dict(zip([c.name for c in cur.description], r)) for r in await cur.fetchall()]
        out = []
        for run in latest:
            rows = await (await conn.execute(
                """select position, criterion, status, screen, observed, blocker, main_status
                   from criterion_results where run_id = %s
                     and status in ('failed', 'could_not_verify') order by position""",
                (run["id"],))).fetchall()
            if not rows and run["state"] != "error":
                continue
            several = len(run["screens"] or []) > 1
            out.append({
                "key": run["issue_key"], "runId": str(run["id"]), "summary": run["summary"],
                "finishedAt": run["finished_at"].isoformat() if run["finished_at"] else None,
                "commit": (run["commit_sha"] or "")[:7] or None,
                "pullRequest": run["pull_request"], "repository": run["repository"],
                "outdated": bool(run["outdated"]),
                "failed": [{"number": p, "criterion": c + (f" ({s})" if s and (several or s != "desktop") else ""),
                            "observed": o, "alsoFailsOnMain": m == "failed"}
                           for p, c, st, s, o, b, m in rows if st == "failed"],
                "couldNotVerify": [{"number": p, "criterion": c, "blocker": b}
                                   for p, c, st, s, o, b, m in rows if st == "could_not_verify"],
            })
    out.sort(key=lambda r: r["finishedAt"] or "", reverse=True)
    return out[:limit]


async def awaiting_approval(installation_id: str, project: str | None = None) -> list[dict]:
    """Open pull requests whose current commit has been tested and waits for a decision."""
    from .pullrequests import pr_state, pr_url
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select * from pull_requests where jira_installation = %s and state = 'open'
                 and issue_key is not null and not draft
               order by updated_at desc limit 200""", (installation_id,))
        cols = [c.name for c in cur.description]
        prs = [dict(zip(cols, r)) for r in await cur.fetchall()]
        out = []
        for pr in prs:
            if project and not pr["issue_key"].startswith(f"{project.upper()}-"):
                continue
            st = await pr_state(conn, pr)
            waiting = st["status"] == "Awaiting approval" or (
                not st["passes"] and st["status"].endswith(
                    f"approvals for commit {(pr['head_commit'] or '')[:7]}"))
            if not waiting:
                continue
            out.append({"key": pr["issue_key"], "pullRequest": pr["pr_number"],
                        "repository": pr["repo_full_name"] or pr.get("repo_slug"),
                        "title": pr["title"], "commit": (pr["head_commit"] or "")[:7],
                        "url": pr_url(pr), "host": pr["host"],
                        "result": (st["current"] or {}).get("summary"),
                        "waitingSince": (st["current"] or {}).get("created_at").isoformat()
                        if (st["current"] or {}).get("created_at") else None})
    return out


def period_start(period: str) -> datetime | None:
    days = {"last_7_days": 7, "last_14_days": 14, "last_30_days": 30}.get(period)
    return datetime.now(UTC) - timedelta(days=days) if days else None
