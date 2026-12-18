"""The approvals and overrides log: who let which change through, on what evidence.

Auditors ask "was this change tested and approved before it was released?" (SOC 2 change
management, ISO 27001 A.8.32). The log answers from what TestNinja already keeps, one row per
event, newest first:

- approved                 a commit approved after its run passed
- approved_anyway          a commit approved although checks failed or were not verified (with
                           the reason the approver gave)
- changes_requested        with what needs to change
- accepted                 a failed or unverified check accepted as a known issue (the reason)
- checked_by_hand          a person checked a criterion by hand (it works / found a problem)
- disputed                 someone said a result is wrong
- merged_without_approval  a pull request merged with no finished run or no approval on its
                           last commit
- criteria_confirmed       acceptance criteria confirmed after TestNinja asked
- share_viewed             a read-only share link was opened (people outside Jira)

Filter by project, person, kind and period; export the same rows as CSV through a short-lived
signed link.
"""

from __future__ import annotations

import csv
import hmac
import io
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import db
from .forge_auth import ForgeContext, forge_context

router = APIRouter()

KINDS = {
    "approved": "Approved",
    "approved_anyway": "Approved with problems",
    "changes_requested": "Changes requested",
    "accepted": "Accepted as known issue",
    "checked_by_hand": "Checked by hand",
    "disputed": "Result disputed",
    "merged_without_approval": "Merged without approval",
    "criteria_confirmed": "Criteria confirmed",
    "share_viewed": "Share link opened",
}
LIMIT = 500


def _pr_link(host, repo, number, html_url) -> str | None:
    if html_url:
        return html_url
    if not repo or not number:
        return None
    return (f"https://github.com/{repo}/pull/{number}" if host == "github"
            else f"https://bitbucket.org/{repo}/pull-requests/{number}")


