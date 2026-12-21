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
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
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
from .bulk import router as bulk_router
from .builds import router as builds_router
from .confluence_routes import router as confluence_router
from .dashboards import router as dashboards_router
from .feedback import router as feedback_router
from .presets import router as presets_router
from .rules import router as rules_router
from .sharing import router as sharing_router
from .impact import router as impact_router
from .analysis import router as analysis_router
from .pagechecks import router as pagechecks_router
from .quality import router as quality_router
from .live import router as live_router
from .suites import router as suites_router
from .coverage import router as coverage_router
from .appmap import router as appmap_router
from .design import router as design_router
from .platforms import router as platforms_router
from .places import router as places_router
from .aichecks import router as aichecks_router
from .activity import router as activity_router
from .bbcard import router as bbcard_router
from .pageadd import router as pageadd_router
from .notify import router as notify_router
from .questions import router as questions_router
from .personchecks import router as personchecks_router
from .specdrift import router as specdrift_router
from .customers import router as customers_router
from .audit import router as audit_router
from .foryou import router as foryou_router
from .charts import router as charts_router
from .own_model import router as own_model_router
from .legal import router as legal_router
from .forge_auth import ForgeContext, forge_context

load_dotenv()
log = logging.getLogger("testninja")
VERSION = "0.19.7"


@asynccontextmanager
async def lifespan(_: FastAPI):
    await db.open_pool()
    applied = await db.migrate()
    if applied:
        log.warning("applied migrations: %s", applied)
    # Import the model library now, in a thread, so the first failure analysis after a run
    # does not stall every request while Python loads it.
    from .impact import load_litellm
    from .pullrequests import in_background
    in_background(load_litellm())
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
app.include_router(feedback_router)
app.include_router(sharing_router)
app.include_router(presets_router)
app.include_router(bulk_router)
app.include_router(dashboards_router)
app.include_router(rules_router)
app.include_router(confluence_router)
app.include_router(builds_router)
app.include_router(live_router)
app.include_router(suites_router)
app.include_router(impact_router)
app.include_router(analysis_router)
app.include_router(pagechecks_router)
app.include_router(quality_router)
app.include_router(coverage_router)
app.include_router(appmap_router)
app.include_router(design_router)
app.include_router(platforms_router)
app.include_router(places_router)
app.include_router(aichecks_router)
app.include_router(activity_router)
app.include_router(bbcard_router)
app.include_router(pageadd_router)
app.include_router(notify_router)
app.include_router(questions_router)
app.include_router(personchecks_router)
app.include_router(specdrift_router)
app.include_router(customers_router)
app.include_router(audit_router)
app.include_router(foryou_router)
app.include_router(charts_router)
app.include_router(own_model_router)
app.include_router(legal_router)


ASSETS = Path(__file__).resolve().parent / "static"


@app.get("/", include_in_schema=False)
async def getting_started() -> FileResponse:
    """Public GitHub App homepage and installation guide. Keep signed links private."""
    return FileResponse(ASSETS / "start.html", media_type="text/html")


@app.get("/assets/{name}")
async def asset(name: str) -> Response:
    """TestNinja's icon for Jira gadget thumbnails and the development panel."""
    if name not in {"testninja-icon-256.png", "testninja-icon-64.png"}:
        raise HTTPException(404)
    return Response((ASSETS / name).read_bytes(), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400"})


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
