"""GitHub: the TestNinja GitHub App.

GitHub sends webhooks to /github/webhook, signed with the app's webhook secret. TestNinja reads
pull requests, commit statuses, check runs and deployment records with a short-lived
installation token, keeps one comment per pull request (as on Bitbucket), and publishes a check
run named "TestNinja" on the head commit. A branch rule that requires that check blocks the
merge until the commit is approved in Jira, as Bitbucket's merge check does.

Connecting GitHub to a Jira site: a Jira admin clicks Connect GitHub in TestNinja settings.
GitHub installs the app, asks the admin to sign in (the app requests user authorization during
installation), and sends them to /github/callback with the installation id, a code, and the
state TestNinja signed for that Jira site. The installation is linked only when the signed-in
GitHub user can manage it, so a made-up installation id links nothing.

Approving GitHub pull requests: Bitbucket and Jira share Atlassian accounts, GitHub does not. A
Jira user links their GitHub account once by signing in with GitHub, so that TestNinja can tell
whether the person approving a pull request wrote it.

Settings (environment): GITHUB_APP_ID, GITHUB_APP_SLUG, GITHUB_CLIENT_ID, and from Secret
Manager GITHUB_APP_PRIVATE_KEY (PEM text; or GITHUB_APP_PRIVATE_KEY_PATH locally),
GITHUB_WEBHOOK_SECRET and GITHUB_CLIENT_SECRET.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import logging
import os
import secrets
import time
from datetime import datetime
from typing import Annotated
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from . import db
from .forge_auth import ForgeContext, forge_context
from .secrets_box import seal, unseal

log = logging.getLogger("testninja.github")
router = APIRouter()

GITHUB_API = os.environ.get("TESTNINJA_GITHUB_API", "https://api.github.com").rstrip("/")
GITHUB_WEB = os.environ.get("TESTNINJA_GITHUB_WEB", "https://github.com").rstrip("/")
CHECK_NAME = "TestNinja"
STATE_LABEL = "github-oauth"          # key label for signed connect/link states
STATE_MINUTES = 30
PR_ACTIONS = {"opened", "reopened", "synchronize", "edited", "ready_for_review",
              "converted_to_draft", "closed"}
_tokens: dict[str, tuple[str, float]] = {}   # installation id -> (token, expiry)


# ---------------------------------------------------------------- configuration and tokens

def app_id() -> str | None:
    return os.environ.get("GITHUB_APP_ID") or None


def app_slug() -> str:
    return os.environ.get("GITHUB_APP_SLUG", "testninja")


def configured() -> bool:
    return bool(app_id() and _private_key() and os.environ.get("GITHUB_WEBHOOK_SECRET"))


def _private_key() -> str | None:
    key = os.environ.get("GITHUB_APP_PRIVATE_KEY")
    if key:
        return key
    path = os.environ.get("GITHUB_APP_PRIVATE_KEY_PATH")
    if path and os.path.exists(path):
        with open(path) as f:
            return f.read()
    return None


def app_jwt() -> str:
    """A ten-minute token that proves a request comes from the app itself."""
    if not app_id() or not _private_key():
        raise GitHubError(503, "The TestNinja GitHub App is not set up on this server")
    now = int(time.time())
    return jwt.encode({"iat": now - 60, "exp": now + 540, "iss": app_id()}, _private_key(),
                      algorithm="RS256")


class GitHubError(RuntimeError):
    def __init__(self, status: int, text: str):
        super().__init__(f"GitHub answered {status}: {text[:300]}")
        self.status = status


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "TestNinja"}


async def installation_token(installation_id: str | int) -> str:
    """An installation token, reused until five minutes before it expires (they last an hour)."""
    key = str(installation_id)
    cached = _tokens.get(key)
    if cached and cached[1] - time.time() > 300:
        return cached[0]
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(f"{GITHUB_API}/app/installations/{key}/access_tokens",
                            headers=_headers(app_jwt()))
    if r.status_code >= 400:
        raise GitHubError(r.status_code, r.text)
    data = r.json()
    expires = datetime.fromisoformat(data["expires_at"]).timestamp()
    _tokens[key] = (data["token"], expires)
    return data["token"]


class GitHubClient:
    """Calls GitHub as one installation of the app. `repo` is always "owner/name"."""

    def __init__(self, installation_id: str | int):
        self.installation_id = str(installation_id)

    async def _req(self, method: str, path: str, **kw) -> dict | list:
        token = await installation_token(self.installation_id)
        async with httpx.AsyncClient(timeout=20) as http:
            r = await http.request(method, GITHUB_API + path, headers=_headers(token), **kw)
        if r.status_code >= 400:
            raise GitHubError(r.status_code, f"{method} {path}: {r.text}")
        return r.json() if r.content else {}

    async def pull_request(self, repo: str, number: int) -> dict:
        return await self._req("GET", f"/repos/{repo}/pulls/{number}")

    async def branch_head(self, repo: str, branch: str) -> str | None:
        """The commit a branch points at. The combined status answers with the commit it
        resolved, and needs only the statuses permission."""
        return (await self._req("GET", f"/repos/{repo}/commits/{branch}/status",
                                params={"per_page": 1})).get("sha")

    async def statuses(self, repo: str, commit: str) -> list[dict]:
        """The commit's statuses and other apps' check runs, in the shape previews reads."""
        out = []
        combined = await self._req("GET", f"/repos/{repo}/commits/{commit}/status",
                                   params={"per_page": 100})
        for st in combined.get("statuses") or []:
            out.append({"state": {"pending": "PENDING", "success": "SUCCESS",
                                  "failure": "FAILED", "error": "FAILED"}.get(st.get("state"), ""),
                        "name": st.get("context"), "url": st.get("target_url"),
                        "description": st.get("description")})
        runs = await self._req("GET", f"/repos/{repo}/commits/{commit}/check-runs",
                               params={"per_page": 100})
        for cr in runs.get("check_runs") or []:
            if str((cr.get("app") or {}).get("id")) == str(app_id()):
                continue                       # TestNinja's own check is not a build
            state = check_state(cr.get("status"), cr.get("conclusion"))
            if state is None:
                continue
            output = cr.get("output") or {}
            out.append({"state": state, "name": cr.get("name"), "url": cr.get("details_url"),
                        "description": "\n".join(t for t in (output.get("title"),
                                                             (output.get("summary") or "")[:4000])
                                                 if t)})
        return out

    async def deployments(self, repo: str, commit: str, limit: int = 10) -> list[dict]:
        """Deployment records for the commit, newest first, with each one's latest state."""
        listed = await self._req("GET", f"/repos/{repo}/deployments",
                                 params={"sha": commit, "per_page": limit})
        out = []
        for d in listed[:limit] if isinstance(listed, list) else []:
            st = await self._req("GET", f"/repos/{repo}/deployments/{d['id']}/statuses",
                                 params={"per_page": 1})
            latest = st[0] if isinstance(st, list) and st else {}
            app = (d.get("performed_via_github_app") or {}).get("name")
            out.append({"id": d["id"], "environment": d.get("environment"),
                        "state": latest.get("state") or "pending",
                        "url": latest.get("environment_url") or None,
                        "by": app or ((d.get("creator") or {}).get("login") or "").replace("[bot]", ""),
                        "production": bool(d.get("production_environment"))})
        return out

    async def comments(self, repo: str, number: int) -> list[dict]:
        return await self._req("GET", f"/repos/{repo}/issues/{number}/comments",
                               params={"per_page": 100})

    async def put_comment(self, repo: str, number: int, body: str, comment_id: str | None) -> str:
        if comment_id:
            try:
                await self._req("PATCH", f"/repos/{repo}/issues/comments/{comment_id}",
                                json={"body": body})
                return comment_id
            except GitHubError as err:  # deleted by someone: post a new one
                log.warning("comment update failed, posting a new one: %s", err)
        made = await self._req("POST", f"/repos/{repo}/issues/{number}/comments",
                               json={"body": body})
        return str(made.get("id"))

    async def react(self, repo: str, comment_id: str | int, content: str = "eyes") -> None:
        await self._req("POST", f"/repos/{repo}/issues/comments/{comment_id}/reactions",
                        json={"content": content})

    async def create_check(self, repo: str, fields: dict) -> int:
        return int((await self._req("POST", f"/repos/{repo}/check-runs", json=fields))["id"])

    async def update_check(self, repo: str, check_run_id: int, fields: dict) -> None:
        await self._req("PATCH", f"/repos/{repo}/check-runs/{check_run_id}", json=fields)


