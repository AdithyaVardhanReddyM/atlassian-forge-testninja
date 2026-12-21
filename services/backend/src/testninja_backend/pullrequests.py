"""Pull requests: code host events in, runs started, one comment kept current, merges gated.

Bitbucket events arrive from the Forge Bitbucket app; GitHub events from the GitHub App
(github.py). Everything after that is shared, through a small host object (BitbucketHost,
github.GitHubHost) that reads statuses and comments and writes the comment.

Flow for a pull request:
  1. A PR event (created, updated, new commit) or a build status arrives from the code host.
  2. TestNinja finds the Jira work item key in the branch name or title, and where the commit is
     running (previews.discover: the TestNinja pipeline step, build statuses, Vercel, address
     rules, then links in comments and the description).
  3. Waiting states, in order: no linked Jira site, no work item key, draft, waiting for preview
     (or preview build failed), with a note saying what was found and what to change.
     Otherwise one run per head commit is started against that preview.
  4. A new commit marks earlier runs outdated; approvals are bound to a commit, so they no
     longer count.
  5. One PR comment is created once and then edited in place with the current state.
  6. The merge passes only when the current head commit is approved: Bitbucket asks the merge
     check, GitHub reads the TestNinja check run that a branch rule requires.
  7. When a run on a pull request has failures, the failed criteria are tried again on the
     branch it merges into (a baseline run). A failure that also happens there was not caused
     by the pull request: it is labelled so, and approving over it needs no reason. When that
     branch does not have the feature at all (the pull request adds it), the failure is new.

Comment commands: a line starting with /testninja in a PR comment re-runs the current commit,
with the rest of the line passed to the tester as instructions ("/testninja re-run on a
phone"); "/testninja help" lists them. TestNinja replies under the command (on GitHub, which has
no comment threads, in a new comment that quotes it).

A pull request from a fork runs someone else's code, so no test account signs in on it.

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
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import db, previews
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens
from .summary import counts

log = logging.getLogger("testninja.pullrequests")
router = APIRouter()

ISSUE_KEY = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Z0-9_]{1,9}-\d{1,7})(?![A-Za-z0-9])")
COMMAND = re.compile(r"^[ \t]*/testninja\b(.*)$", re.I | re.M)
RERUN_WORDS = ("re-run", "rerun", "retest", "re-test", "run", "test", "again")
TAG = re.compile(r"<[^>]+>")
SCREEN_ONLY = re.compile(r"\b(on|in|with|using)?\s*(a|an|the)?\s*(phone|mobile|tablet|ipad|"
                         r"android|ios|iphone|both platforms)"
                         r"([- ]sized)?(\s+(screen|size|viewport|app|emulator|simulator))?\b")
# "on every browser and every screen size", "in Firefox and Safari": screens, not instructions.
BROWSER_ONLY = re.compile(r"\b(on|in|with|using|across)?\s*(every|all|each|other|the|both)?\s*"
                          r"(browsers?|screen[- ]sizes?|screens?|sizes?|devices?|firefox|edge|"
                          r"safari|chrome)\b")
BITBUCKET_API = os.environ.get("TESTNINJA_BITBUCKET_API", "https://api.atlassian.com/ex/bitbucket")
_background: set[asyncio.Task] = set()
# How long a pull request waits for its other platforms' app builds after the first arrives.
APP_BUILD_WAIT_MINUTES = 25


def in_background(coro) -> None:
    """Run work after answering Forge (events must be answered within 5 seconds)."""
    task = asyncio.create_task(coro)
    _background.add(task)
    task.add_done_callback(lambda t: (_background.discard(t),
                                      t.exception() and log.error("background task failed",
                                                                  exc_info=t.exception())))


# ---------------------------------------------------------------- pure helpers

def find_issue_keys(*texts: str | None) -> list[str]:
    """Every word shaped like a Jira key in the branch name, then the title, in order. Branch
    names are often lower case (feature/kan-3-search), so each text is also tried upper-cased."""
    out: list[str] = []
    for text in texts:
        for t in (text or "", (text or "").upper()):
            for m in ISSUE_KEY.finditer(t):
                if m.group(1) not in out:
                    out.append(m.group(1))
    return out


def find_issue_key(*texts: str | None, projects: set[str] | None = None) -> str | None:
    """The first key in a project the Jira site has. Without the check, a branch such as
    dependabot/npm/vite-6.1 would name the work item VITE-6. projects=None: not checked."""
    for key in find_issue_keys(*texts):
        if projects is None or key.rsplit("-", 1)[0] in projects:
            return key
    return None


_projects: dict[str, tuple[set[str], float]] = {}


async def jira_projects(jira_installation: str | None) -> set[str] | None:
    """The Jira site's project keys, kept for ten minutes; None when Jira cannot be asked."""
    if not jira_installation:
        return None
    cached = _projects.get(jira_installation)
    if cached and time.time() - cached[1] < 600:
        return cached[0]
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select cloud_id, system_token from installations where installation_id = %s",
            (jira_installation,))).fetchone()
    if not row or not row[0] or not row[1]:
        return None
    keys: set[str] = set()
    try:
        jira, start = JiraClient(row[0], row[1]), 0
        while start < 2000:
            data = await jira.get("/rest/api/3/project/search", maxResults=100, startAt=start)
            values = data.get("values") or []
            keys |= {p["key"] for p in values if p.get("key")}
            if data.get("isLast", True) or not values:
                break
            start += len(values)
    except Exception as err:  # noqa: BLE001  (fall back to taking the first key)
        log.warning("could not list Jira projects for %s: %s", jira_installation, err)
        return None
    if not keys:
        return None
    _projects[jira_installation] = (keys, time.time())
    return keys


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
    from .places import from_text as places_in, strip_words as strip_places
    from .screens import from_text
    screens = from_text(low) or ["desktop"]
    places = places_in(low)
    # "on a phone" or "from Germany" alone only set the screen or the place; they are not an
    # instruction for the tester.
    if not BROWSER_ONLY.sub("", SCREEN_ONLY.sub("", re.sub(r"\b(and|desktop|laptop)\b", "",
                                                        strip_places(low)))).strip(" ,.;:!-"):
        rest = ""
    return {"action": "rerun", "steering": rest[:2000] or None, "viewport": screens[0],
            "screens": screens, "places": places}


HELP = ("**TestNinja commands**\n\n"
        "Comment `/testninja re-run` to test the current commit again. Anything after it is "
        "passed to the tester as instructions, for example "
        "`/testninja re-run check the search box with a very long title`. Mention a phone or a "
        "tablet to test on that screen size, as in `/testninja re-run on a phone`. Name a "
        "country to test from there, as in `/testninja re-run from Germany and Japan`.")


