"""The last 14 days on one Jira site, for the strip at the top of the TestNinja settings page.

Counts only real test runs (not sign-in checks or main-branch baselines):
- runs per day, split by verdict (all clear, needs work, blocked, other),
- how many work items passed on their first run in the window,
- the typical (median) run time.
Model cost is not shown to anyone until teams can bring their own model provider.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from statistics import median
from typing import Annotated

from fastapi import APIRouter, Depends

from . import db
from .accounts import require_settings
from .forge_auth import ForgeContext, forge_context

router = APIRouter()
DAYS = 14


def verdict(state: str, ok: int, failed: int, unverified: int, total: int) -> str:
    """The run's verdict, in the same order as the Jira panel's verdictOf()."""
    if state != "finished":
        return "other"
    if failed:
        return "needsWork"
    if unverified:
        return "blocked"
    if total and ok == total:
        return "allClear"
    return "other"


def summarize(rows: list[dict], today: date) -> dict:
    """Aggregate run rows (one per run, oldest first) into the overview the page shows.

    Each row has: issue_key, created_at, started_at, finished_at, state, ok, failed,
    unverified, total."""
    start = today - timedelta(days=DAYS - 1)
    days = {start + timedelta(days=i): {"allClear": 0, "needsWork": 0, "blocked": 0, "other": 0}
            for i in range(DAYS)}
    first_by_item: dict[str, str] = {}
    durations: list[float] = []
    for r in rows:
        v = verdict(r["state"], r["ok"], r["failed"], r["unverified"], r["total"])
        day = r["created_at"].astimezone(timezone.utc).date()
        if day in days:
            days[day][v] += 1
        if r["state"] == "finished":
            first_by_item.setdefault(r["issue_key"], v)
            if r["started_at"] and r["finished_at"]:
                durations.append((r["finished_at"] - r["started_at"]).total_seconds())
    first = list(first_by_item.values())
    return {
        "days": [{"date": d.isoformat(), **counts} for d, counts in days.items()],
        "runs": len(rows),
        "workItems": len(first),
        "passedFirstTime": round(100 * first.count("allClear") / len(first)) if first else None,
        "typicalSeconds": round(median(durations)) if durations else None,
    }


@router.post("/forge/settings/overview")
async def overview(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    today = datetime.now(timezone.utc).date()
    since = datetime.combine(today - timedelta(days=DAYS - 1), datetime.min.time(), timezone.utc)
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select r.issue_key, r.created_at, r.started_at, r.finished_at, r.state,
                      count(c.position) filter (where c.status in ('passed', 'overridden')) as ok,
                      count(c.position) filter (where c.status = 'failed') as failed,
                      count(c.position) filter (where c.status = 'could_not_verify') as unverified,
                      count(c.position) as total
                 from runs r left join criterion_results c on c.run_id = r.id
                where r.installation_id = %s and r.purpose = 'test' and r.created_at >= %s
                group by r.id
                order by r.created_at""", (ctx.installation_id, since))
        cols = [c.name for c in cur.description]
        rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
    return summarize(rows, today)