def check_state(status: str | None, conclusion: str | None) -> str | None:
    """A check run in build-status terms; None for ones that say nothing (skipped, neutral)."""
    if status != "completed":
        return "IN_PROGRESS"
    return {"success": "SUCCESS", "failure": "FAILED", "timed_out": "FAILED",
            "startup_failure": "FAILED", "action_required": "FAILED",
            "cancelled": "STOPPED"}.get(conclusion or "")


# ---------------------------------------------------------------- the pull request, as shared code sees it

class GitHubHost:
    """The GitHub side of the steps both code hosts share (see pullrequests.BitbucketHost)."""
    name = "GitHub"

    def __init__(self, installation_id: str):
        self.gh = GitHubClient(installation_id)

    async def statuses(self, pr: dict, commit: str) -> list[dict]:
        return await self.gh.statuses(pr["repo_full_name"], commit)

    async def deployments(self, pr: dict, commit: str) -> list[dict]:
        return await self.gh.deployments(pr["repo_full_name"], commit)

    async def changed_files(self, pr: dict) -> list[dict]:
        """Files the pull request changes (at most 300), with a short piece of each patch."""
        out: list[dict] = []
        for page in range(1, 4):
            files = await self.gh._req("GET", f"/repos/{pr['repo_full_name']}/pulls/"
                                       f"{pr['pr_number']}/files",
                                       params={"per_page": 100, "page": page})
            out += [{"path": f.get("filename"), "added": f.get("additions") or 0,
                     "removed": f.get("deletions") or 0, "status": f.get("status"),
                     "patch": (f.get("patch") or "")[:1200]} for f in files or []]
            if len(files or []) < 100:
                break
        return out

    async def diff_text(self, pr: dict, limit: int = 80_000) -> str:
        """The pull request's whole change as a unified diff (cut at `limit` characters)."""
        token = await installation_token(self.gh.installation_id)
        async with httpx.AsyncClient(timeout=30) as http:
            r = await http.get(f"{GITHUB_API}/repos/{pr['repo_full_name']}/pulls/{pr['pr_number']}",
                               headers={**_headers(token), "Accept": "application/vnd.github.v3.diff"})
        if r.status_code >= 400:
            raise GitHubError(r.status_code, f"diff: {r.text[:200]}")
        return r.text[:limit]

    async def comment_texts(self, pr: dict) -> list[str]:
        return [c.get("body") or "" for c in await self.gh.comments(pr["repo_full_name"],
                                                                    pr["pr_number"])
                if str(c.get("id")) != (pr.get("comment_id") or "")
                and not ours(c)]

    async def put_comment(self, pr: dict, body: str) -> str:
        return await self.gh.put_comment(pr["repo_full_name"], pr["pr_number"], body,
                                         pr.get("comment_id"))

    async def new_comment(self, pr: dict, body: str) -> str:
        """A separate comment (not TestNinja's own, which is edited in place)."""
        return await self.gh.put_comment(pr["repo_full_name"], pr["pr_number"], body, None)

    async def reply(self, pr: dict, comment_id, body: str, command: str | None) -> None:
        """GitHub has no threads on pull request comments: quote the command, then answer."""
        quoted = "\n".join(f"> {line}" for line in (command or "").strip().splitlines()[:3])
        await self.gh.put_comment(pr["repo_full_name"], pr["pr_number"],
                                  (quoted + "\n\n" if quoted else "") + body, None)

    async def target(self, pr: dict) -> tuple[str | None, str | None]:
        """The branch the pull request merges into, and the commit it points at now."""
        data = await self.gh.pull_request(pr["repo_full_name"], pr["pr_number"])
        branch = (data.get("base") or {}).get("ref") or pr.get("destination_branch")
        head = await self.gh.branch_head(pr["repo_full_name"], branch) if branch else None
        return branch, head or (data.get("base") or {}).get("sha")

    async def publish_check(self, conn, pr: dict, st: dict, body: str, site: str | None) -> None:
        """Keep the TestNinja check run on the head commit in step with the comment."""
        if pr.get("state") != "open" or not pr.get("head_commit"):
            return
        fields = check_fields(pr, st, site, body)
        result = f"{fields['status']}:{fields.get('conclusion') or ''}:"
        digest = result + hashlib.sha256(
            json.dumps(fields, sort_keys=True).encode()).hexdigest()[:32]
        repo, head = pr["repo_full_name"], pr["head_commit"]
        same_commit = pr.get("check_sha") == head and pr.get("check_run_id")
        if same_commit and pr.get("check_digest") == digest:
            return
        # A finished check run cannot go back to queued or in progress (GitHub keeps the old
        # conclusion), so a new state after it goes on a new check run for the same commit.
        # GitHub shows, and branch rules require, the newest check run of a name.
        finished = (pr.get("check_digest") or "").startswith("completed:")
        # Same result, new words (a failure analysis arrived, a reviewer left a note): the
        # finished check run takes the new text in place.
        reworded = finished and fields["status"] == "completed" and \
            (pr.get("check_digest") or "").startswith(result)
        check_id = pr.get("check_run_id") if same_commit and (not finished or reworded) else None
        if check_id:
            try:
                await self.gh.update_check(repo, check_id, fields)
            except GitHubError as err:
                log.warning("check run update failed, creating one: %s", err)
                check_id = None
        if not check_id:
            check_id = await self.gh.create_check(repo, {"name": CHECK_NAME, "head_sha": head,
                                                         "external_id": str(pr["id"]), **fields})
            old = pr.get("check_run_id")
            if old and pr.get("check_sha") != head and not finished:
                try:   # the earlier commit's check would otherwise say "Testing" for ever
                    await self.gh.update_check(repo, old, {
                        "status": "completed", "conclusion": "neutral",
                        "output": {"title": f"Outdated: commit {head[:7]} was pushed after this one",
                                   "summary": "TestNinja tests the pull request's latest commit."}})
                except GitHubError as err:
                    log.info("could not close the earlier check run: %s", err)
        pr.update(check_run_id=check_id, check_sha=head, check_digest=digest)
        await conn.execute(
            """update pull_requests set check_run_id = %s, check_sha = %s, check_digest = %s
               where id = %s""", (check_id, head, digest, pr["id"]))