def merge_status(pr: dict, run: dict | None, approval: dict | None,
                 approvers: list[dict] | None = None, required: int = 1) -> tuple[str, bool]:
    """Plain status text for the PR, and whether the merge check passes.

    approval: the decision that settles the commit (enough approvals, or a change request);
    approvers: everyone whose latest decision on the commit is an approval, when fewer than
    `required` have approved so far."""
    short = (pr.get("head_commit") or "")[:7]
    if pr.get("blocked_reason"):
        return pr["blocked_reason"], False
    if pr.get("draft"):
        return "Pull request is a draft", False
    if not pr.get("preview_url") and not run:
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
    if approvers and required > 1:
        return f"{len(approvers)} of {required} approvals for commit {short}", False
    return "Awaiting approval", False


# ---------------------------------------------------------------- tokens and clients

async def remember(ctx: ForgeContext, tokens: ForgeTokens) -> None:
    """Record the installation and the latest app token Forge sent with this invocation.
    A token from a Confluence module or event is kept apart from the Jira one."""
    if ctx.invoked_product == "confluence":
        async with db.pool.connection() as conn:
            await conn.execute(
                """insert into installations (installation_id, app_environment, cloud_id,
                                              site_url, confluence_base_url, confluence_token,
                                              confluence_token_at, environment_id)
                   values (%s, %s, %s, %s, %s, %s,
                           case when %s::text is null then null else now() end, %s)
                   on conflict (installation_id) do update
                     set last_seen_at = now(),
                         cloud_id = coalesce(excluded.cloud_id, installations.cloud_id),
                         site_url = coalesce(excluded.site_url, installations.site_url),
                         confluence_base_url = coalesce(excluded.confluence_base_url,
                                                        installations.confluence_base_url),
                         confluence_token = coalesce(excluded.confluence_token,
                                                     installations.confluence_token),
                         confluence_token_at = coalesce(excluded.confluence_token_at,
                                                        installations.confluence_token_at),
                         environment_id = coalesce(excluded.environment_id,
                                                   installations.environment_id)""",
                (ctx.installation_id, ctx.environment_type, ctx.cloud_id, ctx.site_url,
                 ctx.confluence_base, tokens.system, tokens.system, ctx.environment_id))
        return
    async with db.pool.connection() as conn:
        if ctx.confluence_base or ctx.environment_id:
            await conn.execute(
                """update installations set
                     confluence_base_url = coalesce(%s, confluence_base_url),
                     environment_id = coalesce(%s, environment_id)
                   where installation_id = %s""",
                (ctx.confluence_base, ctx.environment_id, ctx.installation_id))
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


_private: dict[str, tuple[bool | None, float]] = {}


class BitbucketClient:
    def __init__(self, workspace_uuid: str, token: str, api_base: str | None = None):
        """api_base is the installation's app.apiBaseUrl from the Forge invocation token: Forge
        says to route every product API call through it rather than build the address."""
        if not token:
            raise RuntimeError("No Bitbucket app token yet; it arrives with the next event")
        root = (api_base or f"{BITBUCKET_API}/{workspace_uuid}").rstrip("/")
        self.root = root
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

    async def is_private(self, repo: str) -> bool | None:
        """Whether the repository is private, kept for ten minutes; None when unknown."""
        cached = _private.get(repo)
        if cached and time.time() - cached[1] < 600:
            return cached[0]
        try:
            value = (await self._req("GET", f"/{repo}")).get("is_private")
        except RuntimeError as err:
            log.info("could not read %s's visibility: %s", repo, err)
            return None
        _private[repo] = (value, time.time())
        return value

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


    async def diff_text(self, repo: str, number: int, limit: int = 80_000) -> str:
        """The pull request's whole change as a unified diff (cut at `limit` characters).
        Bitbucket redirects to the commits' diff on api.bitbucket.org, like the diffstat."""
        url = f"{self.base}/{repo}/pullrequests/{number}/diff"
        async with httpx.AsyncClient(timeout=30) as http:
            for _ in range(3):
                r = await http.get(url, headers=self.headers)
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    loc = r.headers["location"]
                    url = (f"{self.root}/2.0/repositories/{loc.split('/2.0/repositories/', 1)[1]}"
                           if "/2.0/repositories/" in loc else loc)
                    continue
                break
        if r.status_code >= 400:
            raise RuntimeError(f"Bitbucket answered {r.status_code} for the diff: {r.text[:200]}")
        return r.text[:limit]

    async def changed_files(self, repo: str, number: int) -> list[dict]:
        """Files a pull request changes, with lines added and removed (at most 300)."""
        out: list[dict] = []
        # Bitbucket answers a pull request's diffstat with a redirect to the commits' diffstat,
        # on api.bitbucket.org. Follow it through the same API base so the token goes with it.
        url = f"{self.base}/{repo}/pullrequests/{number}/diffstat"
        params: dict | None = {"pagelen": 100}
        async with httpx.AsyncClient(timeout=20) as http:
            for _ in range(3):
                r = await http.get(url, headers=self.headers, params=params)
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    loc = r.headers["location"]
                    url = (f"{self.root}/2.0/repositories/{loc.split('/2.0/repositories/', 1)[1]}"
                           if "/2.0/repositories/" in loc else loc)
                    params = None
                    continue
                break
        if r.status_code >= 400:
            raise RuntimeError(f"Bitbucket answered {r.status_code} for the diffstat: "
                               f"{r.text[:200]}")
        page = r.json() if r.content else {}
        path = None
        while True:
            for d in page.get("values", []):
                f = (d.get("new") or d.get("old") or {}).get("path")
                if f:
                    out.append({"path": f, "added": d.get("lines_added") or 0,
                                "removed": d.get("lines_removed") or 0,
                                "status": d.get("status")})
            nxt = page.get("next")
            if not nxt or len(out) >= 300:
                return out
            path = (f"{self.root}/2.0/repositories/{nxt.split('/2.0/repositories/', 1)[1]}"
                    if "/2.0/repositories/" in nxt else nxt)
            async with httpx.AsyncClient(timeout=20) as http:
                r = await http.get(path, headers=self.headers)
            if r.status_code >= 400:
                return out
            page = r.json()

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


