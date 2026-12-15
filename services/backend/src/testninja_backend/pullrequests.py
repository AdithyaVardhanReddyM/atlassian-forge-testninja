"""Pull requests: Bitbucket events in, runs started, one comment kept current, merge check out.

Flow for a pull request:
  1. A PR event (created, updated, new commit) or a build status arrives from the Bitbucket app.
  2. TestNinja finds the Jira work item key in the branch name or title, and where the commit is
     running (previews.discover: the TestNinja pipeline step, build statuses, Vercel, address
     rules, then links in comments and the description).
  3. Waiting states, in order: no linked Jira site, no work item key, draft, waiting for preview
     (or preview build failed), with a note saying what was found and what to change.
     Otherwise one run per head commit is started against that preview.
  4. A new commit marks earlier runs outdated; approvals are bound to a commit, so they no
     longer count.
  5. One PR comment is created once and then edited in place with the current state.
  6. The merge check passes only when the current head commit is approved.
  7. When a run on a pull request has failures, the failed criteria are tried again on the
     branch it merges into (a baseline run). A failure that also happens there was not caused
     by the pull request: it is labelled so, and approving over it needs no reason.

Comment commands: a line starting with /testninja in a PR comment re-runs the current commit,
with the rest of the line passed to the tester as instructions ("/testninja re-run on a
phone"); "/testninja help" lists them. TestNinja replies under the command.

Tokens: Forge sends a short-lived app token with every invocation. The latest one per
installation is kept (installations.system_token) so that an event from one product can call
the other; scheduled triggers refresh them.
"""

from __future__ import annotations

import asyncio
import html
import logging
import os
import re
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import db, previews
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens
from .summary import counts, summary_sentence

log = logging.getLogger("testninja.pullrequests")
router = APIRouter()

ISSUE_KEY = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Z0-9_]{1,9}-\d{1,7})(?![A-Za-z0-9])")
COMMAND = re.compile(r"^[ \t]*/testninja\b(.*)$", re.I | re.M)
RERUN_WORDS = ("re-run", "rerun", "retest", "re-test", "run", "test", "again")
TAG = re.compile(r"<[^>]+>")
SCREEN_ONLY = re.compile(r"\b(on|in|with|using)?\s*(a|an|the)?\s*(phone|mobile|tablet|ipad)"
                         r"([- ]sized)?(\s+(screen|size|viewport))?\b")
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


def comment_text(comment: dict) -> str:
    """Plain text of a comment: Forge events carry HTML, the REST API carries markdown."""
    raw = (comment.get("content") or {}).get("raw")
    if raw is not None:
        return raw
    value = ((comment.get("html") or {}).get("content") or {}).get("value") or ""
    value = re.sub(r"<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", value, flags=re.I)
    return html.unescape(TAG.sub("", value))


def parse_command(text: str) -> dict | None:
    """A /testninja command in a comment, or None. Everything after the command word is passed
    to the tester as instructions; a phone or tablet mentioned there sets the screen size."""
    m = COMMAND.search(text or "")
    if not m:
        return None
    rest = m.group(1).strip()
    first, _, after = rest.partition(" ")
    word = first.lower().strip(":,.!")
    if word in ("help", "?"):
        return {"action": "help"}
    if word in RERUN_WORDS:
        rest = after.strip()
    low = rest.lower()
    viewport = ("phone" if re.search(r"\b(phone|mobile)\b", low)
                else "tablet" if re.search(r"\b(tablet|ipad)\b", low) else "desktop")
    # "on a phone" alone only sets the screen size; it is not an instruction for the tester.
    if not SCREEN_ONLY.sub("", low).strip(" ,.;:!-"):
        rest = ""
    return {"action": "rerun", "steering": rest[:2000] or None, "viewport": viewport}


HELP = ("**TestNinja commands**\n\n"
        "Comment `/testninja re-run` to test the current commit again. Anything after it is "
        "passed to the tester as instructions, for example "
        "`/testninja re-run check the search box with a very long title`. Mention a phone or a "
        "tablet to test on that screen size, as in `/testninja re-run on a phone`.")


