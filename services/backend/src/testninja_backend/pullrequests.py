"""Pull requests: Bitbucket events in, runs started, one comment kept current, merge check out.

Flow for a pull request:
  1. A PR event (created, updated, new commit) or a build status arrives from the Bitbucket app.
  2. TestNinja finds the Jira work item key in the branch name or title, and the preview from the
     commit's build statuses, then from PR comments, then from the PR description.
  3. Waiting states, in order: no linked Jira site, no work item key, draft, waiting for preview.
     Otherwise one run per head commit is started against that preview.
  4. A new commit marks earlier runs outdated; approvals are bound to a commit, so they no
     longer count.
  5. One PR comment is created once and then edited in place with the current state.
  6. The merge check passes only when the current head commit is approved.

Tokens: Forge sends a short-lived app token with every invocation. The latest one per
installation is kept (installations.system_token) so that an event from one product can call
the other; scheduled triggers refresh them.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from typing import Annotated
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import db
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens
from .summary import counts, summary_sentence

log = logging.getLogger("testninja.pullrequests")
router = APIRouter()

ISSUE_KEY = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Z0-9_]{1,9}-\d{1,7})(?![A-Za-z0-9])")
PREVIEW_HOSTS = re.compile(r"\.(vercel\.app|netlify\.app|onrender\.com|pages\.dev|"
                           r"fly\.dev|up\.railway\.app|amplifyapp\.com|web\.app)$", re.I)
URL = re.compile(r"https?://[^\s<>()\[\]\"'`]+")
BITBUCKET_API = os.environ.get("TESTNINJA_BITBUCKET_API", "https://api.atlassian.com/ex/bitbucket")
_background: set[asyncio.Task] = set()


def in_background(coro) -> None:
    """Run work after answering Forge (events must be answered within 5 seconds)."""
    task = asyncio.create_task(coro)
    _background.add(task)
    task.add_done_callback(lambda t: (_background.discard(t),
                                      t.exception() and log.error("background task failed",
                                                                  exc_info=t.exception())))


# ---------------------------------------------------------------- pure helpers

def find_issue_key(*texts: str | None) -> str | None:
    """First Jira key in the branch name, then the title. Branch names are often lower case
    (feature/kan-3-search), so each text is also tried upper-cased."""
    for text in texts:
        if not text:
            continue
        m = ISSUE_KEY.search(text) or ISSUE_KEY.search(text.upper())
        if m:
            return m.group(1)
    return None


def find_preview(statuses: list[dict], comments: list[str], description: str | None) -> str | None:
    """Preview address from build statuses, then comments, then the PR description."""
    for st in statuses:
        if (st.get("state") or "").upper() not in ("SUCCESSFUL", "SUCCESS", ""):
            continue
        for url in [st.get("url") or ""] + URL.findall(st.get("description") or ""):
            host = urlparse(url).hostname or ""
            if PREVIEW_HOSTS.search(host):
                return url.rstrip(").,")
    for text in list(reversed(comments)) + [description or ""]:
        for url in URL.findall(text):
            host = urlparse(url).hostname or ""
            if PREVIEW_HOSTS.search(host) and not host.startswith("vercel.com"):
                return url.rstrip(").,")
    return None


def merge_status(pr: dict, run: dict | None, approval: dict | None) -> tuple[str, bool]:
    """Plain status text for the PR, and whether the merge check passes."""
    short = (pr.get("head_commit") or "")[:7]
    if pr.get("blocked_reason"):
        return pr["blocked_reason"], False
    if pr.get("draft"):
        return "Pull request is a draft", False
    if not pr.get("preview_url"):
        return "Waiting for preview", False
    if not run:
        return "Queued", False
    if run["state"] in ("queued", "running"):
        return "Testing", False
    if approval and approval["decision"] == "approved":
        return f"Approved for commit {short}", True
    if approval and approval["decision"] == "changes_requested":
        return f"Changes requested on commit {short}", False
    if run["state"] == "error":
        return "The test run did not finish", False
    return "Awaiting approval", False


# ---------------------------------------------------------------- tokens and clients

async def remember(ctx: ForgeContext, tokens: ForgeTokens) -> None:
    """Record the installation and the latest app token Forge sent with this invocation."""
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into installations (installation_id, app_environment, cloud_id, site_url,
                                          product, workspace_uuid, system_token, token_seen_at)
               values (%s, %s, %s, %s, %s, %s, %s, case when %s::text is null then null else now() end)
               on conflict (installation_id) do update
                 set last_seen_at = now(),
                     cloud_id = coalesce(excluded.cloud_id, installations.cloud_id),
                     site_url = coalesce(excluded.site_url, installations.site_url),
                     product = excluded.product,
                     workspace_uuid = coalesce(excluded.workspace_uuid, installations.workspace_uuid),
                     system_token = coalesce(excluded.system_token, installations.system_token),
                     token_seen_at = coalesce(excluded.token_seen_at, installations.token_seen_at)""",
            (ctx.installation_id, ctx.environment_type, ctx.cloud_id, ctx.site_url, ctx.product,
             ctx.workspace_id, tokens.system, tokens.system))