class BitbucketHost:
    """The Bitbucket side of the steps both code hosts share (github.GitHubHost is the other):
    read a commit's statuses and the PR's comments, write the comment, reply to a command."""
    name = "Bitbucket"

    def __init__(self, client: BitbucketClient):
        self.bb = client

    async def statuses(self, pr: dict, commit: str) -> list[dict]:
        return await self.bb.statuses(pr["repo_uuid"], commit)

    async def deployments(self, pr: dict, commit: str) -> list[dict]:
        return []                              # Bitbucket has no deployment records to read

    async def changed_files(self, pr: dict) -> list[dict]:
        return await self.bb.changed_files(pr["repo_uuid"], pr["pr_number"])

    async def diff_text(self, pr: dict, limit: int = 80_000) -> str:
        return await self.bb.diff_text(pr["repo_uuid"], pr["pr_number"], limit)

    async def comment_texts(self, pr: dict) -> list[str]:
        return [((c.get("content") or {}).get("raw") or "")
                for c in await self.bb.comments(pr["repo_uuid"], pr["pr_number"])
                if str(c.get("id")) != (pr.get("comment_id") or "")]

    async def put_comment(self, pr: dict, body: str) -> str:
        return await self.bb.put_comment(pr["repo_uuid"], pr["pr_number"], body,
                                         pr.get("comment_id"))

    async def new_comment(self, pr: dict, body: str) -> str:
        """A separate comment (not TestNinja's own, which is edited in place)."""
        return await self.bb.put_comment(pr["repo_uuid"], pr["pr_number"], body, None)

    async def reply(self, pr: dict, comment_id, body: str, command: str | None) -> None:
        await self.bb.reply(pr["repo_uuid"], pr["pr_number"], comment_id, body)

    async def target(self, pr: dict) -> tuple[str | None, str | None]:
        """The branch the pull request merges into, and the commit it points at now."""
        dest = (await self.bb.pull_request(pr["repo_uuid"], pr["pr_number"])).get(
            "destination") or {}
        return ((dest.get("branch") or {}).get("name") or pr.get("destination_branch"),
                (dest.get("commit") or {}).get("hash") or pr.get("destination_commit"))

    async def publish_check(self, conn, pr: dict, st: dict, body: str, site: str | None) -> None:
        return None                            # Bitbucket asks the merge check instead


async def host_for(conn, pr: dict):
    if pr["host"] == "github":
        from .github import GitHubHost
        return GitHubHost(pr["host_installation"])
    return BitbucketHost(await bitbucket_for(conn, pr["host_installation"], pr["workspace_uuid"]))


async def upsert_pr(*, host: str, host_installation: str, jira_installation: str | None,
                    workspace: str | None, repo_uuid: str, repo_slug: str | None,
                    repo_full_name: str | None, number: int, title: str | None,
                    author: str | None, author_name: str | None, branch: str | None,
                    head: str | None, state: str, draft: bool, dest_branch: str | None,
                    dest_commit: str | None, html_url: str | None = None,
                    from_fork: bool = False, repo_private: bool | None = None) -> str:
    """Save what the code host says about a pull request. A new head commit clears what was
    found for the old one, and makes its runs outdated (approvals are per commit already)."""
    issue_key = find_issue_key(branch, title, projects=await jira_projects(jira_installation))
    async with db.pool.connection() as conn:
        before = await (await conn.execute(
            "select state from pull_requests where host = %s and repo_uuid = %s and pr_number = %s",
            (host, repo_uuid, number))).fetchone()
        row = await (await conn.execute(
            """insert into pull_requests (host, host_installation, jira_installation,
                                          workspace_uuid, repo_uuid, repo_slug, repo_full_name,
                                          pr_number, title, author_account_id, source_branch,
                                          head_commit, state, draft, issue_key,
                                          destination_branch, destination_commit, author_name,
                                          html_url, from_fork, repo_private)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s, %s, %s, %s, %s, %s)
               on conflict (host, repo_uuid, pr_number) do update set
                 jira_installation = excluded.jira_installation, title = excluded.title,
                 source_branch = excluded.source_branch, head_commit = excluded.head_commit,
                 state = excluded.state, draft = excluded.draft, issue_key = excluded.issue_key,
                 repo_full_name = excluded.repo_full_name, updated_at = now(),
                 destination_branch = excluded.destination_branch,
                 destination_commit = excluded.destination_commit,
                 author_name = coalesce(excluded.author_name, pull_requests.author_name),
                 html_url = coalesce(excluded.html_url, pull_requests.html_url),
                 from_fork = excluded.from_fork,
                 repo_private = coalesce(excluded.repo_private, pull_requests.repo_private),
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
               returning id""",
            (host, host_installation, jira_installation, workspace, repo_uuid, repo_slug,
             repo_full_name, number, title, author, branch, head, state, draft,
             issue_key, dest_branch, dest_commit, author_name, html_url,
             from_fork, repo_private))).fetchone()
        pr_id = str(row[0])
        await conn.execute(
            """update runs set outdated = true
               where pull_request_id = %s and coalesce(commit_sha, '') <> %s""",
            (pr_id, head or ""))
    if state == "merged" and (not before or before[0] != "merged") and jira_installation:
        in_background(on_merged(pr_id))
    return pr_id