def merge_status(pr: dict, run: dict | None, approval: dict | None) -> tuple[str, bool]:
    """Plain status text for the PR, and whether the merge check passes."""
    short = (pr.get("head_commit") or "")[:7]
    if pr.get("blocked_reason"):
        return pr["blocked_reason"], False
    if pr.get("draft"):
        return "Pull request is a draft", False
    if not pr.get("preview_url"):
        return ("Preview build failed" if pr.get("preview_state") == "failed"
                else "Waiting for preview"), False
    if not run:
        return "Queued", False
    if run["state"] in ("queued", "running"):
        return "Testing", False
    if approval and approval["decision"] == "approved":
        by_author = (approval.get("account_id") and
                     approval.get("account_id") == pr.get("author_account_id"))
        return f"Approved {'by its author ' if by_author else ''}for commit {short}", True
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
                                          product, workspace_uuid, system_token, token_seen_at,
                                          api_base_url)
               values (%s, %s, %s, %s, %s, %s, %s, case when %s::text is null then null else now() end,
                       %s)
               on conflict (installation_id) do update
                 set last_seen_at = now(),
                     cloud_id = coalesce(excluded.cloud_id, installations.cloud_id),
                     site_url = coalesce(excluded.site_url, installations.site_url),
                     product = excluded.product,
                     workspace_uuid = coalesce(excluded.workspace_uuid, installations.workspace_uuid),
                     system_token = coalesce(excluded.system_token, installations.system_token),
                     token_seen_at = coalesce(excluded.token_seen_at, installations.token_seen_at),
                     api_base_url = coalesce(excluded.api_base_url, installations.api_base_url)""",
            (ctx.installation_id, ctx.environment_type, ctx.cloud_id, ctx.site_url, ctx.product,
             ctx.workspace_id, tokens.system, tokens.system, ctx.api_base_url))


class BitbucketClient:
    def __init__(self, workspace_uuid: str, token: str, api_base: str | None = None):
        """api_base is the installation's app.apiBaseUrl from the Forge invocation token: Forge
        says to route every product API call through it rather than build the address."""
        if not token:
            raise RuntimeError("No Bitbucket app token yet; it arrives with the next event")
        root = (api_base or f"{BITBUCKET_API}/{workspace_uuid}").rstrip("/")
        self.base = f"{root}/2.0/repositories/{workspace_uuid}"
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


    async def reply(self, repo: str, number: int, parent_id: str | int | None, raw: str) -> None:
        body: dict = {"content": {"raw": raw}}
        if parent_id:
            body["parent"] = {"id": int(parent_id)}
        await self._req("POST", f"/{repo}/pullrequests/{number}/comments", json=body)


async def bitbucket_for(conn, installation_id: str, workspace_uuid: str,
                        token: str | None = None) -> BitbucketClient:
    """A Bitbucket client with the installation's latest token and API base address."""
    row = await (await conn.execute(
        "select system_token, api_base_url from installations where installation_id = %s",
        (installation_id,))).fetchone()
    return BitbucketClient(workspace_uuid, token or (row[0] if row else None),
                           api_base=row[1] if row else None)


# ---------------------------------------------------------------- Forge routes: Bitbucket app