class BitbucketClient:
    def __init__(self, workspace_uuid: str, token: str):
        if not token:
            raise RuntimeError("No Bitbucket app token yet; it arrives with the next event")
        self.base = f"{BITBUCKET_API}/{workspace_uuid}/2.0/repositories/{workspace_uuid}"
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    async def _req(self, method: str, path: str, **kw) -> dict:
        async with httpx.AsyncClient(timeout=20) as http:
            r = await http.request(method, self.base + path, headers=self.headers, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"Bitbucket answered {r.status_code} for {method} {path}: "
                               f"{r.text[:300]}")
        return r.json() if r.content else {}

    async def pull_request(self, repo: str, number: int) -> dict:
        return await self._req("GET", f"/{repo}/pullrequests/{number}")

    async def statuses(self, repo: str, commit: str) -> list[dict]:
        return (await self._req("GET", f"/{repo}/commit/{commit}/statuses",
                                params={"pagelen": 50})).get("values", [])

    async def comments(self, repo: str, number: int) -> list[dict]:
        return (await self._req("GET", f"/{repo}/pullrequests/{number}/comments",
                                params={"pagelen": 100})).get("values", [])

    async def put_comment(self, repo: str, number: int, raw: str, comment_id: str | None) -> str:
        body = {"content": {"raw": raw}}
        if comment_id:
            try:
                await self._req("PUT", f"/{repo}/pullrequests/{number}/comments/{comment_id}",
                                json=body)
                return comment_id
            except RuntimeError as err:  # deleted by someone: post a new one
                log.warning("comment update failed, posting a new one: %s", err)
        made = await self._req("POST", f"/{repo}/pullrequests/{number}/comments", json=body)
        return str(made.get("id"))


async def token_for(conn, installation_id: str | None) -> str | None:
    if not installation_id:
        return None
    row = await (await conn.execute(
        "select system_token from installations where installation_id = %s",
        (installation_id,))).fetchone()
    return row[0] if row else None


# ---------------------------------------------------------------- Forge routes: Bitbucket app