async def entries(installation_id: str, *, days: int = 30, project: str | None = None,
                  person: str | None = None, kind: str | None = None) -> list[dict]:
    since = datetime.now(UTC) - timedelta(days=days)
    proj = (project or "").strip().upper() or None
    rows: list[dict] = []
    async with db.pool.connection() as conn:
        # Approvals and change requests, with the run they were given on.
        for (at, decision, reason, who, commit, key, number, repo, host, html_url, run_id,
             failed, unverified, total) in await (await conn.execute(
                """select a.created_at, a.decision, a.reason, a.account_id, a.commit_sha,
                          p.issue_key, p.pr_number, p.repo_full_name, p.host, p.html_url,
                          a.run_id,
                          (select count(*) from criterion_results c
                            where c.run_id = a.run_id and c.status = 'failed'),
                          (select count(*) from criterion_results c
                            where c.run_id = a.run_id and c.status = 'could_not_verify'),
                          (select count(*) from criterion_results c where c.run_id = a.run_id)
                   from approvals a join pull_requests p on p.id = a.pull_request_id
                   where p.jira_installation = %s and a.created_at >= %s
                   order by a.created_at desc limit %s""",
                (installation_id, since, LIMIT))).fetchall():
            k = ("changes_requested" if decision == "changes_requested"
                 else "approved_anyway" if (failed or unverified) else "approved")
            evidence = (f"{total - failed - unverified} of {total} passed"
                        + (f", {failed} failed" if failed else "")
                        + (f", {unverified} not verified" if unverified else "")) if total else \
                "No checks"
            rows.append({"at": at, "kind": k, "issueKey": key, "who": who,
                         "detail": reason or "", "evidence": evidence,
                         "pullRequest": f"#{number}" if number else None,
                         "prUrl": _pr_link(host, repo, number, html_url),
                         "commit": (commit or "")[:7], "runId": str(run_id) if run_id else None})
        # Notes on single checks: accepted known issues, checks by hand, disputes.
        for at, note_kind, body, who, key, position, criterion, run_id, commit in await (
                await conn.execute(
                    """select n.created_at, n.kind, n.body, n.account_id, r.issue_key,
                              n.position, c.criterion, r.id, r.commit_sha
                       from criterion_notes n join runs r on r.id = n.run_id
                       left join criterion_results c on c.run_id = n.run_id
                            and c.position = n.position
                       where r.installation_id = %s and n.created_at >= %s
                         and n.kind in ('known_issue', 'checked', 'wrong')
                       order by n.created_at desc limit %s""",
                    (installation_id, since, LIMIT))).fetchall():
            k = {"known_issue": "accepted", "checked": "checked_by_hand",
                 "wrong": "disputed"}[note_kind]
            rows.append({"at": at, "kind": k, "issueKey": key, "who": who,
                         "detail": body or "", "evidence": f"Criterion {position}: {criterion}"
                         if criterion else f"Criterion {position}", "pullRequest": None,
                         "prUrl": None, "commit": (commit or "")[:7], "runId": str(run_id)})
        # Merges with no finished run or no approval on the last commit.
        for at, key, number, repo, host, html_url, commit, tested, approved in await (
                await conn.execute(
                    """select p.updated_at, p.issue_key, p.pr_number, p.repo_full_name, p.host,
                              p.html_url, p.head_commit,
                              exists(select 1 from runs r where r.pull_request_id = p.id
                                       and r.commit_sha = p.head_commit
                                       and r.state = 'finished'),
                              exists(select 1 from approvals a where a.pull_request_id = p.id
                                       and a.commit_sha = p.head_commit
                                       and a.decision = 'approved')
                       from pull_requests p
                       where p.jira_installation = %s and p.state = 'merged'
                         and p.updated_at >= %s and p.issue_key is not null
                       order by p.updated_at desc limit %s""",
                    (installation_id, since, LIMIT))).fetchall():
            if tested and approved:
                continue
            rows.append({"at": at, "kind": "merged_without_approval", "issueKey": key,
                         "who": None,
                         "detail": "No finished test run on the last commit" if not tested
                         else "Tested, but nobody approved the last commit",
                         "evidence": "", "pullRequest": f"#{number}",
                         "prUrl": _pr_link(host, repo, number, html_url),
                         "commit": (commit or "")[:7], "runId": None})
        # Criteria confirmed after TestNinja asked for them.
        for at, key, who, answer in await (await conn.execute(
                """select answered_at, issue_key, answered_by, answer from questions
                   where installation_id = %s and kind = 'criteria' and state = 'answered'
                     and answered_at >= %s order by answered_at desc limit %s""",
                (installation_id, since, LIMIT))).fetchall():
            n = len((answer or {}).get("criteria") or [])
            rows.append({"at": at, "kind": "criteria_confirmed", "issueKey": key, "who": who,
                         "detail": f"{n} acceptance {'criterion' if n == 1 else 'criteria'}",
                         "evidence": "", "pullRequest": None, "prUrl": None, "commit": "",
                         "runId": None})
        # Share links opened by people outside Jira.
        for at, key, creator, hint in await (await conn.execute(
                """select v.viewed_at, l.issue_key, l.created_by, l.hint
                   from share_views v join share_links l on l.id = v.link_id
                   where l.installation_id = %s and v.viewed_at >= %s
                   order by v.viewed_at desc limit %s""",
                (installation_id, since, LIMIT))).fetchall():
            rows.append({"at": at, "kind": "share_viewed", "issueKey": key, "who": creator,
                         "detail": f"Link …{hint} (shared by this person)", "evidence": "",
                         "pullRequest": None, "prUrl": None, "commit": "", "runId": None})
    out = [r for r in rows
           if (not proj or (r["issueKey"] or "").split("-")[0].upper() == proj)
           and (not person or r["who"] == person)
           and (not kind or r["kind"] == kind)]
    out.sort(key=lambda r: r["at"], reverse=True)
    for r in out:
        r["kindLabel"] = KINDS[r["kind"]]
        r["at"] = r["at"].isoformat()
    return out[:LIMIT]