@router.post("/forge/token-refresh")
async def token_refresh(ctx: Annotated[ForgeContext, Depends(forge_context)],
                        tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Scheduled trigger in both apps: keeps a fresh app token on file. In the Jira app it
    also looks again for previews that were not ready, such as a version page that had not yet
    shown the commit."""
    await remember(ctx, tokens)
    if ctx.product == "jira":
        in_background(previews.resync_waiting(ctx.installation_id, limit=10))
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
    if workspace:
        async with db.pool.connection() as conn:
            await conn.execute(
                """update installations set workspace_uuid = coalesce(workspace_uuid, %s)
                   where installation_id = %s""", (workspace, ctx.installation_id))
    if "pullrequest" in kind and "comment" not in kind and event.get("pullrequest"):
        pr = event["pullrequest"]
        in_background(on_pull_request(ctx.installation_id, workspace, repo, int(pr["id"]), kind))
    elif "build-status" in kind and event.get("buildStatus"):
        commit = ((event["buildStatus"].get("commit") or {}).get("hash") or "")
        in_background(on_build_status(ctx.installation_id, repo, commit))
    elif "pullrequest-comment" in kind and event.get("pullrequest"):
        number = int(event["pullrequest"]["id"])
        comment = event.get("comment") or {}
        # selfGenerated: TestNinja's own comments and replies never count as commands.
        cmd = (parse_command(comment_text(comment))
               if "created" in kind and not event.get("selfGenerated") else None)
        if cmd:
            actor = (event.get("actor") or {}).get("accountId")
            in_background(on_command(ctx.installation_id, workspace, repo, number,
                                     comment.get("id"), actor, cmd))
        else:
            # A preview bot (Vercel, Netlify) may post the preview address as a comment.
            in_background(on_pull_request(ctx.installation_id, workspace, repo, number, kind))
    return {"ok": True}


async def on_pull_request(bb_installation: str, workspace: str, repo: str, number: int,
                          kind: str) -> None:
    async with db.pool.connection() as conn:
        bb = await bitbucket_for(conn, bb_installation, workspace)
        link = await (await conn.execute(
            "select linked_jira_installation from installations where installation_id = %s",
            (bb_installation,))).fetchone()
    data = await bb.pull_request(repo, number)
    state = {"MERGED": "merged", "DECLINED": "declined", "SUPERSEDED": "declined"}.get(
        data.get("state", "OPEN"), "open")
    head = ((data.get("source") or {}).get("commit") or {}).get("hash")
    branch = ((data.get("source") or {}).get("branch") or {}).get("name")
    dest = data.get("destination") or {}
    repo_info = dest.get("repository") or {}
    dest_branch = (dest.get("branch") or {}).get("name")
    dest_commit = (dest.get("commit") or {}).get("hash")
    async with db.pool.connection() as conn:
        # The workspace's name for Jira settings: the first part of "testninja1/ninja-tasks".
        if "/" in (repo_info.get("full_name") or ""):
            await conn.execute(
                """update installations set workspace_slug = %s where installation_id = %s""",
                (repo_info["full_name"].split("/")[0], bb_installation))
        row = await (await conn.execute(
            """insert into pull_requests (host, host_installation, jira_installation,
                                          workspace_uuid, repo_uuid, repo_slug, repo_full_name,
                                          pr_number, title, author_account_id, source_branch,
                                          head_commit, state, draft, issue_key,
                                          destination_branch, destination_commit)
               values ('bitbucket', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s, %s)
               on conflict (host, repo_uuid, pr_number) do update set
                 jira_installation = excluded.jira_installation, title = excluded.title,
                 source_branch = excluded.source_branch, head_commit = excluded.head_commit,
                 state = excluded.state, draft = excluded.draft, issue_key = excluded.issue_key,
                 repo_full_name = excluded.repo_full_name, updated_at = now(),
                 destination_branch = excluded.destination_branch,
                 destination_commit = excluded.destination_commit,
                 preview_url = case when pull_requests.head_commit = excluded.head_commit
                                    then pull_requests.preview_url end,
                 preview_source = case when pull_requests.head_commit = excluded.head_commit
                                       then pull_requests.preview_source end,
                 preview_trusted = case when pull_requests.head_commit = excluded.head_commit
                                        then pull_requests.preview_trusted else true end,
                 preview_state = case when pull_requests.head_commit = excluded.head_commit
                                      then pull_requests.preview_state end,
                 preview_note = case when pull_requests.head_commit = excluded.head_commit
                                     then pull_requests.preview_note end
               returning id, (xmax = 0) as inserted""",
            (bb_installation, link[0] if link else None, workspace, repo,
             repo_info.get("name"), repo_info.get("full_name"), number, data.get("title"),
             (data.get("author") or {}).get("account_id"), branch, head, state,
             bool(data.get("draft")), find_issue_key(branch, data.get("title")),
             dest_branch, dest_commit))).fetchone()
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


_sync_locks: dict[str, asyncio.Lock] = {}


async def sync(pr_id: str, description: str | None = None) -> None:
    """Bring one PR up to date: preview, run for the head commit, comment.

    Bitbucket sends several events for one push (updated, build status started, finished...),
    often within a second. One sync at a time per pull request, here and across instances,
    so they cannot each start a run or post a comment for the same commit."""
    async with pr_lock(pr_id) as conn:
        await _sync(conn, pr_id, description)


@asynccontextmanager
async def pr_lock(pr_id: str):
    """One writer at a time per pull request: syncs, commands and finished runs all start
    runs or edit the comment, here and on other instances."""
    lock = _sync_locks.setdefault(pr_id, asyncio.Lock())
    async with lock:
        async with db.pool.connection() as conn:
            await conn.execute("select pg_advisory_lock(hashtext(%s))", (pr_id,))
            try:
                yield conn
            finally:
                await conn.execute("select pg_advisory_unlock(hashtext(%s))", (pr_id,))


async def _sync(conn, pr_id: str, description: str | None) -> None:
    pr = await load_pr(conn, pr_id)
    if not pr or pr["state"] != "open":
        if pr:
            await update_comment(conn, pr)
        return
    bb = await bitbucket_for(conn, pr["host_installation"], pr["workspace_uuid"])
    preview_problem = None
    if not pr["preview_url"] and pr["head_commit"]:
        preview_problem = await find_preview_for(conn, pr, bb, description)
    blocked = None
    if not pr["jira_installation"]:
        blocked = "Workspace not connected to a Jira site"
    elif not pr["issue_key"]:
        blocked = "No Jira work item key in the branch name or title"
    elif preview_problem and not pr["preview_url"]:
        blocked = preview_problem
    pr["blocked_reason"] = blocked
    if not blocked and not pr["draft"] and pr["preview_url"]:
        existing = await (await conn.execute(
            "select id from runs where pull_request_id = %s and commit_sha = %s limit 1",
            (pr_id, pr["head_commit"]))).fetchone()
        if not existing:
            _, problem = await launch_for_pr(conn, pr, trigger="pr")
            pr["blocked_reason"] = problem
    await update_comment(conn, pr)


async def find_preview_for(conn, pr: dict, bb, description: str | None) -> str | None:
    """Look for the head commit's preview and keep what was found on the pull request (pr is
    updated in place). Returns a setup problem that blocks testing, such as Vercel not being
    connected, or None."""
    statuses = await bb.statuses(pr["repo_uuid"], pr["head_commit"])
    comments = [((c.get("content") or {}).get("raw") or "")
                for c in await bb.comments(pr["repo_uuid"], pr["pr_number"])
                if str(c.get("id")) != (pr["comment_id"] or "")]
    found = await previews.discover(
        conn, jira=pr["jira_installation"], host=pr["host"], repo_uuid=pr["repo_uuid"],
        repo_full_name=pr["repo_full_name"], commit=pr["head_commit"],
        pr_number=pr["pr_number"], branch=pr["source_branch"], statuses=statuses,
        comments=comments, description=description)
    p = found.preview
    pr.update(preview_url=p.url if p else None, preview_source=p.source if p else None,
              preview_trusted=p.trusted if p else True, preview_state=found.state,
              preview_note=found.blocked or found.note)
    await conn.execute(
        """update pull_requests set preview_url = %s, preview_source = %s, preview_trusted = %s,
                  preview_state = %s, preview_note = %s
           where id = %s""",
        (pr["preview_url"], pr["preview_source"], pr["preview_trusted"], pr["preview_state"],
         pr["preview_note"], pr["id"]))
    if found.found and pr["jira_installation"]:
        await previews.remember(
            conn, jira=pr["jira_installation"], host=pr["host"], repo_uuid=pr["repo_uuid"],
            repo_full_name=pr["repo_full_name"], commit=pr["head_commit"],
            candidates=found.found, pull_request=pr["pr_number"], branch=pr["source_branch"])
    return found.blocked


async def launch_for_pr(conn, pr: dict, *, trigger: str, triggered_by: str | None = None,
                        steering: str | None = None, viewport: str = "desktop"
                        ) -> tuple[str | None, str | None]:
    """Read the work item and start a run on the PR's head commit and preview.
    Returns (run id, None), or (None, why it could not start)."""
    from .runs import insert_and_launch, read_ticket_with
    jira = await (await conn.execute(
        "select cloud_id, system_token from installations where installation_id = %s",
        (pr["jira_installation"],))).fetchone()
    try:
        ticket = await read_ticket_with(jira[0], jira[1], pr["issue_key"])
    except Exception as err:
        log.warning("could not read %s: %s", pr["issue_key"], err)
        return None, f"Could not read {pr['issue_key']} from Jira"
    if not ticket["criteria"]:
        return None, f"{pr['issue_key']} has no acceptance criteria"
    # The account the last run on this pull request used, else the site's default.
    account = await (await conn.execute(
        """select test_account_id from runs where pull_request_id = %s and purpose = 'test'
             and test_account_id is not null order by created_at desc limit 1""",
        (pr["id"],))).fetchone() or await (await conn.execute(
        """select id from test_accounts where installation_id = %s
           order by is_default desc, created_at limit 1""",
        (pr["jira_installation"],))).fetchone()
    run_id = await insert_and_launch(
        conn, installation_id=pr["jira_installation"], issue_key=pr["issue_key"],
        ticket=ticket, preview=pr["preview_url"], criteria=ticket["criteria"][:20],
        trigger=trigger, triggered_by=triggered_by, steering=steering, viewport=viewport,
        account_id=str(account[0]) if account else None,
        preview_trusted=pr.get("preview_trusted", True) is not False,
        pr={"id": str(pr["id"]), "host": pr["host"], "repo": pr["repo_full_name"],
            "number": pr["pr_number"], "commit": pr["head_commit"]})
    return run_id, None


# ---------------------------------------------------------------- comment commands

async def find_pr_id(host_installation: str, repo: str, number: int) -> str | None:
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select id from pull_requests where host_installation = %s and repo_uuid = %s
               and pr_number = %s""", (host_installation, repo, number))).fetchone()
    return str(row[0]) if row else None