async def on_merged(pr_id: str) -> None:
    """A pull request merged: spec pages that no longer match the app (specdrift.py), and a
    customer's report whose fix this was (customers.py)."""
    async with db.pool.connection() as conn:
        pr = await load_pr(conn, pr_id)
    if not pr or not pr.get("issue_key"):
        return
    from . import customers, specdrift
    for step in (customers.on_merged, specdrift.on_merged):
        try:
            await step(pr)
        except Exception:  # noqa: BLE001  (one follow-up failing must not stop the other)
            log.exception("after merging %s", pr_id)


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
        from .suites import run_due
        in_background(run_due(ctx.installation_id))
        from .questions import ask_for_previews
        in_background(ask_for_previews(ctx.installation_id))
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
    source_repo = ((data.get("source") or {}).get("repository") or {}).get("uuid")
    if "/" in (repo_info.get("full_name") or ""):
        async with db.pool.connection() as conn:
            # The workspace's name for Jira settings: the first part of "testninja1/ninja-tasks".
            await conn.execute(
                """update installations set workspace_slug = %s where installation_id = %s""",
                (repo_info["full_name"].split("/")[0], bb_installation))
    pr_id = await upsert_pr(
        host="bitbucket", host_installation=bb_installation,
        jira_installation=link[0] if link else None, workspace=workspace, repo_uuid=repo,
        repo_slug=repo_info.get("name"), repo_full_name=repo_info.get("full_name"),
        number=number, title=data.get("title"),
        author=(data.get("author") or {}).get("account_id"),
        author_name=(data.get("author") or {}).get("display_name"), branch=branch, head=head,
        state=state, draft=bool(data.get("draft")), dest_branch=dest_branch,
        dest_commit=dest_commit,
        html_url=((data.get("links") or {}).get("html") or {}).get("href"),
        from_fork=bool(source_repo and repo_info.get("uuid") and source_repo != repo_info["uuid"]),
        repo_private=await bb.is_private(repo))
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
    runs or edit the comment, here and on other instances.

    Neon's pooled connections hand each statement to whichever server session is free, so a
    session-level advisory lock could be taken on one server session and "released" on another,
    leaving it held for ever. A transaction keeps its server session, so the lock is held by an
    open transaction on its own connection (released when it ends, whatever happens), and the
    work runs on a second connection that commits as it goes."""
    lock = _sync_locks.setdefault(pr_id, asyncio.Lock())
    async with lock:
        async with db.pool.connection() as holder:
            async with holder.transaction():
                await holder.execute("select pg_advisory_xact_lock(hashtext(%s))", (pr_id,))
                async with db.pool.connection() as conn:
                    yield conn


async def _sync(conn, pr_id: str, description: str | None) -> None:
    pr = await load_pr(conn, pr_id)
    if not pr or pr["state"] != "open":
        if pr:
            await update_comment(conn, pr)
        return
    host = await host_for(conn, pr)
    preview_problem = None
    if not pr["preview_url"] and pr["head_commit"]:
        preview_problem = await find_preview_for(conn, pr, host, description)
    # App builds: a mobile app's pull request is tested on the phones once its head commit's
    # build arrives. A repository that has sent builds before waits for this commit's.
    from . import builds as app_builds
    app = {}
    mobile_repo = False
    if pr["jira_installation"] and pr["head_commit"]:
        app = await app_builds.for_commit(
            conn, pr["jira_installation"], host=pr["host"], repo_uuid=pr["repo_uuid"],
            repo_full_name=pr["repo_full_name"], commit=pr["head_commit"])
        mobile_repo = bool(app) or bool(await (await conn.execute(
            """select 1 from app_builds where jira_installation = %s
                 and (repo_uuid = %s or repo_full_name = lower(%s)) limit 1""",
            (pr["jira_installation"], pr["repo_uuid"], pr["repo_full_name"] or ""))).fetchone())
    pr["app_builds"] = app
    if mobile_repo and not pr["preview_url"] and pr.get("preview_note"):
        # A mobile app has no web preview: hints about preview links and deploys don't apply.
        pr["preview_note"] = None
        await conn.execute("update pull_requests set preview_note = null where id = %s",
                           (pr["id"],))
    # Each platform builds in its own pipeline job, so the builds of one commit arrive minutes
    # apart. Wait for every platform the repository has been sending (for up to 25 minutes
    # after the first), so both phones are tested in one run.
    still_building: list[str] = []
    if app:
        sent = await (await conn.execute(
            """select distinct platform from app_builds where jira_installation = %s
                 and (repo_uuid = %s or repo_full_name = lower(%s)) and state = 'ready'
                 and created_at > now() - interval '30 days'""",
            (pr["jira_installation"], pr["repo_uuid"], pr["repo_full_name"] or ""))).fetchall()
        first = min(b["created_at"] for b in app.values())
        if first and first > datetime.now(UTC) - timedelta(minutes=APP_BUILD_WAIT_MINUTES):
            still_building = [p for (p,) in sent if p not in app]
    blocked = None
    if not pr["jira_installation"]:
        blocked = ("GitHub account not connected to a Jira site" if pr["host"] == "github"
                   else "Workspace not connected to a Jira site")
    elif not pr["issue_key"]:
        blocked = "No Jira work item key in the branch name or title"
    elif mobile_repo and not app:
        blocked = (f"Waiting for the app build of commit `{(pr['head_commit'] or '')[:7]}` "
                   "from the TestNinja step in the pipeline")
    elif still_building:
        names = " and ".join(app_builds.PLATFORM_NAME[p] for p in sorted(still_building))
        blocked = (f"Waiting for the app build of commit `{(pr['head_commit'] or '')[:7]}` "
                   f"({names} still building)")
    elif preview_problem and not pr["preview_url"] and not app:
        blocked = preview_problem
    pr["blocked_reason"] = blocked
    if not blocked and not pr["draft"] and (pr["preview_url"] or app):
        existing = await (await conn.execute(
            "select id from runs where pull_request_id = %s and commit_sha = %s limit 1",
            (pr_id, pr["head_commit"]))).fetchone()
        if not existing:
            _, problem = await launch_for_pr(conn, pr, trigger="pr")
            pr["blocked_reason"] = problem
    await update_comment(conn, pr)


async def find_preview_for(conn, pr: dict, host, description: str | None) -> str | None:
    """Look for the head commit's preview and keep what was found on the pull request (pr is
    updated in place). Returns a setup problem that blocks testing, such as Vercel not being
    connected, or None."""
    statuses = await host.statuses(pr, pr["head_commit"])
    deployments = await host.deployments(pr, pr["head_commit"])
    comments = await host.comment_texts(pr)
    found = await previews.discover(
        conn, jira=pr["jira_installation"], host=pr["host"], repo_uuid=pr["repo_uuid"],
        repo_full_name=pr["repo_full_name"], commit=pr["head_commit"],
        pr_number=pr["pr_number"], branch=pr["source_branch"], statuses=statuses,
        deployments=deployments, comments=comments, description=description)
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
                        steering: str | None = None, viewport: str = "desktop",
                        screens: list[str] | None = None,
                        places: list[str] | None = None) -> tuple[str | None, str | None]:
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
        # Ask on the work item (questions.py); the answer starts this pull request's run.
        from . import questions
        in_background(questions.ask(pr["jira_installation"], pr["issue_key"], "criteria",
                                    ticket=ticket, resume={"via": "pr", "prId": str(pr["id"])}))
        return None, (f"{pr['issue_key']} has no acceptance criteria yet. TestNinja drafted "
                      "some and asked on the work item; testing starts once they're confirmed")
    # What to test: the preview on web screens, and the head commit's app builds on phones.
    from . import builds as app_builds
    from . import screens as screen_sizes
    app = pr.get("app_builds")
    if app is None:
        app = await app_builds.for_commit(
            conn, pr["jira_installation"], host=pr["host"], repo_uuid=pr["repo_uuid"],
            repo_full_name=pr["repo_full_name"], commit=pr["head_commit"])
    conf = await app_builds.settings(conn, pr["jira_installation"])
    asked = screens or [viewport]
    web = [sc for sc in asked if sc in screen_sizes.WEB] if pr["preview_url"] else []
    platforms = [sc for sc in (screens or []) if sc in screen_sizes.APPS]
    if not platforms and (conf["autoTest"] or trigger != "pr"):
        platforms = [p for p in screen_sizes.APPS if p in app]
    missing = [p for p in platforms if p not in app]
    if missing:
        return None, (f"No {app_builds.PLATFORM_NAME[missing[0]]} build for commit "
                      f"`{(pr['head_commit'] or '')[:7]}`")
    if not web and not platforms:
        return None, "No preview and no app build to test"
    run_builds = {p: app_builds.summary(app[p]) for p in platforms}
    run_devices = {p: conf["devices"][p] for p in platforms}
    screens = web + platforms
    # The account the last run on this pull request used, else the site's default. None for a
    # fork: its preview runs code from outside the team, which could capture the password.
    account = None
    if not pr.get("from_fork"):
        from .accounts import account_for_app
        last = await (await conn.execute(
            """select test_account_id from runs where pull_request_id = %s and purpose = 'test'
                 and test_account_id is not null order by created_at desc limit 1""",
            (pr["id"],))).fetchone()
        picked = await account_for_app(
            conn, pr["jira_installation"], preview=pr.get("preview_url"),
            repo_full_name=pr.get("repo_full_name"), last_used=str(last[0]) if last else None)
        account = (picked,) if picked else None
    criteria, picked, impact = await with_impact(conn, pr, ticket, web=bool(web))
    # Places: those the comment named, else the site's default places for automatic runs.
    if places is None:
        row = await (await conn.execute(
            "select agent_places from installations where installation_id = %s",
            (pr["jira_installation"],))).fetchone()
        places = list(row[0]) if row and row[0] else None
    from .places import normalise as known_places
    places = await known_places(conn, pr["jira_installation"], places) if web else []
    run_id = await insert_and_launch(
        conn, installation_id=pr["jira_installation"], issue_key=pr["issue_key"],
        ticket=ticket, preview=pr["preview_url"] if web else None,
        criteria=criteria, trigger=trigger, triggered_by=triggered_by,
        steering=steering, viewport=screens[0], screens=screens,
        app_builds=run_builds or None, devices=run_devices or None,
        account_id=str(account[0]) if account else None,
        preview_trusted=pr.get("preview_trusted", True) is not False,
        pr={"id": str(pr["id"]), "host": pr["host"], "repo": pr["repo_full_name"],
            "number": pr["pr_number"], "commit": pr["head_commit"]},
        impact_id=impact, places=places)
    await link_suite_tests(conn, run_id, picked)
    return run_id, None


async def with_impact(conn, pr: dict, ticket: dict, *, web: bool = True
                      ) -> tuple[list[str], list[dict], str | None]:
    """The run's criteria: the work item's acceptance criteria, then the suite tests the pull
    request's blast radius reaches (impact.py). Returns (criteria, picked tests, impact id)."""
    from . import impact as impact_map
    from .suites import criterion_text
    criteria = list(ticket.get("criteria") or [])[:20]
    try:
        found = await asyncio.wait_for(impact_map.analyze(conn, pr, ticket), 60)
    except Exception as err:  # the run goes on with the acceptance criteria alone
        log.info("no blast radius for %s: %s", pr.get("id"), err)
        return criteria, [], None
    if not found:
        return criteria, [], None
    picked = [t for t in found["picked"] if web or t["kind"] == "api"]
    picked = picked[:max(0, 20 - len(criteria))]
    return criteria + [criterion_text(t) for t in picked], picked, found["id"]


