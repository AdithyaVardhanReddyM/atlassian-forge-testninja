"""Each test run as a build in the work item's development panel.

Jira's Builds API (manifest: devops:buildInfoProvider) shows builds next to branches, commits
and pull requests, with a state and test counts, and makes them searchable
(`development[builds].failing > 0`). A run is one build of the pipeline "TestNinja <key>":
passed and accepted checks count as passed, failures as failed, and everything TestNinja could
not verify or did not test as skipped.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime

import httpx

from . import db
from .summary import counts

log = logging.getLogger("testninja.devpanel")

STATE = {"queued": "pending", "running": "in_progress", "cancelled": "cancelled",
         "error": "failed"}


def build_state(run_state: str, c: dict) -> str:
    if run_state != "finished":
        return STATE.get(run_state, "unknown")
    if c["failed"]:
        return "failed"
    if c["passed"] + c["overridden"] == 0:
        return "unknown"
    return "successful" if not c["could_not_verify"] else "unknown"


async def build_for(conn, run_id: str) -> tuple[str, dict] | None:
    """(installation, build) for a test run, or None for runs the panel does not show."""
    cur = await conn.execute(
        """select r.*, i.site_url from runs r join installations i using (installation_id)
           where r.id = %s and r.purpose = 'test'""", (run_id,))
    row = await cur.fetchone()
    if not row:
        return None
    run = dict(zip([c.name for c in cur.description], row))
    number = (await (await conn.execute(
        """select count(*) from runs where installation_id = %s and issue_key = %s
           and purpose = 'test' and created_at <= %s""",
        (run["installation_id"], run["issue_key"], run["created_at"]))).fetchone())[0]
    results = [{"status": s} for (s,) in await (await conn.execute(
        "select status from criterion_results where run_id = %s", (run_id,))).fetchall()]
    c = counts(results)
    site = (run.get("site_url") or "").rstrip("/")
    key = run["issue_key"]
    build = {
        "schemaVersion": "1.0",
        "pipelineId": f"testninja-{key}".lower(),
        "buildNumber": int(number),
        "updateSequenceNumber": int(time.time() * 1000),
        "displayName": f"TestNinja {key}",
        "label": (f"{run['repository']}#{run['pull_request']}" if run.get("pull_request")
                  else (run.get("preset_name") or "Acceptance criteria")),
        "description": run.get("summary") or "",
        "url": f"{site}/browse/{key}" if site else "https://testninja.dev",
        "state": build_state(run["state"], c),
        "lastUpdated": (run.get("finished_at") or run.get("started_at") or run["created_at"])
        .astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "associations": [{"associationType": "issueKeys", "values": [key]}],
        "testInfo": {"totalNumber": len(results),
                     "numberPassed": c["passed"] + c["overridden"],
                     "numberFailed": c["failed"],
                     "numberSkipped": c["could_not_verify"] + c["not_tested"] + c["pending"]},
    }
    if run.get("commit_sha") and run.get("repository"):
        host = "https://github.com" if run.get("host") == "github" else "https://bitbucket.org"
        build["references"] = [{"commit": {"id": run["commit_sha"],
                                           "repositoryUri": f"{host}/{run['repository']}"}}]
    return run["installation_id"], build


async def push(run_id: str) -> None:
    async with db.pool.connection() as conn:
        found = await build_for(conn, run_id)
    if not found:
        return
    installation_id, build = found
    from .reports import site
    cloud_id, token, _ = await site(installation_id)
    if not cloud_id or not token:
        return
    body = {"builds": [build], "providerMetadata": {"product": "TestNinja"}}
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/builds/0.1/bulk",
                            headers={"Authorization": f"Bearer {token}"}, json=body)
    if r.status_code >= 300:
        log.warning("build for run %s: %s %s", run_id, r.status_code, r.text[:300])
    else:
        rejected = (r.json() or {}).get("rejectedBuilds") or []
        if rejected:
            log.warning("build for run %s rejected: %s", run_id, rejected)


def later(run_id: str) -> None:
    from .pullrequests import in_background

    async def go():
        try:
            await push(run_id)
        except Exception:
            log.exception("development panel update for %s failed", run_id)
    in_background(go())


def _now() -> str:
    return datetime.now(UTC).isoformat()