async def on_command(bb_installation: str, workspace: str, repo: str, number: int,
                     comment_id: str | int | None, actor: str | None, cmd: dict) -> None:
    """Act on a /testninja comment and reply under it."""
    pr_id = await find_pr_id(bb_installation, repo, number)
    if not pr_id:  # a command on a PR TestNinja has not seen yet
        await on_pull_request(bb_installation, workspace, repo, number, "command")
        pr_id = await find_pr_id(bb_installation, repo, number)
    if not pr_id:
        return
    async with pr_lock(pr_id) as conn:
        pr = await load_pr(conn, pr_id)
        answer = await run_command(conn, pr, actor, cmd)
        try:
            bb = await bitbucket_for(conn, pr["host_installation"], pr["workspace_uuid"])
            await bb.reply(pr["repo_uuid"], pr["pr_number"], comment_id, answer)
        except Exception:
            log.exception("could not reply to the command on %s", pr_id)
        if cmd["action"] != "help":
            await update_comment(conn, pr)


async def run_command(conn, pr: dict, actor: str | None, cmd: dict) -> str:
    """Carry out one command; returns the reply."""
    if cmd["action"] == "help":
        return HELP
    short = (pr["head_commit"] or "")[:7]
    if pr["state"] != "open":
        return f"This pull request is {pr['state']}, so TestNinja no longer tests it."
    if not pr["jira_installation"]:
        return ("This workspace is not connected to a Jira site yet. A Jira admin can connect "
                "it in TestNinja settings.")
    if not pr["issue_key"]:
        return ("There is no Jira work item key in the branch name or title, so TestNinja "
                "has no acceptance criteria to test.")
    if pr["draft"]:
        return "This pull request is a draft. TestNinja tests it once it is ready for review."
    if not pr["preview_url"]:
        return ((pr.get("preview_note") or f"There is no preview for commit `{short}` yet.")
                + " TestNinja tests it as soon as the preview is ready.")
    active = await (await conn.execute(
        """select 1 from runs where pull_request_id = %s and purpose = 'test'
           and state in ('queued', 'running') limit 1""", (pr["id"],))).fetchone()
    if active:
        return (f"TestNinja is already testing commit `{short}`. Comment again once this run "
                "finishes.")
    run_id, problem = await launch_for_pr(conn, pr, trigger="comment", triggered_by=actor,
                                          steering=cmd.get("steering"),
                                          viewport=cmd.get("viewport", "desktop"))
    if not run_id:
        return f"TestNinja could not start a run: {problem}."
    screen = "" if cmd.get("viewport", "desktop") == "desktop" else f" on a {cmd['viewport']}-sized screen"
    reply = f"Testing commit `{short}` again{screen}."
    if cmd.get("steering"):
        reply += f" Instructions passed to the tester: \"{cmd['steering']}\""
    return reply + " The TestNinja comment updates when the run finishes."