async def link_suite_tests(conn, run_id: str | None, picked: list[dict]) -> None:
    from .suites import criterion_text
    for t in picked if run_id else []:
        await conn.execute("update criterion_results set test_id = %s where run_id = %s "
                           "and criterion = %s", (t["id"], run_id, criterion_text(t)))


# ---------------------------------------------------------------- comment commands

async def find_pr_id(host_installation: str, repo: str, number: int) -> str | None:
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select id from pull_requests where host_installation = %s and repo_uuid = %s
               and pr_number = %s""", (host_installation, repo, number))).fetchone()
    return str(row[0]) if row else None


def comment_command(text: str) -> tuple[dict | None, str | None]:
    """The /testninja command in a comment and the line it was on, or (None, None)."""
    m = COMMAND.search(text or "")
    return (parse_command(text), m.group(0).strip()) if m else (None, None)


async def on_command(bb_installation: str, workspace: str, repo: str, number: int,
                     comment_id: str | int | None, actor: str | None, cmd: dict) -> None:
    """Act on a /testninja comment on Bitbucket and reply under it."""
    pr_id = await find_pr_id(bb_installation, repo, number)
    if not pr_id:  # a command on a PR TestNinja has not seen yet
        await on_pull_request(bb_installation, workspace, repo, number, "command")
        pr_id = await find_pr_id(bb_installation, repo, number)
    if not pr_id:
        return
    await answer_command(pr_id, comment_id, actor, cmd, None)


async def answer_command(pr_id: str, comment_id: str | int | None, actor: str | None,
                         cmd: dict, line: str | None, reply: bool = True) -> None:
    """Carry out a command on any code host and answer it (reply=False: a re-run asked for
    from the code host's own button, which shows its result on the check itself)."""
    async with pr_lock(pr_id) as conn:
        pr = await load_pr(conn, pr_id)
        if not pr:
            return
        answer = await run_command(conn, pr, actor, cmd)
        if reply:
            try:
                host = await host_for(conn, pr)
                await host.reply(pr, comment_id, answer, line)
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
        return (f"This {'GitHub account' if pr['host'] == 'github' else 'workspace'} is not "
                "connected to a Jira site yet. A Jira admin can connect it in TestNinja "
                "settings.")
    if not pr["issue_key"]:
        return ("There is no Jira work item key in the branch name or title, so TestNinja "
                "has no acceptance criteria to test.")
    if pr["draft"]:
        return "This pull request is a draft. TestNinja tests it once it is ready for review."
    from . import builds as app_builds
    app = await app_builds.for_commit(
        conn, pr["jira_installation"], host=pr["host"], repo_uuid=pr["repo_uuid"],
        repo_full_name=pr["repo_full_name"], commit=pr["head_commit"])
    pr["app_builds"] = app
    if not pr["preview_url"] and not app:
        return ((pr.get("preview_note") or f"There is no preview or app build for commit "
                                            f"`{short}` yet.")
                + " TestNinja tests it as soon as one is ready.")
    from .runs import expire_stale_runs
    await expire_stale_runs(conn)    # a runner that died must not block every re-run
    active = await (await conn.execute(
        """select 1 from runs where pull_request_id = %s and purpose = 'test'
           and state in ('queued', 'running') limit 1""", (pr["id"],))).fetchone()
    if active:
        return (f"TestNinja is already testing commit `{short}`. Comment again once this run "
                "finishes.")
    run_id, problem = await launch_for_pr(conn, pr, trigger="comment", triggered_by=actor,
                                          steering=cmd.get("steering"),
                                          viewport=cmd.get("viewport", "desktop"),
                                          screens=cmd.get("screens"),
                                          places=cmd.get("places") or None)
    if not run_id:
        return f"TestNinja could not start a run: {problem}."
    from .screens import describe
    screen = describe(cmd.get("screens") or [cmd.get("viewport", "desktop")])
    where = ""
    if cmd.get("places"):
        from .places import labels
        names = list((await labels(conn, pr["jira_installation"], cmd["places"])).values())
        if names:
            where = " from " + (", ".join(names[:-1]) + " and " + names[-1]
                                if len(names) > 1 else names[0])
    reply = f"Testing commit `{short}` again{screen}{where}."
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
                  baseline_note, screens, places from runs
           where pull_request_id = %s and purpose = 'test' order by created_at desc""",
        (pr["id"],))
    runs = [dict(zip([c.name for c in cur.description], r)) for r in await cur.fetchall()]
    current = next((r for r in runs if r["commit_sha"] == pr["head_commit"]), None)
    results = []
    baseline = None
    if current:
        results = [dict(zip(("position", "criterion", "status", "main_status", "blocker",
                             "screen", "test_id", "place"), r))
                   for r in await (await conn.execute(
            """select position, criterion, status, main_status, blocker, screen, test_id, place
               from criterion_results where run_id = %s order by position""",
            (current["id"],))).fetchall()]
        baseline = await main_check(conn, current)
    approval, approvers, required = await commit_decision(conn, pr)
    status, passes = merge_status(pr, current, approval, approvers, required)
    # An approval of an earlier commit no longer counts once new commits arrive; say so
    # rather than show a plain "Awaiting approval".
    stale = None
    if not approval and not approvers:
        row = await (await conn.execute(
            """select account_id, created_at, commit_sha from approvals
               where pull_request_id = %s and commit_sha <> %s and decision = 'approved'
               order by created_at desc limit 1""",
            (pr["id"], pr["head_commit"] or ""))).fetchone()
        if row:
            stale = {"accountId": row[0], "at": row[1].isoformat(), "commit": row[2]}
    return {"current": current, "results": results, "approval": approval, "status": status,
            "passes": passes, "baseline": baseline, "approvers": approvers,
            "approvalsRequired": required, "staleApproval": stale,
            "earlier": [r for r in runs if r is not current][:5]}


async def approval_rules(conn, jira_installation: str | None) -> dict:
    row = await (await conn.execute(
        """select approvals_required, approver_group_id, approver_group_name
           from installations where installation_id = %s""", (jira_installation,))).fetchone()
    return {"required": max(1, (row[0] if row else 1) or 1),
            "groupId": row[1] if row else None, "groupName": row[2] if row else None}


async def commit_decision(conn, pr: dict) -> tuple[dict | None, list[dict], int]:
    """Where the head commit stands with its reviewers: (the deciding approval or change
    request, everyone whose latest decision is an approval, approvals required).

    Each person counts once, with their latest decision. A change request from anyone holds
    the commit until that person approves; otherwise the commit is approved once enough
    different people approved it."""
    required = (await approval_rules(conn, pr.get("jira_installation")))["required"]
    cur = await conn.execute(
        """select decision, reason, account_id, created_at, commit_sha from approvals
           where pull_request_id = %s and commit_sha = %s order by created_at desc""",
        (pr["id"], pr["head_commit"]))
    cols = [c.name for c in cur.description]
    latest: dict[str, dict] = {}
    for row in await cur.fetchall():
        d = dict(zip(cols, row))
        latest.setdefault(d["account_id"], d)
    decisions = sorted(latest.values(), key=lambda d: d["created_at"], reverse=True)
    blocked = next((d for d in decisions if d["decision"] == "changes_requested"), None)
    approvers = [d for d in decisions if d["decision"] == "approved"]
    if blocked:
        return blocked, approvers, required
    if approvers and len(approvers) >= required:
        return approvers[0], approvers, required
    return None, approvers, required


def new_failures(results: list[dict]) -> list[dict]:
    """Failures not also seen on the branch the pull request merges into."""
    return [r for r in results if r["status"] == "failed" and r.get("main_status") != "failed"]


def render_comment(pr: dict, st: dict, site_url: str | None, ctx: dict | None = None) -> str:
    """The pull request comment (see comment.py); without ctx, only what the PR row holds."""
    from . import comment
    ctx = ctx or {"site": site_url,
                  "flavor": "github" if pr.get("host") == "github" else "bitbucket"}
    return comment.render(pr, st, ctx)


async def update_comment(conn, pr: dict) -> None:
    from . import workitems
    workitems.later(pr.get("jira_installation"), pr.get("issue_key"))
    try:
        from . import comment
        st = await pr_state(conn, pr)
        ctx = await comment.context(conn, pr, st)
        site = ctx.get("site")
        host = await host_for(conn, pr)
        body = comment.render(pr, st, ctx)
        # Nothing to test (no work item key, such as a dependency update, or no Jira site yet):
        # no new comment on the pull request. The GitHub check still says why, without
        # blocking; an existing comment is kept up to date.
        quiet = not pr.get("issue_key") or not pr.get("jira_installation")
        if quiet and not pr.get("comment_id"):
            await host.publish_check(conn, pr, st, body, site)
            return
        comment_id = await host.put_comment(pr, body)
        if comment_id != pr.get("comment_id"):
            pr["comment_id"] = comment_id
            await conn.execute("update pull_requests set comment_id = %s where id = %s",
                               (comment_id, pr["id"]))
    except Exception:
        log.exception("could not update the PR comment for %s", pr.get("id"))
        return
    try:
        await host.publish_check(conn, pr, st, body, site)
    except Exception:
        log.exception("could not update the TestNinja check for %s", pr.get("id"))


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


# A baseline result the tester could not check because the branch lacks the feature.
ABSENT_BLOCKER = "not on this branch"

BASELINE_STEERING = (
    "This is the {branch} branch, without the pull request's changes. Check these criteria "
    "exactly as written and report what this version does. The pull request may be what adds "
    "a criterion's feature: when this branch does not have what the criterion needs at all "
    "(the control, page or option is not there), record could_not_verify with the blocker "
    f'"{ABSENT_BLOCKER}", not failed. Record failed only when the feature is here and does '
    "not behave as the criterion says.")


# Testers do not always use the exact phrase; these say the same thing ("No split-a-bill screen
# exists on this build", "the screen does not exist in this build").
ABSENT_WORDS = re.compile(
    r"\b(not (on|in) this (branch|build|version)|do(es)?\s?n[o']t exist|"
    r"(is|are) not (there|present|available) (on|in) this|"
    r"(there is|there's) no [\w\s-]{1,40}(screen|page|button|option|field|feature|flow)|"
    r"no [\w\s-]{1,40}(screen|page|button|option|field|feature|flow|line)s? (exists?|on this|in this))",
    re.I)


def baseline_status(status: str, blocker: str | None) -> str:
    """The main-branch result for a criterion: "absent" when the branch lacks the feature."""
    text = (blocker or "").lower()
    if status == "could_not_verify" and (ABSENT_BLOCKER in text or ABSENT_WORDS.search(text)):
        return "absent"
    return status


async def target_preview(conn, pr: dict) -> tuple[str | None, str | None, str | None]:
    """The running app of the branch a pull request merges into: (preview address, branch,
    commit). The address is None when no preview of that commit can be found."""
    branch, commit = pr.get("destination_branch"), pr.get("destination_commit")
    preview = None
    try:
        host = await host_for(conn, pr)
        got_branch, got_commit = await host.target(pr)
        branch, commit = got_branch or branch, got_commit or commit
        if commit:
            found = await previews.discover(
                conn, jira=pr["jira_installation"], host=pr["host"], repo_uuid=pr["repo_uuid"],
                repo_full_name=pr["repo_full_name"], commit=commit, pr_number=None,
                branch=branch, statuses=await host.statuses(pr, commit),
                deployments=await host.deployments(pr, commit))
            preview = found.preview.url if found.preview else None
    except Exception as err:
        log.warning("could not find a preview of %s for %s: %s", branch, pr["id"], err)
    return preview, branch, commit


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
    failed_checks = [(c, s or run["viewport"]) for c, s in await (await conn.execute(
        """select criterion, screen from criterion_results where run_id = %s
             and status = 'failed' order by position""", (run_id,))).fetchall()]
    failed = list(dict.fromkeys(c for c, _ in failed_checks))
    started = await (await conn.execute(
        "select 1 from runs where baseline_of = %s", (run_id,))).fetchone()
    if not failed or started:
        return None
    preview, branch, commit = await target_preview(conn, pr)
    # Phone failures are tried on the target branch's app build, web failures on its preview.
    from . import builds as app_builds
    from . import screens as screen_sizes
    target_builds = await app_builds.for_commit(
        conn, pr["jira_installation"], host=pr["host"], repo_uuid=pr["repo_uuid"],
        repo_full_name=pr["repo_full_name"], commit=commit) if commit else {}
    checks = [(c, sc) for c, sc in failed_checks
              if (sc in screen_sizes.APPS and sc in target_builds)
              or (sc not in screen_sizes.APPS and preview)]
    if not checks:
        phones = any(sc in screen_sizes.APPS for _, sc in failed_checks)
        what = "app build" if phones and not any(
            sc not in screen_sizes.APPS for _, sc in failed_checks) else "preview"
        note = (f"TestNinja found no {what} of `{branch or 'the target branch'}`"
                + (f" (commit `{commit[:7]}`)" if commit else "")
                + ", so it could not check whether these failures already happen there.")
        await conn.execute("update runs set baseline_note = %s where id = %s", (note, run_id))
        return None
    platforms = sorted({sc for _, sc in checks if sc in screen_sizes.APPS})
    conf = await app_builds.settings(conn, pr["jira_installation"]) if platforms else {}
    ticket = {"id": run["issue_id"], "summary": run["ticket_summary"],
              "context": run["ticket_context"]}
    return await insert_and_launch(
        conn, installation_id=run["installation_id"], issue_key=run["issue_key"], ticket=ticket,
        preview=preview if any(sc not in screen_sizes.APPS for _, sc in checks) else None,
        criteria=list(dict.fromkeys(c for c, _ in checks)), trigger="baseline",
        triggered_by=None, steering=BASELINE_STEERING.format(branch=branch or "target"),
        viewport=run["viewport"], checks=checks,
        app_builds={p: app_builds.summary(target_builds[p]) for p in platforms} or None,
        devices={p: conf["devices"][p] for p in platforms} or None,
        account_id=str(run["test_account_id"]) if run["test_account_id"] else None,
        purpose="baseline", baseline_of=run_id, baseline_branch=branch, commit=commit)


async def apply_baseline(baseline_id: str, run_id: str) -> str | None:
    """Copy a baseline run's results onto the PR run it checked. Returns the PR's id."""
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            "select criterion, status, blocker, screen from criterion_results where run_id = %s",
            (baseline_id,))).fetchall()
        for criterion, status, blocker, screen in rows:
            await conn.execute(
                """update criterion_results set main_status = %s
                   where run_id = %s and criterion = %s and status = 'failed'
                     and coalesce(screen, '') = coalesce(%s, screen, '')""",
                (baseline_status(status, blocker), run_id, criterion, screen))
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
            "previewNote": pr.get("preview_note"),
            # GitHub authors are GitHub users, not Atlassian accounts: no account id to match.
            "authorAccountId": pr["author_account_id"] if pr["host"] != "github" else None,
            "authorName": pr.get("author_name"), "fromFork": bool(pr.get("from_fork")),
            "authorMayApprove": self_ok,
            "status": st["status"], "mergeAllowed": st["passes"],
            "currentRunId": str(st["current"]["id"]) if st["current"] else None,
            "approval": {"decision": st["approval"]["decision"],
                         "reason": st["approval"]["reason"],
                         "accountId": st["approval"]["account_id"],
                         "at": st["approval"]["created_at"].isoformat()}
            if st["approval"] else None,
            "approvers": [{"accountId": a["account_id"], "reason": a["reason"],
                           "at": a["created_at"].isoformat()} for a in st["approvers"]],
            "approvalsRequired": st["approvalsRequired"],
            "staleApproval": st["staleApproval"],
            "url": pr_url(pr),
        })
    return out


def pr_url(pr: dict) -> str | None:
    if pr.get("html_url"):
        return pr["html_url"]
    if not pr.get("repo_full_name"):
        return None
    if pr["host"] == "github":
        return f"https://github.com/{pr['repo_full_name']}/pull/{pr['pr_number']}"
    return f"https://bitbucket.org/{pr['repo_full_name']}/pull-requests/{pr['pr_number']}"


async def check_not_author(conn, pr: dict, ctx: ForgeContext,
                           installation_id: str | None = None) -> None:
    """The author of a pull request may not approve it, unless the site allows it. Bitbucket
    authors are Atlassian accounts; a GitHub author is matched through the approver's linked
    GitHub account, which they link once by signing in with GitHub. installation_id: the Jira
    site's, when the decision comes from another product (the Bitbucket pull request card)."""
    inst = installation_id or ctx.installation_id
    if await self_approval_allowed(conn, inst):
        return
    if pr["host"] == "github":
        from .github import github_user_id
        mine = await github_user_id(conn, inst, ctx.account_id)
        if not mine:
            raise HTTPException(403, {
                "error": "Sign in with GitHub once before approving GitHub pull requests, so "
                         "TestNinja can check you did not write this one.",
                "action": "github_sign_in"})
        if pr["author_account_id"] and mine == pr["author_account_id"]:
            raise HTTPException(403, {"error": "You opened this pull request on GitHub, so you "
                                               "cannot approve it. A Jira admin can allow this "
                                               "in TestNinja settings."})
        return
    if pr["author_account_id"] and pr["author_account_id"] == ctx.account_id:
        raise HTTPException(403, {"error": "The author of a pull request cannot approve it. "
                                           "A Jira admin can allow this in TestNinja settings."})


async def in_group(installation_id: str, account_id: str | None, group_id: str) -> bool:
    """Whether a person belongs to a Jira group, read with the app's token."""
    from .reports import site
    from .jira import JiraClient
    if not account_id:
        return False
    cloud_id, token, _ = await site(installation_id)
    if not cloud_id or not token:
        raise HTTPException(503, {"error": "TestNinja cannot reach Jira to check the approver "
                                           "group right now. Try again in a minute."})
    groups = await JiraClient(cloud_id, token).get("/rest/api/3/user/groups",
                                                   accountId=account_id)
    return any(g.get("groupId") == group_id for g in groups or [])


async def check_approver_group(conn, ctx: ForgeContext,
                               installation_id: str | None = None) -> None:
    """Only members of the approver group (when the site set one) may approve or request
    changes."""
    inst = installation_id or ctx.installation_id
    rules = await approval_rules(conn, inst)
    if rules["groupId"] and not await in_group(inst, ctx.account_id, rules["groupId"]):
        raise HTTPException(403, {"error": f"Only members of {rules['groupName'] or 'the '
                                           'approver group'} can review TestNinja results. "
                                           "A Jira admin sets this in TestNinja settings."})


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
        await decide(conn, pr, ctx, body.decision, body.reason)
        return {"pullRequests": await prs_for_issue(conn, ctx.installation_id, pr["issue_key"])}