def ours(comment: dict) -> bool:
    """A comment TestNinja itself wrote."""
    via = (comment.get("performed_via_github_app") or {}).get("id")
    login = (comment.get("user") or {}).get("login") or ""
    return (bool(via) and str(via) == str(app_id())) or login == f"{app_slug()}[bot]"


def check_fields(pr: dict, st: dict, site_url: str | None, summary: str) -> dict:
    """The check run for the pull request's state: the same status text as everywhere else.

    Only success passes a required check; neutral does too, and is used when TestNinja has no
    work item to test, so it never blocks a merge it cannot judge."""
    key = pr.get("issue_key")
    details = (f"{site_url.rstrip('/')}/browse/{key}" if key and site_url
               else pr.get("html_url") or f"{GITHUB_WEB}/{pr.get('repo_full_name')}")
    text, conclusion = st["status"], None
    if st["passes"]:
        status, conclusion = "completed", "success"
    elif not pr.get("jira_installation"):
        status, conclusion = "completed", "neutral"
        text = "Not connected to a Jira site, so TestNinja does not block this merge"
    elif not key:
        status, conclusion = "completed", "neutral"
        text = "No Jira work item key in the branch name or title, so TestNinja does not block this merge"
    elif text == "Testing":
        status = "in_progress"
    elif text in ("Queued", "Waiting for preview", "Pull request is a draft"):
        status = "queued"
    elif text == "Preview build failed" or text.startswith("Changes requested"):
        status, conclusion = "completed", "failure"
    else:                                   # Awaiting approval, a setup problem, a run error
        status, conclusion = "completed", "action_required"
    fields = {"status": status, "details_url": details,
              "output": {"title": text[:250], "summary": summary[:60000]}}
    if conclusion:
        fields["conclusion"] = conclusion
    return fields