async def load_pr(conn, pr_id: str) -> dict | None:
    cur = await conn.execute("select * from pull_requests where id = %s", (pr_id,))
    row = await cur.fetchone()
    return dict(zip([c.name for c in cur.description], row)) if row else None


async def pr_state(conn, pr: dict) -> dict:
    """Current run and approval for the head commit, plus earlier rounds."""
    from .runs import main_check
    cur = await conn.execute(
        """select id, state, summary, commit_sha, created_at, trigger, steering, viewport,
                  baseline_note from runs
           where pull_request_id = %s and purpose = 'test' order by created_at desc""",
        (pr["id"],))
    runs = [dict(zip([c.name for c in cur.description], r)) for r in await cur.fetchall()]
    current = next((r for r in runs if r["commit_sha"] == pr["head_commit"]), None)
    results = []
    baseline = None
    if current:
        results = [dict(zip(("position", "criterion", "status", "main_status"), r))
                   for r in await (await conn.execute(
            """select position, criterion, status, main_status from criterion_results
               where run_id = %s order by position""", (current["id"],))).fetchall()]
        baseline = await main_check(conn, current)
    cur = await conn.execute(
        """select decision, reason, account_id, created_at, commit_sha from approvals
           where pull_request_id = %s and commit_sha = %s order by created_at desc limit 1""",
        (pr["id"], pr["head_commit"]))
    row = await cur.fetchone()
    approval = dict(zip([c.name for c in cur.description], row)) if row else None
    status, passes = merge_status(pr, current, approval)
    return {"current": current, "results": results, "approval": approval, "status": status,
            "passes": passes, "baseline": baseline,
            "earlier": [r for r in runs if r is not current][:5]}


