"""Saved test accounts: managed on the TestNinja settings page (Jira admin), used by runs.

Passwords go in through `save` and out only to a runner (runs.runner_secret); no Forge route
ever returns one. Changes are accepted only from the settings page module, which Jira shows to
site admins only.
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, launcher
from .forge_auth import ForgeContext, forge_context
from .secrets_box import seal

log = logging.getLogger("testninja.accounts")
router = APIRouter()
SETTINGS_MODULE = "testninja-settings"
LOGIN_CHECK_KEY = "__login_check__"
LOGIN_CRITERION = ("Sign in with the saved test account and reach a page that shows you are "
                   "signed in (for example your name, an avatar, or a sign-out control).")


def require_settings(ctx: ForgeContext, also: tuple[str, ...] = ()) -> None:
    if ctx.module_key and not ctx.module_key.endswith((SETTINGS_MODULE, *also)):
        raise HTTPException(403, {"error": "Test accounts can only be changed on the TestNinja "
                                           "settings page."})


# Besides the settings page, a new test account can be added where a test suite is set up: the
# TestNinja page in Jira, and "Create a test suite from this page" in Confluence. Passwords go in
# and never come back, as on the settings page.
ADD_ACCOUNT_MODULES = ("testninja-page", "testninja-cf-suite")


def present(row: dict) -> dict:
    return {
        "id": str(row["id"]), "label": row["label"], "loginUrl": row["login_url"],
        "username": row["username"], "hasPassword": bool(row["secret_ciphertext"]),
        "notes": row["notes"], "isDefault": row["is_default"],
        "lastCheckedAt": row["last_checked_at"].isoformat() if row["last_checked_at"] else None,
        "lastLoginOkAt": row["last_login_ok_at"].isoformat() if row["last_login_ok_at"] else None,
        "lastLoginError": row["last_login_error"],
        "checking": row.get("checking", False),
    }


async def list_accounts(installation_id: str) -> list[dict]:
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select a.*, exists(select 1 from runs r where r.test_account_id = a.id
                                    and r.purpose = 'login_check'
                                    and r.state in ('queued', 'running')) as checking
               from test_accounts a where installation_id = %s
               order by is_default desc, created_at""", (installation_id,))
        cols = [c.name for c in cur.description]
        return [present(dict(zip(cols, r))) for r in await cur.fetchall()]


async def default_account_id(conn, installation_id: str) -> str | None:
    row = await (await conn.execute(
        """select id from test_accounts where installation_id = %s
           order by is_default desc, created_at limit 1""", (installation_id,))).fetchone()
    return str(row[0]) if row else None


def _host(url: str | None) -> str:
    from urllib.parse import urlparse
    try:
        return (urlparse(url or "").hostname or "").lower()
    except ValueError:
        return ""


async def account_for_app(conn, installation_id: str, *, preview: str | None,
                          repo_full_name: str | None, last_used: str | None = None
                          ) -> str | None:
    """The test account for one app on a site that tests several: the account whose sign-in
    address is this app (its preview, or an address the repository was deployed to), else the
    account this pull request used last, else the site's default. Without this a site with
    two apps signed in to the second with the first app's account."""
    hosts = {_host(preview)} - {""}
    if repo_full_name:
        rows = await (await conn.execute(
            """select distinct url from deployments where jira_installation = %s
                 and lower(repo_full_name) = lower(%s) and url is not null
                 and superseded_at is null limit 50""",
            (installation_id, repo_full_name))).fetchall()
        hosts |= {_host(u) for (u,) in rows} - {""}
    accounts = await (await conn.execute(
        """select id, login_url, is_default from test_accounts where installation_id = %s
           order by is_default desc, created_at""", (installation_id,))).fetchall()
    matching = [str(a[0]) for a in accounts if _host(a[1]) and _host(a[1]) in hosts]
    if last_used and last_used in matching:
        return last_used
    if matching:
        return matching[0]
    # Not an account that belongs to another app: one whose sign-in page is where another
    # repository deploys, or, for a run on phones only (no web preview), any account with a
    # web sign-in page.
    others: set[str] = set()
    if repo_full_name:
        rows = await (await conn.execute(
            """select distinct url from deployments where jira_installation = %s
                 and lower(repo_full_name) <> lower(%s) and url is not null limit 200""",
            (installation_id, repo_full_name))).fetchall()
        others = {_host(u) for (u,) in rows} - {""} - hosts
    phones_only = not preview
    usable = [str(a[0]) for a in accounts
              if not (_host(a[1]) and (_host(a[1]) in others or phones_only))]
    if last_used and last_used in usable:
        return last_used
    return usable[0] if usable else None