# ---------------------------------------------------------------- webhooks

def verify_signature(body: bytes, signature: str | None) -> None:
    secret = os.environ.get("GITHUB_WEBHOOK_SECRET")
    if not secret:
        raise HTTPException(503, {"error": "GitHub is not set up on this server"})
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not signature or not hmac.compare_digest(expected, signature):
        raise HTTPException(401, {"error": "bad signature"})


@router.post("/github/webhook")
async def webhook(request: Request) -> dict:
    """Events from the GitHub App (answered at once; the work runs afterwards)."""
    from .pullrequests import in_background
    body = await request.body()
    verify_signature(body, request.headers.get("x-hub-signature-256"))
    event = request.headers.get("x-github-event", "")
    p = json.loads(body or b"{}")
    inst = str((p.get("installation") or {}).get("id") or "")
    action = p.get("action")
    if event == "installation":
        await on_installation(p)
    elif event == "installation_repositories":
        await save_installation(p.get("installation") or {})
    elif not inst:
        pass  # events from outside an installation (a ping when the app is created): nothing to do
    elif event == "pull_request" and action in PR_ACTIONS:
        in_background(on_pull_request(inst, p["pull_request"], p["repository"]))
    elif event == "issue_comment" and action == "created" and \
            "pull_request" in (p.get("issue") or {}) and not ours(p.get("comment") or {}):
        in_background(on_comment(inst, p))
    elif event == "status":
        in_background(sync_commit(inst, p["repository"], p.get("sha")))
    elif event == "deployment_status":
        in_background(sync_commit(inst, p["repository"], (p.get("deployment") or {}).get("sha")))
    elif event == "check_run":
        cr = p.get("check_run") or {}
        if str((cr.get("app") or {}).get("id")) == str(app_id()):
            if action == "rerequested":
                actor = (p.get("sender") or {}).get("login")
                in_background(on_rerun_requested(inst, p["repository"], cr.get("head_sha"), actor))
        elif action == "completed":
            in_background(sync_commit(inst, p["repository"], cr.get("head_sha")))
    return {"ok": True}