def new_failures(results: list[dict]) -> list[dict]:
    """Failures not also seen on the branch the pull request merges into."""
    return [r for r in results if r["status"] == "failed" and r.get("main_status") != "failed"]


SOURCE_WORDS = {"pipeline": "reported by your pipeline", "vercel": "from Vercel",
                "build_status": "from the commit's build status",
                "address_rule": "from your address rule", "comment": "from a comment",
                "description": "from the description"}

ICON = {"passed": "✅", "failed": "❌", "could_not_verify": "⚠️", "not_tested": "➖",
        "overridden": "☑️", "pending": "⏳"}


def render_comment(pr: dict, st: dict, site_url: str | None) -> str:
    key = pr.get("issue_key")
    link = f"[{key}]({site_url.rstrip('/')}/browse/{key})" if key and site_url else (key or "")
    lines = [f"**TestNinja: {st['status']}**", ""]
    run = st["current"]
    if pr.get("preview_note") and not pr.get("preview_url") and pr.get("state") == "open":
        lines += [pr["preview_note"], ""]
    base = st.get("baseline")
    branch = f"`{base['branch']}`" if base and base.get("branch") else "the target branch"
    if run and run.get("trigger") == "comment":
        screen = ("" if run.get("viewport") in (None, "desktop")
                  else f" on a {run['viewport']}-sized screen")
        asked = f"Re-run requested in a comment{screen}"
        lines += [asked + (f": \"{run['steering']}\"" if run.get("steering") else "."), ""]
    if run and run["state"] in ("finished", "error"):
        lines += [summary_sentence(st["results"], run["state"]), ""]
        failed = [r for r in st["results"] if r["status"] == "failed"]
        if failed and base and base["state"] in ("queued", "running"):
            lines += [f"Checking whether {_n(len(failed), 'failure')} also "
                      f"{'happens' if len(failed) == 1 else 'happen'} on {branch}…", ""]
        elif failed and base and base["state"] in ("finished", "error"):
            old = len(failed) - len(new_failures(st["results"]))
            new = len(failed) - old
            if old:
                lines.append(f"{_n(old, 'failure')} also {'happens' if old == 1 else 'happen'} "
                             f"on {branch} (commit `{(base['commit'] or '')[:7]}`), so this pull "
                             f"request did not cause {'it' if old == 1 else 'them'}.")
            if new:
                lines.append(f"{_n(new, 'failure')} {'is' if new == 1 else 'are'} new in this "
                             "pull request.")
            lines.append("")
        elif failed and base and base.get("note"):
            lines += [base["note"], ""]
    if st["results"]:
        lines += ["| | Criterion | Result |", "|---|---|---|"]
        for r in st["results"]:
            label = {"passed": "Passed",
                     "failed": {"failed": f"Failed, also on {branch}",
                                "passed": f"Failed, passes on {branch}"}.get(
                                    r.get("main_status") or "", "Failed"),
                     "could_not_verify": "Could not verify",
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
        source = SOURCE_WORDS.get(pr.get("preview_source") or "")
        detail.append(f"preview {pr['preview_url']}" + (f" ({source})" if source else ""))
    if detail:
        lines.append(", ".join(detail).capitalize() if not link else ", ".join(detail))
    if pr.get("preview_url") and pr.get("preview_note"):
        lines.append(pr["preview_note"])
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
            why = ("replaced by a re-run" if r["commit_sha"] == pr.get("head_commit")
                   else "outdated")
            lines.append(f"- `{(r['commit_sha'] or '')[:7]}`: {r['summary'] or r['state']} "
                         f"({why})")
    if pr.get("state") == "open":
        lines += ["", "Comment `/testninja re-run` to test again, with any instructions for the "
                      "tester after it."]
    return "\n".join(lines)


def _n(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


async def update_comment(conn, pr: dict) -> None:
    try:
        st = await pr_state(conn, pr)
        site = None
        if pr.get("jira_installation"):
            row = await (await conn.execute(
                "select site_url from installations where installation_id = %s",
                (pr["jira_installation"],))).fetchone()
            site = row[0] if row else None
        bb = await bitbucket_for(conn, pr["host_installation"], pr["workspace_uuid"])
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
            "select pull_request_id, purpose, baseline_of from runs where id = %s",
            (run_id,))).fetchone()
    if not row:
        return
    pr_id, purpose, baseline_of = row
    if purpose == "baseline" and baseline_of:
        pr_id = await apply_baseline(run_id, str(baseline_of))
    if not pr_id:
        return
    async with pr_lock(str(pr_id)) as conn:
        pr = await load_pr(conn, str(pr_id))
        if not pr:
            return
        if purpose == "test":
            await start_baseline(conn, pr, run_id)
        pr["blocked_reason"] = None
        await update_comment(conn, pr)