async def decide(conn, pr: dict, ctx: ForgeContext, decision: str, reason: str | None) -> None:
    """Record an approval or a change request for the pull request's current commit, by the
    person calling, after the site's rules: not the author, the approver group, a reason when
    something did not pass. Used from the work item and from the Bitbucket pull request card;
    the rules are always the linked Jira site's."""
    inst = pr["jira_installation"]
    if True:
        if pr["state"] != "open":
            raise HTTPException(409, {"error": f"This pull request is already {pr['state']}."})
        if decision == "approved":
            await check_not_author(conn, pr, ctx, inst)
        await check_approver_group(conn, ctx, inst)
        st = await pr_state(conn, pr)
        run = st["current"]
        if not run or run["state"] in ("queued", "running"):
            raise HTTPException(409, {"error": "Wait for the test run on the current commit to "
                                               "finish."})
        # Failures that also happen on the target branch were not caused by this pull
        # request, so approving over them needs no reason.
        c = counts(st["results"])
        if (decision == "approved" and (new_failures(st["results"]) or c["could_not_verify"])
                and not (reason or "").strip()):
            raise HTTPException(400, {"error": "Some criteria did not pass. Say why you are "
                                               "approving anyway."})
        if decision == "changes_requested" and not (reason or "").strip():
            raise HTTPException(400, {"error": "Say what needs to change."})
        # With the "new serious accessibility issues need a reason" rule (settings).
        if decision == "approved" and not (reason or "").strip():
            from .design import gate_reason as design_gate
            from .pagechecks import gate_reason
            why = await gate_reason(conn, str(run["id"])) or await design_gate(conn, str(run["id"]))
            if why:
                raise HTTPException(400, {"error": f"There {'is' if why.startswith('1 ') else 'are'} "
                                                   f"{why}. Say why you are approving anyway."})
        await conn.execute(
            """insert into approvals (pull_request_id, commit_sha, run_id, decision, reason,
                                      account_id)
               values (%s, %s, %s, %s, %s, %s)""",
            (pr["id"], pr["head_commit"], run["id"], decision,
             (reason or "").strip() or None, ctx.account_id))
        pr["blocked_reason"] = None
        await update_comment(conn, pr)


