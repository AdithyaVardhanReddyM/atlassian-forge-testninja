"""Vercel: find a commit's preview address when the code host does not carry it.

On Bitbucket, Vercel's build status links to the deployment's page on the Vercel dashboard
(https://vercel.com/<team>/<project>/<deployment id>), not to the preview itself, and Vercel
posts no pull request comment there. With a Vercel token saved on the TestNinja settings page,
the backend asks Vercel for that deployment and tests its own address
(https://<project>-<hash>-<team>.vercel.app), which never changes for that commit.

The token is sealed per Jira installation (secrets_box) and only ever used to read deployments.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .forge_auth import ForgeContext, forge_context
from .secrets_box import seal, unseal

log = logging.getLogger("testninja.vercel")
router = APIRouter()
VERCEL_API = os.environ.get("TESTNINJA_VERCEL_API", "https://api.vercel.com")
# https://vercel.com/<team slug>/<project>/<deployment id>
DASHBOARD = re.compile(r"^https://vercel\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)/([A-Za-z0-9]{12,})/?$")


def deployment_ref(url: str | None) -> tuple[str, str] | None:
    """(team slug, deployment id) from a Vercel dashboard link, or None."""
    m = DASHBOARD.match(url or "")
    if not m:
        return None
    team, deployment = m.group(1), m.group(3)
    return team, deployment if deployment.startswith("dpl_") else f"dpl_{deployment}"


class VercelError(RuntimeError):
    def __init__(self, status: int, text: str):
        super().__init__(f"Vercel answered {status}: {text[:200]}")
        self.status = status


async def _get(token: str, path: str, **params) -> dict:
    async with httpx.AsyncClient(timeout=15) as http:
        r = await http.get(VERCEL_API + path, params=params,
                           headers={"Authorization": f"Bearer {token}"})
    if r.status_code == 401:
        raise PermissionError("Vercel did not accept the token")
    if r.status_code >= 400:
        raise VercelError(r.status_code, r.text)
    return r.json()


async def account_name(token: str) -> str:
    """A name for the token's account, checking the token works.

    Account tokens can read the user; team and project tokens cannot (Vercel keeps user-level
    resources out of their reach), so for those the token is checked by listing the
    deployments it can see. Raises PermissionError when Vercel refuses the token outright."""
    try:
        user = (await _get(token, "/v2/user")).get("user") or {}
        if user.get("username") or user.get("name"):
            return user.get("username") or user.get("name")
    except PermissionError:
        raise
    except VercelError as err:
        log.info("Vercel user lookup refused (%s); checking deployments instead", err.status)
    try:
        listed = await _get(token, "/v7/deployments", limit=1)
    except VercelError as err:
        if err.status == 403:
            raise PermissionError("Vercel token cannot read deployments") from err
        raise
    projects = {d.get("name") for d in listed.get("deployments") or [] if d.get("name")}
    return f"{projects.pop()} project" if len(projects) == 1 else "Vercel team"


async def deployment_url(token: str, team: str, deployment_id: str) -> str | None:
    """The deployment's own address once it is ready; None while it is still building.

    Account tokens need the team named; team and project tokens carry it themselves, so a
    refusal with the team named is retried without it."""
    try:
        d = await _get(token, f"/v13/deployments/{deployment_id}", slug=team)
    except VercelError as err:
        if err.status not in (403, 404):
            raise
        try:
            d = await _get(token, f"/v13/deployments/{deployment_id}")
        except VercelError as again:
            if again.status == 403:
                raise PermissionError("Vercel token cannot read this deployment") from again
            raise
    if (d.get("readyState") or d.get("state")) != "READY" or not d.get("url"):
        return None
    return f"https://{d['url']}"


async def token_for(conn, jira_installation: str | None) -> str | None:
    if not jira_installation:
        return None
    row = await (await conn.execute(
        "select token_ciphertext from vercel_connections where installation_id = %s",
        (jira_installation,))).fetchone()
    return unseal(jira_installation, row[0]) if row else None


def builds(statuses: list[dict]) -> bool:
    """Whether Vercel reports a build on this commit, in any state."""
    return any(deployment_ref(st.get("url")) for st in statuses)


async def find_preview(conn, jira_installation: str | None,
                       statuses: list[dict]) -> tuple[str | None, str | None]:
    """(preview address, problem) for the Vercel build statuses on a commit. The problem is a
    short sentence for the pull request when Vercel built it but TestNinja cannot ask Vercel."""
    refs = [deployment_ref(st.get("url")) for st in statuses
            if (st.get("state") or "").upper() in ("SUCCESSFUL", "SUCCESS")]
    refs = [r for r in refs if r]
    if not refs:
        return None, None
    token = await token_for(conn, jira_installation)
    if not token:
        return None, "Vercel built a preview; connect Vercel in TestNinja settings to test it"
    for team, deployment in refs:
        try:
            url = await deployment_url(token, team, deployment)
        except PermissionError:
            return None, "Vercel did not accept the saved token; connect Vercel again"
        except Exception as err:  # noqa: BLE001  (one bad status should not stop the others)
            log.warning("could not read Vercel deployment %s: %s", deployment, err)
            continue
        if url:
            return url, None
    return None, None


# ---------------------------------------------------------------- settings page routes

async def connection(installation_id: str) -> dict:
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select account_name, connected_at from vercel_connections
               where installation_id = %s""", (installation_id,))).fetchone()
    if not row:
        return {"connected": False}
    return {"connected": True, "account": row[0], "connectedAt": row[1].isoformat()}


@router.post("/forge/settings/vercel/get")
async def vercel_get(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    return await connection(ctx.installation_id)


class ConnectVercel(BaseModel):
    token: str = Field(min_length=10, max_length=500)


@router.post("/forge/settings/vercel/connect")
async def vercel_connect(body: ConnectVercel,
                         ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .accounts import require_settings
    require_settings(ctx)
    token = body.token.strip()
    try:
        name = await account_name(token)
    except PermissionError as err:
        raise HTTPException(400, {"error": "Vercel did not accept that token. Check it was copied "
                                           "in full, has not expired, and can see the project "
                                           "that builds your previews."}) from err
    except Exception as err:
        log.warning("could not check Vercel token: %s", err)
        raise HTTPException(502, {"error": "Could not reach Vercel. Try again in a moment."}) from err
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into vercel_connections (installation_id, token_ciphertext, account_name)
               values (%s, %s, %s)
               on conflict (installation_id) do update set
                 token_ciphertext = excluded.token_ciphertext,
                 account_name = excluded.account_name, connected_at = now()""",
            (ctx.installation_id, seal(ctx.installation_id, token), name))
        # Pull requests that were waiting on Vercel can find their preview now.
        cur = await conn.execute(
            """select id from pull_requests where jira_installation = %s and state = 'open'
               and preview_url is null""", (ctx.installation_id,))
        waiting = [str(r[0]) for r in await cur.fetchall()]
    from .pullrequests import in_background, sync
    for pr_id in waiting:
        in_background(sync(pr_id))
    return await connection(ctx.installation_id)


@router.post("/forge/settings/vercel/disconnect")
async def vercel_disconnect(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .accounts import require_settings
    require_settings(ctx)
    async with db.pool.connection() as conn:
        await conn.execute("delete from vercel_connections where installation_id = %s",
                           (ctx.installation_id,))
    return {"connected": False}