async def save_installation(inst: dict) -> None:
    if not inst.get("id"):
        return
    account = inst.get("account") or {}
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into github_installations (installation_id, account_login, account_id,
                                                 account_type, repository_selection)
               values (%s, %s, %s, %s, %s)
               on conflict (installation_id) do update set
                 account_login = excluded.account_login, account_id = excluded.account_id,
                 account_type = excluded.account_type, updated_at = now(), removed_at = null,
                 repository_selection = coalesce(excluded.repository_selection,
                                                 github_installations.repository_selection)""",
            (inst["id"], account.get("login") or "?", account.get("id"), account.get("type"),
             inst.get("repository_selection")))


async def on_installation(p: dict) -> None:
    inst = p.get("installation") or {}
    action = p.get("action")
    await save_installation(inst)
    if action in ("deleted", "suspend", "unsuspend"):
        async with db.pool.connection() as conn:
            if action == "deleted":
                await conn.execute(
                    """update github_installations set removed_at = now(),
                              linked_jira_installation = null where installation_id = %s""",
                    (inst["id"],))
                await conn.execute(
                    """update pull_requests set jira_installation = null
                       where host = 'github' and host_installation = %s""", (str(inst["id"]),))
            else:
                await conn.execute(
                    """update github_installations set suspended_at = %s
                       where installation_id = %s""",
                    (datetime.now().astimezone() if action == "suspend" else None, inst["id"]))
        _tokens.pop(str(inst["id"]), None)


async def linked_jira(conn, installation_id: str) -> str | None:
    row = await (await conn.execute(
        """select linked_jira_installation from github_installations
           where installation_id = %s and removed_at is null and suspended_at is null""",
        (int(installation_id),))).fetchone()
    return row[0] if row else None


async def save_pull_request(installation_id: str, data: dict, repository: dict) -> str:
    from .pullrequests import upsert_pr
    head, base = data.get("head") or {}, data.get("base") or {}
    state = ("merged" if data.get("merged") or data.get("merged_at")
             else "declined" if data.get("state") == "closed" else "open")
    head_repo = (head.get("repo") or {}).get("id")
    async with db.pool.connection() as conn:
        jira = await linked_jira(conn, installation_id)
    return await upsert_pr(
        host="github", host_installation=installation_id, jira_installation=jira,
        workspace=(repository.get("owner") or {}).get("login"), repo_uuid=str(repository["id"]),
        repo_slug=repository.get("name"), repo_full_name=repository.get("full_name"),
        number=int(data["number"]), title=data.get("title"),
        author=str((data.get("user") or {}).get("id") or ""),
        author_name=(data.get("user") or {}).get("login"), branch=head.get("ref"),
        head=head.get("sha"), state=state, draft=bool(data.get("draft")),
        dest_branch=base.get("ref"), dest_commit=base.get("sha"), html_url=data.get("html_url"),
        from_fork=bool(head_repo and head_repo != repository.get("id")),
        repo_private=repository.get("private"))


async def on_pull_request(installation_id: str, data: dict, repository: dict) -> None:
    from .pullrequests import sync
    pr_id = await save_pull_request(installation_id, data, repository)
    await sync(pr_id, description=data.get("body"))


async def pr_id_for(installation_id: str, repository: dict, number: int) -> str | None:
    """The pull request's id, reading it from GitHub first if TestNinja has not seen it."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select id from pull_requests where host = 'github' and repo_uuid = %s
               and pr_number = %s""", (str(repository["id"]), number))).fetchone()
    if row:
        return str(row[0])
    data = await GitHubClient(installation_id).pull_request(repository["full_name"], number)
    return await save_pull_request(installation_id, data, repository)


async def on_comment(installation_id: str, p: dict) -> None:
    """A /testninja command, or any other comment (a preview bot may post the address)."""
    from .pullrequests import answer_command, comment_command, sync
    comment, repository = p["comment"], p["repository"]
    pr_id = await pr_id_for(installation_id, repository, int(p["issue"]["number"]))
    cmd, line = comment_command(comment.get("body") or "")
    if not cmd:
        await sync(pr_id)
        return
    try:
        await GitHubClient(installation_id).react(repository["full_name"], comment["id"])
    except GitHubError as err:
        log.info("could not react to the command: %s", err)
    actor = (comment.get("user") or {}).get("login")
    await answer_command(pr_id, comment["id"], f"github:{actor}" if actor else None, cmd, line)


async def sync_commit(installation_id: str, repository: dict, sha: str | None) -> None:
    """A build status, check run or deployment changed on a commit: look again at the open
    pull requests whose head it is."""
    from .pullrequests import sync
    if not sha:
        return
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select id from pull_requests where host = 'github' and host_installation = %s
                 and repo_uuid = %s and state = 'open' and head_commit = %s""",
            (installation_id, str(repository["id"]), sha))).fetchall()
    for (pr_id,) in rows:
        await sync(str(pr_id))