BASELINE_STEERING = ("This is the {branch} branch, without the pull request's changes. Check "
                     "these criteria exactly as written and report what this version does.")


async def start_baseline(conn, pr: dict, run_id: str) -> str | None:
    """Try a PR run's failed criteria on the branch the PR merges into. Returns the baseline
    run's id, or None when there is nothing to check or no preview of that branch."""
    from .runs import insert_and_launch
    cur = await conn.execute(
        """select state, commit_sha, viewport, test_account_id, installation_id, issue_key,
                  issue_id, ticket_summary, ticket_context from runs where id = %s""", (run_id,))
    run = dict(zip([c.name for c in cur.description], await cur.fetchone()))
    if (run["state"] != "finished" or pr["state"] != "open"
            or run["commit_sha"] != pr["head_commit"]):
        return None
    failed = [c for (c,) in await (await conn.execute(
        """select criterion from criterion_results where run_id = %s and status = 'failed'
           order by position""", (run_id,))).fetchall()]
    started = await (await conn.execute(
        "select 1 from runs where baseline_of = %s", (run_id,))).fetchone()
    if not failed or started:
        return None
    branch, commit = pr.get("destination_branch"), pr.get("destination_commit")
    preview = None
    try:
        bb = await bitbucket_for(conn, pr["host_installation"], pr["workspace_uuid"])
        dest = (await bb.pull_request(pr["repo_uuid"], pr["pr_number"])).get("destination") or {}
        branch = (dest.get("branch") or {}).get("name") or branch
        commit = (dest.get("commit") or {}).get("hash") or commit
        if commit:
            statuses = await bb.statuses(pr["repo_uuid"], commit)
            found = await previews.discover(
                conn, jira=pr["jira_installation"], host=pr["host"], repo_uuid=pr["repo_uuid"],
                repo_full_name=pr["repo_full_name"], commit=commit, pr_number=None,
                branch=branch, statuses=statuses)
            preview = found.preview.url if found.preview else None
    except Exception as err:
        log.warning("could not find a preview of %s for %s: %s", branch, pr["id"], err)
    if not preview:
        note = (f"TestNinja found no preview of `{branch or 'the target branch'}`"
                + (f" (commit `{commit[:7]}`)" if commit else "")
                + ", so it could not check whether these failures already happen there.")
        await conn.execute("update runs set baseline_note = %s where id = %s", (note, run_id))
        return None
    ticket = {"id": run["issue_id"], "summary": run["ticket_summary"],
              "context": run["ticket_context"]}
    return await insert_and_launch(
        conn, installation_id=run["installation_id"], issue_key=run["issue_key"], ticket=ticket,
        preview=preview, criteria=failed, trigger="baseline", triggered_by=None,
        steering=BASELINE_STEERING.format(branch=branch or "target"), viewport=run["viewport"],
        account_id=str(run["test_account_id"]) if run["test_account_id"] else None,
        purpose="baseline", baseline_of=run_id, baseline_branch=branch, commit=commit)