@router.post("/forge/token-refresh")
async def token_refresh(ctx: Annotated[ForgeContext, Depends(forge_context)],
                        tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Scheduled trigger in both apps: keeps a fresh app token on file."""
    await remember(ctx, tokens)
    return {"ok": True}


@router.post("/forge/bitbucket/events")
async def bitbucket_event(request: Request,
                          ctx: Annotated[ForgeContext, Depends(forge_context)],
                          tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Pull request and build status events from the Bitbucket app (answered at once)."""
    await remember(ctx, tokens)
    event = await request.json()
    kind = event.get("eventType", "")
    workspace = (event.get("workspace") or {}).get("uuid") or ctx.workspace_id
    repo = (event.get("repository") or {}).get("uuid")
    if "pullrequest" in kind and "comment" not in kind and event.get("pullrequest"):
        pr = event["pullrequest"]
        in_background(on_pull_request(ctx.installation_id, workspace, repo, int(pr["id"]), kind))
    elif "build-status" in kind and event.get("buildStatus"):
        commit = ((event["buildStatus"].get("commit") or {}).get("hash") or "")
        in_background(on_build_status(ctx.installation_id, repo, commit))
    elif "pullrequest-comment" in kind and event.get("pullrequest"):
        # A preview bot (Vercel, Netlify) may post the preview address as a comment.
        in_background(on_pull_request(ctx.installation_id, workspace, repo,
                                      int(event["pullrequest"]["id"]), kind))
    return {"ok": True}


async def on_pull_request(bb_installation: str, workspace: str, repo: str, number: int,
                          kind: str) -> None:
    async with db.pool.connection() as conn:
        token = await token_for(conn, bb_installation)
        link = await (await conn.execute(
            "select linked_jira_installation from installations where installation_id = %s",
            (bb_installation,))).fetchone()
    bb = BitbucketClient(workspace, token)
    data = await bb.pull_request(repo, number)
    state = {"MERGED": "merged", "DECLINED": "declined", "SUPERSEDED": "declined"}.get(
        data.get("state", "OPEN"), "open")
    head = ((data.get("source") or {}).get("commit") or {}).get("hash")
    branch = ((data.get("source") or {}).get("branch") or {}).get("name")
    repo_info = (data.get("destination") or {}).get("repository") or {}
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """insert into pull_requests (host, host_installation, jira_installation,
                                          workspace_uuid, repo_uuid, repo_slug, repo_full_name,
                                          pr_number, title, author_account_id, source_branch,
                                          head_commit, state, draft, issue_key)
               values ('bitbucket', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (host, repo_uuid, pr_number) do update set
                 jira_installation = excluded.jira_installation, title = excluded.title,
                 source_branch = excluded.source_branch, head_commit = excluded.head_commit,
                 state = excluded.state, draft = excluded.draft, issue_key = excluded.issue_key,
                 repo_full_name = excluded.repo_full_name, updated_at = now(),
                 preview_url = case when pull_requests.head_commit = excluded.head_commit
                                    then pull_requests.preview_url end
               returning id, (xmax = 0) as inserted""",
            (bb_installation, link[0] if link else None, workspace, repo,
             repo_info.get("name"), repo_info.get("full_name"), number, data.get("title"),
             (data.get("author") or {}).get("account_id"), branch, head, state,
             bool(data.get("draft")), find_issue_key(branch, data.get("title"))))).fetchone()
        pr_id = str(row[0])
        # A new commit makes earlier results outdated (approvals are per commit already).
        await conn.execute(
            """update runs set outdated = true
               where pull_request_id = %s and coalesce(commit_sha, '') <> %s""", (pr_id, head))
    await sync(pr_id, description=data.get("description") or data.get("summary", {}).get("raw"))