async def on_rerun_requested(installation_id: str, repository: dict, sha: str | None,
                             actor: str | None) -> None:
    """Re-run on the TestNinja check in GitHub: test the commit again."""
    from .pullrequests import answer_command
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select id from pull_requests where host = 'github' and host_installation = %s
                 and repo_uuid = %s and state = 'open' and head_commit = %s""",
            (installation_id, str(repository["id"]), sha or ""))).fetchall()
    for (pr_id,) in rows:
        await answer_command(str(pr_id), None, f"github:{actor}" if actor else None,
                             {"action": "rerun", "steering": None, "viewport": "desktop"}, None,
                             reply=False)


# ---------------------------------------------------------------- connecting, signing in

def make_state(purpose: str, jira_installation: str, account_id: str | None) -> str:
    return seal(STATE_LABEL, json.dumps({
        "p": purpose, "j": jira_installation, "a": account_id,
        "e": int(time.time()) + STATE_MINUTES * 60, "n": secrets.token_hex(6)}))


def read_state(token: str | None) -> dict | None:
    if not token:
        return None
    try:
        state = json.loads(unseal(STATE_LABEL, token))
    except Exception:  # noqa: BLE001  (anything unreadable is simply not ours)
        return None
    return state if state.get("e", 0) > time.time() else None


def install_url(jira_installation: str, account_id: str | None) -> str:
    return (f"{GITHUB_WEB}/apps/{app_slug()}/installations/new?"
            + urlencode({"state": make_state("install", jira_installation, account_id)}))


def sign_in_url(jira_installation: str, account_id: str | None) -> str:
    from .previews import public_url
    return (f"{GITHUB_WEB}/login/oauth/authorize?"
            + urlencode({"client_id": os.environ.get("GITHUB_CLIENT_ID", ""),
                         "redirect_uri": f"{public_url()}/github/callback",
                         "state": make_state("user", jira_installation, account_id)}))


def page(title: str, text: str, ok: bool = True) -> HTMLResponse:
    color = "#1e7a46" if ok else "#c0392b"
    return HTMLResponse(
        f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>TestNinja</title><body style="font:16px/1.5 system-ui,sans-serif;color:#1e1f21;
max-width:560px;margin:72px auto;padding:0 20px"><p style="font-weight:600;color:#e8590c;
margin:0 0 24px">TestNinja</p><h1 style="font-size:22px;margin:0 0 12px;color:{color}">
{html.escape(title)}</h1><p style="margin:0">{text}</p></body>""",
        status_code=200 if ok else 400)


async def _user_token(code: str) -> str:
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(f"{GITHUB_WEB}/login/oauth/access_token",
                            headers={"Accept": "application/json"},
                            data={"client_id": os.environ.get("GITHUB_CLIENT_ID", ""),
                                  "client_secret": os.environ.get("GITHUB_CLIENT_SECRET", ""),
                                  "code": code})
    token = r.json().get("access_token") if r.status_code == 200 else None
    if not token:
        raise GitHubError(r.status_code, r.text)
    return token