async def apply_baseline(baseline_id: str, run_id: str) -> str | None:
    """Copy a baseline run's results onto the PR run it checked. Returns the PR's id."""
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            "select criterion, status from criterion_results where run_id = %s",
            (baseline_id,))).fetchall()
        for criterion, status in rows:
            await conn.execute(
                """update criterion_results set main_status = %s
                   where run_id = %s and criterion = %s and status = 'failed'""",
                (status, run_id, criterion))
        row = await (await conn.execute(
            "select pull_request_id from runs where id = %s", (run_id,))).fetchone()
    return str(row[0]) if row and row[0] else None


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
            bb = await bitbucket_for(conn, pr["host_installation"], pr["workspace_uuid"],
                                     token=tokens.system)
            data = await bb.pull_request(repo, number)
            head = ((data.get("source") or {}).get("commit") or {}).get("hash")
            if head and head != pr["head_commit"]:
                pr.update(head_commit=head, preview_url=None, preview_state=None,
                          preview_note=None)
        except Exception as err:
            log.warning("merge check could not refresh the PR: %s", err)
        if not pr["issue_key"] or not pr["jira_installation"]:
            return {"success": True, "message": "No Jira work item linked; TestNinja does not "
                                                "block this merge."}
        st = await pr_state(conn, pr)
    return {"success": st["passes"], "message": f"TestNinja: {st['status']}"}


# ---------------------------------------------------------------- Forge routes: Jira app

async def self_approval_allowed(conn, jira_installation: str | None) -> bool:
    row = await (await conn.execute(
        "select allow_self_approval from installations where installation_id = %s",
        (jira_installation,))).fetchone()
    return bool(row and row[0])


async def prs_for_issue(conn, installation_id: str, issue_key: str) -> list[dict]:
    self_ok = await self_approval_allowed(conn, installation_id)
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
            "previewUrl": pr["preview_url"], "previewSource": pr.get("preview_source"),
            "previewNote": pr.get("preview_note"), "authorAccountId": pr["author_account_id"],
            "authorMayApprove": self_ok,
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
        if pr["state"] != "open":
            raise HTTPException(409, {"error": f"This pull request is already {pr['state']}."})
        if (pr["author_account_id"] and pr["author_account_id"] == ctx.account_id
                and not await self_approval_allowed(conn, ctx.installation_id)):
            raise HTTPException(403, {"error": "The author of a pull request cannot approve it. "
                                               "A Jira admin can allow this in TestNinja settings."})
        st = await pr_state(conn, pr)
        run = st["current"]
        if not run or run["state"] in ("queued", "running"):
            raise HTTPException(409, {"error": "Wait for the test run on the current commit to "
                                               "finish."})
        # Failures that also happen on the target branch were not caused by this pull
        # request, so approving over them needs no reason.
        c = counts(st["results"])
        if (body.decision == "approved" and (new_failures(st["results"]) or c["could_not_verify"])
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
        self_ok = await self_approval_allowed(conn, ctx.installation_id)
    return {"workspaces": [{"installationId": r[0], "workspaceUuid": r[1], "name": r[2] or r[1],
                            "linked": r[3] == ctx.installation_id,
                            "lastSeenAt": r[4].isoformat()} for r in rows],
            "allowSelfApproval": self_ok}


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


class SelfApproval(BaseModel):
    allow: bool


@router.post("/forge/settings/bitbucket/self-approval")
async def set_self_approval(body: SelfApproval,
                            ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Let pull request authors approve their own commits (solo developers, small teams)."""
    from .accounts import require_settings
    from .runs import upsert_installation
    require_settings(ctx)
    await upsert_installation(ctx)
    async with db.pool.connection() as conn:
        await conn.execute(
            "update installations set allow_self_approval = %s where installation_id = %s",
            (body.allow, ctx.installation_id))
    return await bitbucket_list(ctx)