async def on_build_status(bb_installation: str, repo: str, commit: str) -> None:
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select id from pull_requests where host_installation = %s and repo_uuid = %s
               and state = 'open' and head_commit like %s""",
            (bb_installation, repo, (commit[:12] or "x") + "%"))).fetchall()
    for (pr_id,) in rows:
        await sync(str(pr_id))


async def sync(pr_id: str, description: str | None = None) -> None:
    """Bring one PR up to date: preview, run for the head commit, comment."""
    from .runs import insert_and_launch, read_ticket_with
    async with db.pool.connection() as conn:
        pr = await load_pr(conn, pr_id)
        if not pr or pr["state"] != "open":
            if pr:
                await update_comment(conn, pr)
            return
        bb_token = await token_for(conn, pr["host_installation"])
        bb = BitbucketClient(pr["workspace_uuid"], bb_token)
        if not pr["preview_url"] and pr["head_commit"]:
            statuses = await bb.statuses(pr["repo_uuid"], pr["head_commit"])
            comments = [((c.get("content") or {}).get("raw") or "")
                        for c in await bb.comments(pr["repo_uuid"], pr["pr_number"])
                        if str(c.get("id")) != (pr["comment_id"] or "")]
            preview = find_preview(statuses, comments, description)
            if preview:
                await conn.execute("update pull_requests set preview_url = %s where id = %s",
                                   (preview, pr_id))
                pr["preview_url"] = preview
        blocked = None
        if not pr["jira_installation"]:
            blocked = "Workspace not connected to a Jira site"
        elif not pr["issue_key"]:
            blocked = "No Jira work item key in the branch name or title"
        pr["blocked_reason"] = blocked
        if not blocked and not pr["draft"] and pr["preview_url"]:
            existing = await (await conn.execute(
                "select id from runs where pull_request_id = %s and commit_sha = %s limit 1",
                (pr_id, pr["head_commit"]))).fetchone()
            if not existing:
                jira = await (await conn.execute(
                    "select cloud_id, system_token from installations where installation_id = %s",
                    (pr["jira_installation"],))).fetchone()
                try:
                    ticket = await read_ticket_with(jira[0], jira[1], pr["issue_key"])
                except Exception as err:
                    log.warning("could not read %s: %s", pr["issue_key"], err)
                    pr["blocked_reason"] = f"Could not read {pr['issue_key']} from Jira"
                    ticket = None
                if ticket and not ticket["criteria"]:
                    pr["blocked_reason"] = f"{pr['issue_key']} has no acceptance criteria"
                elif ticket:
                    account = await (await conn.execute(
                        """select id from test_accounts where installation_id = %s
                           order by is_default desc, created_at limit 1""",
                        (pr["jira_installation"],))).fetchone()
                    await insert_and_launch(
                        conn, installation_id=pr["jira_installation"], issue_key=pr["issue_key"],
                        ticket=ticket, preview=pr["preview_url"], criteria=ticket["criteria"][:20],
                        trigger="pr", triggered_by=None, viewport="desktop",
                        account_id=str(account[0]) if account else None,
                        pr={"id": pr_id, "host": "bitbucket", "repo": pr["repo_full_name"],
                            "number": pr["pr_number"], "commit": pr["head_commit"]})
        await update_comment(conn, pr)


async def load_pr(conn, pr_id: str) -> dict | None:
    cur = await conn.execute("select * from pull_requests where id = %s", (pr_id,))
    row = await cur.fetchone()
    return dict(zip([c.name for c in cur.description], row)) if row else None


async def pr_state(conn, pr: dict) -> dict:
    """Current run and approval for the head commit, plus earlier rounds."""
    cur = await conn.execute(
        """select id, state, summary, commit_sha, created_at from runs
           where pull_request_id = %s order by created_at desc""", (pr["id"],))
    runs = [dict(zip([c.name for c in cur.description], r)) for r in await cur.fetchall()]
    current = next((r for r in runs if r["commit_sha"] == pr["head_commit"]), None)
    results = []
    if current:
        results = [dict(zip(("position", "criterion", "status"), r)) for r in await (await conn.execute(
            """select position, criterion, status from criterion_results where run_id = %s
               order by position""", (current["id"],))).fetchall()]
    cur = await conn.execute(
        """select decision, reason, account_id, created_at, commit_sha from approvals
           where pull_request_id = %s and commit_sha = %s order by created_at desc limit 1""",
        (pr["id"], pr["head_commit"]))
    row = await cur.fetchone()
    approval = dict(zip([c.name for c in cur.description], row)) if row else None
    status, passes = merge_status(pr, current, approval)
    return {"current": current, "results": results, "approval": approval, "status": status,
            "passes": passes, "earlier": [r for r in runs if r is not current][:5]}


ICON = {"passed": "✅", "failed": "❌", "could_not_verify": "⚠️", "not_tested": "➖",
        "overridden": "☑️", "pending": "⏳"}


def render_comment(pr: dict, st: dict, site_url: str | None) -> str:
    key = pr.get("issue_key")
    link = f"[{key}]({site_url.rstrip('/')}/browse/{key})" if key and site_url else (key or "")
    lines = [f"**TestNinja: {st['status']}**", ""]
    run = st["current"]
    if run and run["state"] in ("finished", "error"):
        lines += [summary_sentence(st["results"], run["state"]), ""]
    if st["results"]:
        lines += ["| | Criterion | Result |", "|---|---|---|"]
        for r in st["results"]:
            label = {"passed": "Passed", "failed": "Failed", "could_not_verify": "Could not verify",
                     "not_tested": "Not tested", "overridden": "Accepted",
                     "pending": "Testing" if run and run["state"] in ("queued", "running")
                     else "Waiting"}.get(r["status"], r["status"])
            text = r["criterion"].replace("|", "\\|")
            lines.append(f"| {ICON.get(r['status'], '')} | {text} | {label} |")
        lines.append("")
    detail = []
    if link:
        detail.append(f"Work item {link}")
    if pr.get("head_commit"):
        detail.append(f"commit `{pr['head_commit'][:7]}`")
    if pr.get("preview_url"):
        detail.append(f"preview {pr['preview_url']}")
    if detail:
        lines.append(", ".join(detail).capitalize() if not link else ", ".join(detail))
    if st["approval"]:
        a = st["approval"]
        verb = "Approved" if a["decision"] == "approved" else "Changes requested"
        lines.append(f"{verb} in Jira" + (f": {a['reason']}" if a.get("reason") else "."))
    elif run and run["state"] == "finished":
        lines.append(f"Review the results and the recording on {link or 'the Jira work item'}, "
                     "then approve or request changes there.")
    if st["earlier"]:
        lines += ["", "Earlier rounds:"]
        for r in st["earlier"]:
            lines.append(f"- `{(r['commit_sha'] or '')[:7]}`: {r['summary'] or r['state']} "
                         "(outdated)")
    return "\n".join(lines)


async def update_comment(conn, pr: dict) -> None:
    try:
        st = await pr_state(conn, pr)
        site = None
        if pr.get("jira_installation"):
            row = await (await conn.execute(
                "select site_url from installations where installation_id = %s",
                (pr["jira_installation"],))).fetchone()
            site = row[0] if row else None
        token = await token_for(conn, pr["host_installation"])
        bb = BitbucketClient(pr["workspace_uuid"], token)
        comment_id = await bb.put_comment(pr["repo_uuid"], pr["pr_number"],
                                          render_comment(pr, st, site), pr.get("comment_id"))
        if comment_id != pr.get("comment_id"):
            await conn.execute("update pull_requests set comment_id = %s where id = %s",
                               (comment_id, pr["id"]))
    except Exception:
        log.exception("could not update the PR comment for %s", pr.get("id"))


async def on_run_finished(run_id: str) -> None:
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select pull_request_id from runs where id = %s", (run_id,))).fetchone()
        if row and row[0]:
            pr = await load_pr(conn, str(row[0]))
            if pr:
                pr["blocked_reason"] = None
                await update_comment(conn, pr)


class MergeCheck(BaseModel):
    workspace: dict | None = None
    repository: dict | None = None
    pullrequest: dict | None = None
    trigger: dict | None = None


@router.post("/forge/bitbucket/merge-check")
async def merge_check(body: MergeCheck, ctx: Annotated[ForgeContext, Depends(forge_context)],
                      tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Passes only when the pull request's current commit is approved in Jira."""
    await remember(ctx, tokens)
    repo = (body.repository or {}).get("uuid")
    number = int((body.pullrequest or {}).get("id") or 0)
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select id from pull_requests where host = 'bitbucket' and repo_uuid = %s
               and pr_number = %s""", (repo, number))
        row = await cur.fetchone()
        if not row:
            return {"success": False, "message": "TestNinja has not seen this pull request yet. "
                                                 "Push a commit or wait a moment."}
        pr = await load_pr(conn, str(row[0]))
        # The merge check can arrive before the update event: refresh the head commit.
        try:
            bb = BitbucketClient(pr["workspace_uuid"], tokens.system or
                                 await token_for(conn, pr["host_installation"]))
            data = await bb.pull_request(repo, number)
            head = ((data.get("source") or {}).get("commit") or {}).get("hash")
            if head and head != pr["head_commit"]:
                pr["head_commit"] = head
                pr["preview_url"] = None
        except Exception as err:
            log.warning("merge check could not refresh the PR: %s", err)
        if not pr["issue_key"] or not pr["jira_installation"]:
            return {"success": True, "message": "No Jira work item linked; TestNinja does not "
                                                "block this merge."}
        st = await pr_state(conn, pr)
    return {"success": st["passes"], "message": f"TestNinja: {st['status']}"}


# ---------------------------------------------------------------- Forge routes: Jira app

async def prs_for_issue(conn, installation_id: str, issue_key: str) -> list[dict]:
    cur = await conn.execute(
        """select * from pull_requests where jira_installation = %s and issue_key = %s
           order by (state = 'open') desc, updated_at desc limit 5""",
        (installation_id, issue_key))
    cols = [c.name for c in cur.description]
    out = []
    for row in await cur.fetchall():
        pr = dict(zip(cols, row))
        st = await pr_state(conn, pr)
        out.append({
            "id": str(pr["id"]), "host": pr["host"], "repo": pr["repo_full_name"] or pr["repo_slug"],
            "number": pr["pr_number"], "title": pr["title"], "branch": pr["source_branch"],
            "commit": pr["head_commit"], "state": pr["state"], "draft": pr["draft"],
            "previewUrl": pr["preview_url"], "authorAccountId": pr["author_account_id"],
            "status": st["status"], "mergeAllowed": st["passes"],
            "currentRunId": str(st["current"]["id"]) if st["current"] else None,
            "approval": {"decision": st["approval"]["decision"],
                         "reason": st["approval"]["reason"],
                         "accountId": st["approval"]["account_id"],
                         "at": st["approval"]["created_at"].isoformat()}
            if st["approval"] else None,
            "url": f"https://bitbucket.org/{pr['repo_full_name']}/pull-requests/{pr['pr_number']}"
            if pr["host"] == "bitbucket" and pr["repo_full_name"] else None,
        })
    return out


class Decision(BaseModel):
    pullRequestId: str
    decision: str = Field(pattern="^(approved|changes_requested)$")
    reason: str | None = Field(default=None, max_length=2000)


@router.post("/forge/jira/review")
async def review(body: Decision, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Approve or request changes for the pull request's current commit, from the work item."""
    async with db.pool.connection() as conn:
        pr = await load_pr(conn, body.pullRequestId)
        if not pr or pr["jira_installation"] != ctx.installation_id:
            raise HTTPException(404, {"error": "Pull request not found"})
        if pr["author_account_id"] and pr["author_account_id"] == ctx.account_id:
            raise HTTPException(403, {"error": "The author of a pull request cannot approve it."})
        st = await pr_state(conn, pr)
        run = st["current"]
        if not run or run["state"] in ("queued", "running"):
            raise HTTPException(409, {"error": "Wait for the test run on the current commit to "
                                               "finish."})
        c = counts(st["results"])
        if (body.decision == "approved" and (c["failed"] or c["could_not_verify"])
                and not (body.reason or "").strip()):
            raise HTTPException(400, {"error": "Some criteria did not pass. Say why you are "
                                               "approving anyway."})
        if body.decision == "changes_requested" and not (body.reason or "").strip():
            raise HTTPException(400, {"error": "Say what needs to change."})
        await conn.execute(
            """insert into approvals (pull_request_id, commit_sha, run_id, decision, reason,
                                      account_id)
               values (%s, %s, %s, %s, %s, %s)""",
            (pr["id"], pr["head_commit"], run["id"], body.decision,
             (body.reason or "").strip() or None, ctx.account_id))
        pr["blocked_reason"] = None
        await update_comment(conn, pr)
        return {"pullRequests": await prs_for_issue(conn, ctx.installation_id, pr["issue_key"])}


