"""TestNinja's state on each work item, written into Jira wherever Jira can use it.

After every change (a run starts or finishes, someone approves, a pull request gets a new
commit or is merged) `sync(installation, key)` works out three things for the work item:

  status    result of the latest run: Not tested, Testing, Passed, Failed, Not verified
  approval  where its pull requests stand: Approved, Awaiting approval, Changes requested,
            Merged, No pull request
  gate      whether the "move to Done" workflow rule lets it through, and if not, why

and writes them to:
  - the issue property `testninja`, which the workflow rule reads and JQL can search
    (manifest: jira:entityProperty, jira:workflowValidator);
  - TestNinja's read-only custom fields, for filters, list columns and board cards;
  - the development panel, as one build per run with passed, failed and skipped counts.

The last values written are kept in work_item_status, so nothing is written twice and the
dashboard gadgets can read them without asking Jira.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime

import httpx

from . import db
from .summary import counts

log = logging.getLogger("testninja.workitems")

PROPERTY = "testninja"
# Manifest keys of the custom fields (jira:customField), and the value each one shows.
FIELDS = {
    "testninja-status": "status",
    "testninja-failed": "failed",
    "testninja-approval": "approval",
}


# ---------------------------------------------------------------- working it out

def result_status(run: dict | None, results: list[dict]) -> str:
    if not run:
        return "Not tested"
    if run["state"] in ("queued", "running"):
        return "Testing"
    if run["state"] == "error":
        return "Not verified"
    if run["state"] == "cancelled":
        return "Not tested"
    c = counts(results)
    if c["failed"]:
        return "Failed"
    if c["could_not_verify"]:
        return "Not verified"
    if c["passed"] + c["overridden"] == 0:
        return "Not tested"
    return "Passed"


def approval_status(prs: list[dict]) -> tuple[str, dict | None]:
    """(approval text, the open pull request that holds it up, if any)."""
    open_prs = [p for p in prs if p["state"] == "open"]
    if not prs:
        return "No pull request", None
    if not open_prs:
        return ("Merged" if any(p["state"] == "merged" for p in prs) else "No pull request"), None
    waiting = [p for p in open_prs if not p["passes"]]
    if not waiting:
        return "Approved", None
    if any(p["status"].startswith("Changes requested") for p in waiting):
        return "Changes requested", next(p for p in waiting
                                         if p["status"].startswith("Changes requested"))
    return "Awaiting approval", waiting[0]


def gate(status: str, approval: str, blocking_pr: dict | None, failed: int) -> tuple[str, str | None]:
    """Whether the work item may move to Done, and the reason it may not.

    An open pull request must have its current commit approved. Without one, the latest run
    must not have failures. A work item TestNinja never tested is not held up."""
    if blocking_pr:
        where = f"pull request #{blocking_pr['number']}" + (
            f" in {blocking_pr['repo']}" if blocking_pr.get("repo") else "")
        return "block", (f"TestNinja: {where} is not approved yet ({blocking_pr['status']}). "
                         "Approve its current commit in the TestNinja panel first.")
    if status == "Testing":
        return "block", "TestNinja is still testing this work item. Wait for the results."
    if status == "Failed":
        noun = "criterion" if failed == 1 else "criteria"
        return "block", (f"TestNinja: {failed} {noun} failed in the latest run. Fix and re-test, "
                         "or accept the failure as a known issue in the TestNinja panel.")
    return "pass", None


async def compute(conn, installation_id: str, issue_key: str) -> dict:
    from .pullrequests import pr_state
    row = await (await conn.execute(
        """select id, state, commit_sha, created_at,
                  count(*) over () as runs from runs
           where installation_id = %s and issue_key = %s and purpose = 'test'
             and baseline_of is null
           order by created_at desc limit 1""", (installation_id, issue_key))).fetchone()
    run = {"id": row[0], "state": row[1], "commit": row[2], "at": row[3], "runs": row[4]} \
        if row else None
    results = []
    if run:
        results = [{"status": s} for (s,) in await (await conn.execute(
            "select status from criterion_results where run_id = %s", (run["id"],))).fetchall()]
    cur = await conn.execute(
        """select * from pull_requests where jira_installation = %s and issue_key = %s
           order by updated_at desc limit 10""", (installation_id, issue_key))
    cols = [c.name for c in cur.description]
    prs = []
    for r in await cur.fetchall():
        pr = dict(zip(cols, r))
        st = await pr_state(conn, pr) if pr["state"] == "open" else {"status": pr["state"],
                                                                     "passes": True}
        prs.append({"state": pr["state"], "number": pr["pr_number"],
                    "repo": pr.get("repo_full_name"), "status": st["status"],
                    "passes": st["passes"],
                    "approvers": [a["account_id"] for a in st.get("approvers") or []]})
    c = counts(results)
    status = result_status(run, results)
    approval, blocking = approval_status(prs)
    g, why = gate(status, approval, blocking, c["failed"])
    return {"status": status, "approval": approval, "failed": c["failed"],
            "passed": c["passed"] + c["overridden"], "total": len(results),
            "gate": g, "gateReason": why,
            "runId": str(run["id"]) if run else None, "commit": run["commit"] if run else None,
            # Searchable too (jira:entityProperty): testninjaLastRun >= -7d,
            # testninjaRuns > 3, testninjaApprovedBy = currentUser().
            "lastRun": run["at"].astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            if run and run.get("at") else None,
            "runs": int(run["runs"]) if run else 0,
            "approvedBy": list(dict.fromkeys(a for p in prs if p["state"] == "open"
                                             for a in p["approvers"]))[:10]}


# ---------------------------------------------------------------- writing it to Jira

async def site_token(installation_id: str) -> tuple[str | None, str | None, str | None]:
    from .reports import site
    return await site(installation_id)


async def sync(installation_id: str, issue_key: str, *, force: bool = False) -> dict | None:
    """Work out the work item's TestNinja state and write whatever changed into Jira."""
    async with db.pool.connection() as conn:
        state = await compute(conn, installation_id, issue_key)
        prev = await (await conn.execute(
            "select payload from work_item_status where installation_id = %s and issue_key = %s",
            (installation_id, issue_key))).fetchone()
    payload = {k: state[k] for k in ("status", "approval", "failed", "passed", "total", "gate",
                                     "gateReason", "runId", "commit", "lastRun", "runs",
                                     "approvedBy")}
    if prev and prev[0] == payload and not force:
        return state
    cloud_id, token, _ = await site_token(installation_id)
    if not cloud_id or not token:
        log.info("no Jira token for %s yet; %s not synced", installation_id, issue_key)
        return state
    if prev or state["status"] != "Not tested":
        # Slack, Teams or Google Chat, when a site turned them on (notify.py).
        from .notify import on_change

        async def chat():
            try:
                await on_change(installation_id, issue_key, prev[0] if prev else None, state)
            except Exception:
                log.exception("chat notification for %s failed", issue_key)
        from .pullrequests import in_background
        in_background(chat())
    written = {**payload, "updated": datetime.now(UTC).isoformat()}
    ok = await put_property(cloud_id, token, issue_key, written)
    await put_fields(installation_id, cloud_id, token, issue_key, state)
    if ok:
        async with db.pool.connection() as conn:
            await conn.execute(
                """insert into work_item_status (installation_id, issue_key, status, approval,
                       failed, passed, total, gate, gate_reason, run_id, payload, synced_at)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
                   on conflict (installation_id, issue_key) do update set
                     status = excluded.status, approval = excluded.approval,
                     failed = excluded.failed, passed = excluded.passed,
                     total = excluded.total, gate = excluded.gate,
                     gate_reason = excluded.gate_reason, run_id = excluded.run_id,
                     payload = excluded.payload, synced_at = now()""",
                (installation_id, issue_key, state["status"], state["approval"],
                 state["failed"], state["passed"], state["total"], state["gate"],
                 state["gateReason"], state["runId"], json.dumps(payload)))
    return state