async def _user_get(token: str, path: str, **params) -> dict:
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.get(GITHUB_API + path, headers=_headers(token), params=params)
    if r.status_code >= 400:
        raise GitHubError(r.status_code, r.text)
    return r.json()


@router.get("/github/callback")
async def callback(code: Annotated[str | None, Query()] = None,
                   state: Annotated[str | None, Query()] = None,
                   installation_id: Annotated[str | None, Query()] = None,
                   setup_action: Annotated[str | None, Query()] = None,
                   error: Annotated[str | None, Query()] = None) -> HTMLResponse:
    """Where GitHub sends people back after installing the app or signing in with GitHub."""
    if error:
        return page("GitHub was not connected", "GitHub sign-in was cancelled. Start again from "
                    "TestNinja in Jira.", ok=False)
    st = read_state(state)
    if not st:
        if installation_id:
            return page("TestNinja is installed on GitHub",
                        "To connect it to Jira, open TestNinja settings in Jira and click "
                        "<b>Connect GitHub</b>.")
        return page("This link has expired", "Start again from TestNinja in Jira.", ok=False)
    if not code:
        return page("GitHub did not finish signing you in",
                    "Start again from TestNinja in Jira.", ok=False)
    try:
        token = await _user_token(code)
        user = await _user_get(token, "/user")
    except GitHubError as err:
        log.warning("GitHub sign-in failed: %s", err)
        return page("GitHub did not accept the sign-in", "Start again from TestNinja in Jira.",
                    ok=False)
    async with db.pool.connection() as conn:
        if st.get("a"):
            await conn.execute(
                """insert into github_users (jira_installation, account_id, github_user_id,
                                             github_login)
                   values (%s, %s, %s, %s)
                   on conflict (jira_installation, account_id) do update set
                     github_user_id = excluded.github_user_id,
                     github_login = excluded.github_login, linked_at = now()""",
                (st["j"], st["a"], user["id"], user["login"]))
    login = html.escape(user["login"])
    if st["p"] != "install":
        return page(f"Signed in as {user['login']}",
                    f"Your GitHub account <b>{login}</b> is linked to your Jira account in "
                    "TestNinja. Close this tab and approve the pull request in Jira.")
    if not installation_id or not installation_id.isdigit():
        return page("GitHub did not say where TestNinja was installed",
                    "Start again from TestNinja settings in Jira.", ok=False)
    # Only an installation the signed-in person can manage may be linked.
    mine, page_no = set(), 1
    try:
        while page_no <= 5:
            got = await _user_get(token, "/user/installations", per_page=100, page=page_no)
            mine |= {str(i["id"]) for i in got.get("installations") or []}
            if len(got.get("installations") or []) < 100:
                break
            page_no += 1
    except GitHubError as err:
        log.warning("could not list the user's installations: %s", err)
    if installation_id not in mine:
        return page("TestNinja could not confirm this installation",
                    f"GitHub says <b>{login}</b> cannot manage that installation of TestNinja. "
                    "Sign in with an account that can, then try again.", ok=False)
    return await link_installation(st, int(installation_id), user["login"])


async def app_get(path: str) -> dict:
    """A GET as the app itself (not as one installation)."""
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.get(GITHUB_API + path, headers=_headers(app_jwt()))
    if r.status_code >= 400:
        raise GitHubError(r.status_code, r.text)
    return r.json()