@router.post("/forge/settings/bitbucket/list")
async def bitbucket_list(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select installation_id, workspace_uuid, workspace_slug, linked_jira_installation,
                      last_seen_at from installations where product = 'bitbucket'
                 and (linked_jira_installation is null or linked_jira_installation = %s)
               order by last_seen_at desc""", (ctx.installation_id,))
        rows = await cur.fetchall()
    return {"workspaces": [{"installationId": r[0], "workspaceUuid": r[1], "name": r[2] or r[1],
                            "linked": r[3] == ctx.installation_id,
                            "lastSeenAt": r[4].isoformat()} for r in rows]}


class LinkWorkspace(BaseModel):
    installationId: str
    link: bool = True


@router.post("/forge/settings/bitbucket/link")
async def bitbucket_link(body: LinkWorkspace,
                         ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .accounts import require_settings
    require_settings(ctx)
    async with db.pool.connection() as conn:
        await conn.execute(
            """update installations set linked_jira_installation = %s
               where installation_id = %s and product = 'bitbucket'
                 and (linked_jira_installation is null or linked_jira_installation = %s)""",
            (ctx.installation_id if body.link else None, body.installationId,
             ctx.installation_id))
        await conn.execute(
            """update pull_requests set jira_installation = %s where host_installation = %s""",
            (ctx.installation_id if body.link else None, body.installationId))
    return await bitbucket_list(ctx)
