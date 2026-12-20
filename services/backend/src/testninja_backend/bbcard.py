"""TestNinja on the Bitbucket pull request page (the Bitbucket app's bitbucket:repoPullRequestCard).

The card in the pull request's sidebar shows what the merge check says, the work item it tests
and its Confluence pages, the result of the run on the current commit with each criterion, the
recording when the site allows pictures for this repository, and who approved. Reviewers can
approve the tested commit or request changes right there: Bitbucket and Jira share Atlassian
accounts, so the linked Jira site's rules apply unchanged (not the author, the approver group,
a reason when something did not pass). "Test again" takes the same words as a /testninja
comment ("on a phone", "from Germany", or instructions for the tester).

The pull request is always the one the signed invocation names when it names one, and it must
belong to the workspace the call comes from.
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, forge_tokens
from .summary import counts

log = logging.getLogger("testninja.bbcard")
router = APIRouter()

# Display names of reviewers, read from Bitbucket (the frame cannot ask Jira), kept an hour.
_names: dict[str, tuple[str | None, float]] = {}


class CardRequest(BaseModel):
    repository: str | None = None      # the repository's uuid, from the card's context
    pullRequest: int | None = None


class CardDecision(CardRequest):
    decision: str = Field(pattern="^(approved|changes_requested)$")
    reason: str | None = Field(default=None, max_length=2000)


class CardRerun(CardRequest):
    instructions: str | None = Field(default=None, max_length=2000)


def _signed_target(ctx: ForgeContext) -> tuple[str | None, int | None]:
    """The repository and pull request the invocation token names, if it names them."""
    c = ctx.claims.get("context") or {}
    ext = c.get("extension") or {}
    repo = (ext.get("repository") or c.get("repository") or {})
    pr = (ext.get("pullRequest") or c.get("pullRequest") or {})
    uuid = repo.get("uuid") if isinstance(repo, dict) else None
    number = pr.get("id") if isinstance(pr, dict) else None
    try:
        return uuid, int(number) if number is not None else None
    except (TypeError, ValueError):
        return uuid, None


def _norm(uuid: str | None) -> str | None:
    if not uuid:
        return None
    u = uuid.strip()
    return u if u.startswith("{") else "{" + u + "}"


async def _find(conn, ctx: ForgeContext, body: CardRequest) -> dict | None:
    if ctx.product != "bitbucket":
        raise HTTPException(403, {"error": "This card belongs to the Bitbucket app."})
    signed_repo, signed_pr = _signed_target(ctx)
    repo = _norm(signed_repo or body.repository)
    number = signed_pr or body.pullRequest
    if signed_repo and body.repository and _norm(body.repository) != repo:
        raise HTTPException(403, {"error": "The card asked about another repository."})
    if not repo or not number:
        raise HTTPException(400, {"error": "Open the card on a pull request."})
    from .pullrequests import load_pr
    row = await (await conn.execute(
        """select id from pull_requests where host = 'bitbucket' and repo_uuid = %s
           and pr_number = %s and host_installation = %s""",
        (repo, number, ctx.installation_id))).fetchone()
    return await load_pr(conn, str(row[0])) if row else None


async def _card(conn, ctx: ForgeContext, pr: dict | None) -> dict:
    from . import comment
    from .media import watch_url
    from .pullrequests import pr_state, self_approval_allowed
    if not pr:
        return {"state": "unseen", "message": "TestNinja has not seen this pull request yet. "
                                             "It picks it up with the next push or comment."}
    base = {"pr": {"number": pr["pr_number"], "title": pr["title"], "state": pr["state"],
                   "draft": pr["draft"], "commit": pr["head_commit"],
                   "previewUrl": pr["preview_url"], "previewNote": pr.get("preview_note")},
            "accountId": ctx.account_id}
    if not pr["jira_installation"]:
        return {**base, "state": "unlinked", "message": "This workspace is not connected to a "
                "Jira site yet. A Jira admin connects it in TestNinja settings, under Code hosts."}
    if not pr["issue_key"]:
        return {**base, "state": "no_item", "message": "There is no Jira work item key in the "
                "branch name or title, so TestNinja has no acceptance criteria to test and does "
                "not block this merge."}
    st = await pr_state(conn, pr)
    info = await comment.context(conn, pr, st)
    site = (info.get("site") or "").rstrip("/")
    run = st["current"]
    media = bool(info.get("media"))
    details = info.get("details") or {}
    results = []
    for r in st["results"]:
        d = details.get(r["position"]) or {}
        results.append({
            "position": r["position"], "criterion": r["criterion"], "status": r["status"],
            "mainStatus": r.get("main_status"), "screen": r["screen"], "place": r["place"],
            "expected": d.get("expected"), "observed": d.get("observed"),
            "watch": watch_url(str(run["id"]), r["position"], for_pr=True)
            if media and run and (info.get("evidence") or {}).get("recording") else None,
        })
    self_ok = await self_approval_allowed(conn, pr["jira_installation"])
    people = {a["account_id"] for a in st["approvers"]}
    if st["approval"]:
        people.add(st["approval"]["account_id"])
    if st.get("staleApproval"):
        people.add(st["staleApproval"]["accountId"])
    names = await _display_names(conn, pr, people)
    is_author = bool(pr["author_account_id"] and pr["author_account_id"] == ctx.account_id)
    c = counts(st["results"])
    return {
        **base, "state": "ok", "status": st["status"], "passes": st["passes"],
        "item": {"key": pr["issue_key"], "summary": (info.get("ticket") or {}).get("summary"),
                 "url": f"{site}/browse/{pr['issue_key']}" if site else None,
                 "links": [l for l in (info.get("ticket") or {}).get("links") or []
                           if l.get("confluence")][:3]},
        "run": {"id": str(run["id"]), "state": run["state"], "summary": run["summary"],
                "createdAt": run["created_at"].isoformat(), "screens": run.get("screens") or
                [run.get("viewport") or "desktop"], "places": run.get("places") or [],
                "trigger": run["trigger"],
                "counts": {"passed": c["passed"] + c["overridden"], "failed": c["failed"],
                           "unverified": c["could_not_verify"], "total": len(st["results"])},
                "watch": watch_url(str(run["id"]), for_pr=True) if media and
                (info.get("evidence") or {}).get("recording") else None,
                "live": info.get("live") if run["state"] in ("queued", "running") else None,
                "error": info.get("error") if run["state"] == "error" else None}
        if run else None,
        "results": results,
        "baseline": st.get("baseline"),
        "approval": {"decision": st["approval"]["decision"], "reason": st["approval"]["reason"],
                     "accountId": st["approval"]["account_id"],
                     "name": names.get(st["approval"]["account_id"]),
                     "at": st["approval"]["created_at"].isoformat()} if st["approval"] else None,
        "approvers": [{"accountId": a["account_id"], "name": names.get(a["account_id"]),
                       "at": a["created_at"].isoformat()} for a in st["approvers"]],
        "approvalsRequired": st["approvalsRequired"],
        "staleApproval": {**st["staleApproval"],
                          "name": names.get(st["staleApproval"]["accountId"])}
        if st.get("staleApproval") else None,
        "you": {"isAuthor": is_author, "mayApprove": self_ok or not is_author},
        "jiraPanel": f"{site}/browse/{pr['issue_key']}" if site else None,
    }


async def _display_names(conn, pr: dict, ids: set[str]) -> dict[str, str | None]:
    import time

    import httpx

    from .pullrequests import bitbucket_for
    out: dict[str, str | None] = {}
    todo = []
    for i in ids:
        hit = _names.get(i)
        if hit and time.time() - hit[1] < 3600:
            out[i] = hit[0]
        elif i:
            todo.append(i)
    if not todo:
        return out
    try:
        bb = await bitbucket_for(conn, pr["host_installation"], pr["workspace_uuid"])
    except Exception as err:  # noqa: BLE001  (names are a nicety)
        log.info("no Bitbucket client for names: %s", err)
        return out
    async with httpx.AsyncClient(timeout=8) as http:
        for i in todo[:8]:
            name = None
            try:
                r = await http.get(f"{bb.root}/2.0/users/{i}", headers=bb.headers)
                if r.status_code == 200:
                    name = r.json().get("display_name")
            except httpx.HTTPError:
                pass
            _names[i] = (name, time.time())
            out[i] = name
    return out


@router.post("/forge/bitbucket/card")
async def card(body: CardRequest, ctx: Annotated[ForgeContext, Depends(forge_context)],
               tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    from .pullrequests import remember
    await remember(ctx, tokens)
    async with db.pool.connection() as conn:
        return await _card(conn, ctx, await _find(conn, ctx, body))


@router.post("/forge/bitbucket/card/review")
async def card_review(body: CardDecision, ctx: Annotated[ForgeContext, Depends(forge_context)]
                      ) -> dict:
    """Approve the tested commit, or request changes, from the Bitbucket pull request page."""
    from .pullrequests import decide
    async with db.pool.connection() as conn:
        pr = await _find(conn, ctx, body)
        if not pr or not pr["jira_installation"] or not pr["issue_key"]:
            raise HTTPException(409, {"error": "TestNinja is not testing this pull request."})
        if not ctx.account_id:
            raise HTTPException(403, {"error": "Sign in to Bitbucket to review."})
        await decide(conn, pr, ctx, body.decision, body.reason)
        return await _card(conn, ctx, pr)


@router.post("/forge/bitbucket/card/rerun")
async def card_rerun(body: CardRerun, ctx: Annotated[ForgeContext, Depends(forge_context)]
                     ) -> dict:
    """Test the current commit again; the words work as in a /testninja comment."""
    from .pullrequests import parse_command, run_command
    async with db.pool.connection() as conn:
        pr = await _find(conn, ctx, body)
        if not pr:
            raise HTTPException(409, {"error": "TestNinja has not seen this pull request yet."})
        cmd = parse_command("/testninja re-run " + (body.instructions or "").strip())
        reply = await run_command(conn, pr, ctx.account_id, cmd)
        return {**await _card(conn, ctx, pr), "reply": reply.replace("`", "")}
