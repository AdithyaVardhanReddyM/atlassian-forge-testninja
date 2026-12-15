"""TestNinja backend API.

Forge apps call it through Forge Remote; every /forge/* route requires a valid
Forge Invocation Token.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from dotenv import load_dotenv
from fastapi import Depends, FastAPI
from pydantic import BaseModel

from . import db
from .accounts import router as accounts_router
from .agent_settings import router as agent_settings_router
from .github import router as github_router
from .jira_agent import router as agent_router
from .mcp_server import router as mcp_router
from .media import router as media_router
from .overview import router as overview_router
from .previews import router as previews_router
from .pullrequests import router as pr_router
from .runs import router as runs_router
from .sample import router as sample_router
from .vercel import router as vercel_router
from .forge_auth import ForgeContext, forge_context

load_dotenv()
log = logging.getLogger("testninja")
VERSION = "0.8.0"


@asynccontextmanager
async def lifespan(_: FastAPI):
    await db.open_pool()
    applied = await db.migrate()
    if applied:
        log.warning("applied migrations: %s", applied)
    yield
    await db.close_pool()


app = FastAPI(title="TestNinja backend", version=VERSION, lifespan=lifespan)
app.include_router(runs_router)
app.include_router(accounts_router)
app.include_router(sample_router)
app.include_router(pr_router)
app.include_router(media_router)
app.include_router(vercel_router)
app.include_router(previews_router)
app.include_router(overview_router)
app.include_router(github_router)
app.include_router(agent_router)
app.include_router(agent_settings_router)
app.include_router(mcp_router)


@app.get("/health")
async def health() -> dict:
    async with db.pool.connection() as conn:
        await (await conn.execute("select 1")).fetchone()
    return {"ok": True, "version": VERSION, "database": "ok"}


class IssuePanelRequest(BaseModel):
    issueKey: str | None = None


@app.post("/forge/jira/issue-panel")
async def jira_issue_panel(body: IssuePanelRequest,
                           ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """insert into installations (installation_id, app_environment, cloud_id, site_url)
               values (%s, %s, %s, %s)
               on conflict (installation_id) do update
                 set last_seen_at = now(), cloud_id = excluded.cloud_id,
                     site_url = excluded.site_url
               returning first_seen_at""",
            (ctx.installation_id, ctx.environment_type, ctx.cloud_id, ctx.site_url),
        )).fetchone()
    return {
        "connected": True,
        "backendVersion": VERSION,
        "issueKey": body.issueKey,
        "site": ctx.site_url,
        "environment": ctx.environment_type,
        "accountId": ctx.account_id,
        "installedSince": row[0].isoformat(),
        "serverTime": datetime.now(UTC).isoformat(),
    }