class AuditQuery(BaseModel):
    days: int = Field(default=30, ge=1, le=365)
    project: str | None = Field(default=None, max_length=20)
    person: str | None = Field(default=None, max_length=128)
    kind: Literal[tuple(KINDS)] | None = None          # type: ignore[valid-type]


@router.post("/forge/jira/audit")
async def audit(body: AuditQuery, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    rows = await entries(ctx.installation_id, days=body.days, project=body.project,
                         person=body.person, kind=body.kind)
    summary = {k: sum(1 for r in rows if r["kind"] == k) for k in KINDS}
    return {"entries": rows, "counts": summary, "kinds": KINDS, "site": ctx.site_url}


def _sign(text: str) -> str:
    from .sharing import _sign as sign
    return sign(f"audit:{text}")


@router.post("/forge/jira/audit/export")
async def export_link(body: AuditQuery,
                      ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """A link to the log as CSV, good for ten minutes (opened by the browser, so no token)."""
    from urllib.parse import urlencode
    from .previews import public_url
    until = int(time.time()) + 600
    params = {"i": ctx.installation_id, "d": body.days, "p": body.project or "",
              "u": body.person or "", "k": body.kind or "", "e": until}
    payload = "|".join(str(params[x]) for x in ("i", "d", "p", "u", "k", "e"))
    params["s"] = _sign(payload)
    return {"url": f"{public_url()}/audit.csv?{urlencode(params)}"}


@router.get("/audit.csv")
async def export_csv(i: str, d: int, e: int, s: str, p: str = "", u: str = "",
                     k: str = "") -> Response:
    payload = "|".join(str(x) for x in (i, d, p, u, k, e))
    if e < time.time() or not hmac.compare_digest(s, _sign(payload)):
        raise HTTPException(404)
    if k and k not in KINDS:
        raise HTTPException(404)
    rows = await entries(i, days=max(1, min(d, 365)), project=p or None, person=u or None,
                         kind=k or None)
    async with db.pool.connection() as conn:
        site = ((await (await conn.execute(
            "select site_url from installations where installation_id = %s",
            (i,))).fetchone() or [""])[0] or "").rstrip("/")
    names = await _names(i, {r["who"] for r in rows if r["who"]})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["When (UTC)", "What", "Work item", "Who", "Reason or note", "Evidence",
                "Pull request", "Commit", "Work item link", "Pull request link"])
    for r in rows:
        w.writerow([r["at"][:19].replace("T", " "), r["kindLabel"], r["issueKey"] or "",
                    names.get(r["who"], r["who"] or ""), r["detail"], r["evidence"],
                    r["pullRequest"] or "", r["commit"],
                    f"{site}/browse/{r['issueKey']}" if site and r["issueKey"]
                    and not r["issueKey"].startswith("page:") else "", r["prUrl"] or ""])
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition":
                             f'attachment; filename="testninja-approvals-{stamp}.csv"',
                             "Cache-Control": "no-store"})


async def _names(installation_id: str, ids: set[str]) -> dict[str, str]:
    """Display names for the CSV (the panel shows names itself)."""
    if not ids:
        return {}
    from .reports import site
    cloud_id, token, _ = await site(installation_id)
    if not cloud_id or not token:
        return {}
    from .jira import JiraClient
    jira = JiraClient(cloud_id, token)
    out: dict[str, str] = {}
    for chunk in [list(ids)[i:i + 50] for i in range(0, len(ids), 50)]:
        try:
            data = await jira.get("/rest/api/3/user/bulk", accountId=chunk, maxResults=50)
            for u in data.get("values") or []:
                out[u["accountId"]] = u.get("displayName") or u["accountId"]
        except Exception:  # noqa: BLE001  (ids are better than nothing)
            pass
    return out