def _api(cloud_id: str) -> str:
    return f"https://api.atlassian.com/ex/jira/{cloud_id}"


async def put_property(cloud_id: str, token: str, issue_key: str, value: dict) -> bool:
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.put(f"{_api(cloud_id)}/rest/api/3/issue/{issue_key}/properties/{PROPERTY}",
                           headers={"Authorization": f"Bearer {token}"}, json=value)
    if r.status_code >= 300:
        log.warning("issue property on %s: %s %s", issue_key, r.status_code, r.text[:300])
        return False
    return True


async def field_ids(installation_id: str, cloud_id: str, token: str) -> dict[str, str]:
    """TestNinja's custom fields on this site, by manifest key, as the keys Jira knows them by:
    "<app id>__<ENVIRONMENT>__<module key>". The app's own token cannot list fields (that
    needs admin rights), but the app field API takes these keys directly."""
    import os
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select app_environment from installations where installation_id = %s",
            (installation_id,))).fetchone()
    env = ((row[0] if row else None) or "").upper()
    app = os.environ.get("FORGE_APP_ID", "").strip().rsplit("/", 1)[-1]
    if not env or not app:
        return {}
    return {module: f"{app}__{env}__{module}" for module in FIELDS}


async def put_fields(installation_id: str, cloud_id: str, token: str, issue_key: str,
                     state: dict) -> None:
    """Set TestNinja's read-only custom fields on the work item. Only the app can write them
    (POST /rest/api/3/app/field/value), and no changelog entry is made for each run."""
    ids = await field_ids(installation_id, cloud_id, token)
    present = [(ids[m], state[name]) for m, name in FIELDS.items() if m in ids]
    if not present:
        return
    iid = await issue_id(cloud_id, token, issue_key)
    body = {"updates": [{"customField": fid, "issueIds": [iid], "value": value}
                        for fid, value in present]}
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(f"{_api(cloud_id)}/rest/api/3/app/field/value",
                            params={"generateChangelog": "false"},
                            headers={"Authorization": f"Bearer {token}"}, json=body)
    if r.status_code >= 300:
        log.warning("custom fields on %s: %s %s", issue_key, r.status_code, r.text[:300])


_ids: dict[tuple[str, str], tuple[str, float]] = {}


async def issue_id(cloud_id: str, token: str, issue_key: str) -> int:
    hit = _ids.get((cloud_id, issue_key))
    if hit and time.monotonic() - hit[1] < 3600:
        return int(hit[0])
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.get(f"{_api(cloud_id)}/rest/api/3/issue/{issue_key}",
                           headers={"Authorization": f"Bearer {token}"}, params={"fields": "id"})
    r.raise_for_status()
    _ids[(cloud_id, issue_key)] = (r.json()["id"], time.monotonic())
    return int(r.json()["id"])


def later(installation_id: str | None, issue_key: str | None) -> None:
    """Sync in the background (after the request that changed something has answered)."""
    if not installation_id or not issue_key:
        return
    from .pullrequests import in_background

    async def go():
        try:
            await sync(installation_id, issue_key)
        except Exception:
            log.exception("sync of %s failed", issue_key)
    in_background(go())