@router.post("/forge/settings/accounts/list")
async def accounts_list(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .runs import upsert_installation
    await upsert_installation(ctx)
    return {"accounts": await list_accounts(ctx.installation_id)}


class SaveAccount(BaseModel):
    id: str | None = None
    label: str = Field(min_length=1, max_length=60)
    loginUrl: str | None = Field(default=None, max_length=500)
    username: str = Field(min_length=1, max_length=200)
    password: str | None = Field(default=None, max_length=500)   # None = keep the stored one
    notes: str | None = Field(default=None, max_length=1000)
    isDefault: bool = False


@router.post("/forge/settings/accounts/save")
async def accounts_save(body: SaveAccount,
                        ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx, also=ADD_ACCOUNT_MODULES if not body.id else ())
    from .runs import upsert_installation
    await upsert_installation(ctx)
    login_url = (body.loginUrl or "").strip() or None
    if login_url and not login_url.startswith(("https://", "http://")):
        raise HTTPException(400, {"error": "The sign-in address must start with https://"})
    sealed = seal(ctx.installation_id, body.password) if body.password else None
    async with db.pool.connection() as conn:
        async with conn.transaction():
            if body.isDefault:
                await conn.execute("update test_accounts set is_default = false "
                                   "where installation_id = %s", (ctx.installation_id,))
            if body.id:
                cur = await conn.execute(
                    """update test_accounts set label = %s, login_url = %s, username = %s,
                              secret_ciphertext = coalesce(%s, secret_ciphertext), notes = %s,
                              is_default = %s, updated_at = now(),
                              last_login_ok_at = case when %s::text is null and username = %s::text
                                                      then last_login_ok_at end
                       where id = %s and installation_id = %s returning id""",
                    (body.label.strip(), login_url, body.username.strip(), sealed,
                     body.notes, body.isDefault, sealed, body.username.strip(), body.id,
                     ctx.installation_id))
                if not await cur.fetchone():
                    raise HTTPException(404, {"error": "Account not found"})
            else:
                first = not await default_account_id(conn, ctx.installation_id)
                await conn.execute(
                    """insert into test_accounts (installation_id, label, login_url, username,
                                                  secret_ciphertext, notes, is_default, created_by)
                       values (%s, %s, %s, %s, %s, %s, %s, %s)""",
                    (ctx.installation_id, body.label.strip(), login_url, body.username.strip(),
                     sealed, body.notes, body.isDefault or first, ctx.account_id))
    return {"accounts": await list_accounts(ctx.installation_id)}


class AccountRef(BaseModel):
    id: str
    previewUrl: str | None = None


@router.post("/forge/settings/accounts/delete")
async def accounts_delete(body: AccountRef,
                          ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    async with db.pool.connection() as conn:
        await conn.execute("delete from test_accounts where id = %s and installation_id = %s",
                           (body.id, ctx.installation_id))
    return {"accounts": await list_accounts(ctx.installation_id)}


@router.post("/forge/settings/accounts/check")
async def accounts_check(body: AccountRef,
                         ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """"Test my login": a one-criterion run that only signs in, then records the outcome."""
    require_settings(ctx)
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select login_url from test_accounts where id = %s and installation_id = %s",
            (body.id, ctx.installation_id))).fetchone()
        if not row:
            raise HTTPException(404, {"error": "Account not found"})
        target = (row[0] or body.previewUrl or "").strip()
        if not target:
            raise HTTPException(400, {"error": "Add a sign-in address to check this account."})
        async with conn.transaction():
            run_id = (await (await conn.execute(
                """insert into runs (installation_id, issue_key, preview_url, trigger,
                                     triggered_by, test_account_id, purpose)
                   values (%s, %s, %s, 'login_check', %s, %s, 'login_check') returning id""",
                (ctx.installation_id, LOGIN_CHECK_KEY, target, ctx.account_id, body.id))
            ).fetchone())[0]
            await conn.execute("insert into criterion_results (run_id, position, criterion) "
                               "values (%s, 1, %s)", (run_id, LOGIN_CRITERION))
            await conn.execute("insert into run_evidence (run_id) values (%s)", (run_id,))
            await conn.execute("update test_accounts set last_checked_at = now() where id = %s",
                               (body.id,))
        try:
            execution = await launcher.launch(str(run_id))
            await conn.execute("update runs set job_execution = %s where id = %s",
                               (execution, run_id))
        except Exception as err:
            log.exception("login check launch failed")
            await conn.execute(
                "update runs set state = 'error', finished_at = now(), error = %s where id = %s",
                ("TestNinja could not start a test runner just now. Try again in a minute.", run_id))
    return {"accounts": await list_accounts(ctx.installation_id), "runId": str(run_id)}


async def record_login_check(conn, run_id: str) -> None:
    """Called when a login check run finishes: store the outcome on the account."""
    row = await (await conn.execute(
        """select r.test_account_id, c.status, coalesce(c.blocker, c.observed), r.error
           from runs r left join criterion_results c on c.run_id = r.id and c.position = 1
           where r.id = %s and r.purpose = 'login_check'""", (run_id,))).fetchone()
    if not row or not row[0]:
        return
    account_id, status, detail, error = row
    if status == "passed":
        await conn.execute(
            """update test_accounts set last_login_ok_at = now(), last_login_error = null,
                      last_checked_at = now() where id = %s""", (account_id,))
    else:
        await conn.execute(
            """update test_accounts set last_login_error = %s, last_checked_at = now()
               where id = %s""", ((detail or error or "Sign-in did not succeed")[:500], account_id))