@router.post("/forge/settings/bitbucket/list")
async def bitbucket_list(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .accounts import require_settings
    require_settings(ctx)
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select installation_id, workspace_uuid, workspace_slug, linked_jira_installation,
                      last_seen_at from installations where product = 'bitbucket'
                 and app_environment = %s
                 and (linked_jira_installation is null or linked_jira_installation = %s)
               order by last_seen_at desc""", (ctx.environment_type, ctx.installation_id))
        rows = await cur.fetchall()
        self_ok = await self_approval_allowed(conn, ctx.installation_id)
        media = await (await conn.execute(
            "select pr_media from installations where installation_id = %s",
            (ctx.installation_id,))).fetchone()
    return {"workspaces": [{"installationId": r[0], "workspaceUuid": r[1], "name": r[2] or r[1],
                            "linked": r[3] == ctx.installation_id,
                            "lastSeenAt": r[4].isoformat()} for r in rows],
            "allowSelfApproval": self_ok, "prMedia": (media[0] if media else None) or "private"}


class LinkWorkspace(BaseModel):
    installationId: str
    link: bool = True


@router.post("/forge/settings/bitbucket/link")
async def bitbucket_link(body: LinkWorkspace,
                         ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .accounts import require_settings
    require_settings(ctx)
    async with db.pool.connection() as conn:
        # Two sites can have the picker open at the same time. Only move the PRs if
        # this transaction actually claimed (or released) the workspace.
        changed = await conn.execute(
            """update installations set linked_jira_installation = %s
               where installation_id = %s and product = 'bitbucket'
                 and app_environment = %s
                 and (linked_jira_installation = %s or
                      (linked_jira_installation is null and %s))""",
            (ctx.installation_id if body.link else None, body.installationId,
             ctx.environment_type, ctx.installation_id, body.link))
        if changed.rowcount != 1:
            raise HTTPException(409, {"error": "This workspace is no longer available. "
                                              "Refresh Code hosts to see the current list."})
        await conn.execute(
            """update pull_requests set jira_installation = %s where host_installation = %s""",
            (ctx.installation_id if body.link else None, body.installationId))
    return await bitbucket_list(ctx)


class SelfApproval(BaseModel):
    allow: bool


class PrMedia(BaseModel):
    value: str


@router.post("/forge/settings/pr-media")
async def set_pr_media(body: PrMedia, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Where pull request comments may show clips and link the recording (see media.py)."""
    from .accounts import require_settings
    from .media import MEDIA_CHOICES
    from .runs import upsert_installation
    require_settings(ctx)
    if body.value not in MEDIA_CHOICES:
        raise HTTPException(400, {"error": "Choose private, always or never."})
    await upsert_installation(ctx)
    async with db.pool.connection() as conn:
        await conn.execute("update installations set pr_media = %s where installation_id = %s",
                           (body.value, ctx.installation_id))
    return await bitbucket_list(ctx)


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