async def link_installation(st: dict, installation_id: int, login: str) -> HTMLResponse:
    from .pullrequests import in_background, sync
    try:
        await save_installation(await app_get(f"/app/installations/{installation_id}"))
    except GitHubError as err:   # the installation webhook may have saved it already
        log.warning("could not read installation %s: %s", installation_id, err)
    async with db.pool.connection() as conn:
        known = await (await conn.execute(
            "select 1 from github_installations where installation_id = %s",
            (installation_id,))).fetchone()
        if not known:
            return page("TestNinja could not read that installation",
                        "GitHub did not say which account TestNinja was installed on. Try "
                        "again in a minute.", ok=False)
        row = await (await conn.execute(
            """update github_installations set linked_jira_installation = %s, linked_by = %s,
                      linked_at = now(), updated_at = now()
               where installation_id = %s
                 and (linked_jira_installation is null or linked_jira_installation = %s)
               returning account_login""",
            (st["j"], st.get("a"), installation_id, st["j"]))).fetchone()
        if not row:
            return page("Already connected elsewhere",
                        "This GitHub installation of TestNinja is connected to another Jira "
                        "site. Disconnect it there first.", ok=False)
        await conn.execute(
            """update pull_requests set jira_installation = %s
               where host = 'github' and host_installation = %s""",
            (st["j"], str(installation_id)))
        site = await (await conn.execute(
            "select site_url from installations where installation_id = %s",
            (st["j"],))).fetchone()
        open_prs = await (await conn.execute(
            """select id from pull_requests where host = 'github' and host_installation = %s
                 and state = 'open'""", (str(installation_id),))).fetchall()
    for (pr_id,) in open_prs:
        in_background(sync(str(pr_id)))
    where = html.escape((site[0] if site and site[0] else "your Jira site")
                        .replace("https://", ""))
    return page("GitHub is connected",
                f"TestNinja on <b>{where}</b> now tests pull requests in "
                f"<b>{html.escape(row[0])}</b>'s repositories that name a Jira work item. "
                "Close this tab and go back to Jira.")


# ---------------------------------------------------------------- Forge routes

async def settings_view(installation_id: str, account_id: str | None) -> dict:
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select installation_id, account_login, account_type, repository_selection,
                      linked_at, suspended_at
               from github_installations
               where linked_jira_installation = %s and removed_at is null
               order by linked_at""", (installation_id,))).fetchall()
        me = await (await conn.execute(
            """select github_login from github_users where jira_installation = %s
                 and account_id = %s""", (installation_id, account_id))).fetchone()
    out = []
    for i, login, kind, selection, linked_at, suspended in rows:
        manage = (f"{GITHUB_WEB}/organizations/{login}/settings/installations/{i}"
                  if kind == "Organization" else f"{GITHUB_WEB}/settings/installations/{i}")
        out.append({"installationId": str(i), "account": login, "accountType": kind,
                    "repositorySelection": selection, "manageUrl": manage,
                    "linkedAt": linked_at.isoformat() if linked_at else None,
                    "suspended": bool(suspended)})
    return {"configured": configured(), "installations": out,
            "appUrl": f"{GITHUB_WEB}/apps/{app_slug()}", "myLogin": me[0] if me else None}


@router.post("/forge/settings/github/get")
async def github_get(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    return await settings_view(ctx.installation_id, ctx.account_id)


@router.post("/forge/settings/github/connect")
async def github_connect(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """The address that installs the app on GitHub and links it to this Jira site."""
    from .accounts import require_settings
    from .runs import upsert_installation
    require_settings(ctx)
    if not configured():
        raise HTTPException(503, {"error": "GitHub is not set up on this TestNinja server yet."})
    await upsert_installation(ctx)
    return {"url": install_url(ctx.installation_id, ctx.account_id)}


class Installation(BaseModel):
    installationId: str


@router.post("/forge/settings/github/disconnect")
async def github_disconnect(body: Installation,
                            ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .accounts import require_settings
    require_settings(ctx)
    if not body.installationId.isdigit():
        raise HTTPException(400, {"error": "unknown installation"})
    async with db.pool.connection() as conn:
        await conn.execute(
            """update github_installations set linked_jira_installation = null,
                      linked_by = null, linked_at = null, updated_at = now()
               where installation_id = %s and linked_jira_installation = %s""",
            (int(body.installationId), ctx.installation_id))
        await conn.execute(
            """update pull_requests set jira_installation = null
               where host = 'github' and host_installation = %s and jira_installation = %s""",
            (body.installationId, ctx.installation_id))
    return await settings_view(ctx.installation_id, ctx.account_id)


@router.post("/forge/jira/github/sign-in")
async def github_sign_in(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """For approvers: link this Jira user's GitHub account by signing in with GitHub."""
    if not configured():
        raise HTTPException(503, {"error": "GitHub is not set up on this TestNinja server yet."})
    return {"url": sign_in_url(ctx.installation_id, ctx.account_id)}


async def github_user_id(conn, jira_installation: str, account_id: str | None) -> str | None:
    row = await (await conn.execute(
        """select github_user_id from github_users where jira_installation = %s
             and account_id = %s""", (jira_installation, account_id))).fetchone()
    return str(row[0]) if row else None
