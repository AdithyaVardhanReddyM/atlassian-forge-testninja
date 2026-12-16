"""Many work items at once, and runs started by Jira Automation.

Bulk runs: from the issue navigator (the selected work items or the search), a sprint or a
board's backlog. The work items are found with the person's own token (so only what they can
see), then started one after another in the background; the panel that asked polls their state.

Automation actions (manifest: `action` + `automation:actionProvider`):
  "Run TestNinja" starts a run on a work item (optionally with a preset, or only the checks that
  failed last time) and returns at once with the run's id;
  "Get TestNinja result" returns the work item's latest result as smart values for later steps
  of the rule: status, approval, failed, passed, total, summary, gate, runId.
"""

from __future__ import annotations

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import db
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens

log = logging.getLogger("testninja.bulk")
router = APIRouter()

MAX_BULK = 30


class BulkRequest(BaseModel):
    issueKeys: list[str] | None = Field(default=None, max_length=200)
    jql: str | None = Field(default=None, max_length=4000)
    sprintId: int | None = None
    boardId: int | None = None
    projectKey: str | None = None
    mode: Literal["run", "rerun_failed"] = "run"
    presetId: str | None = None
    # Only work items TestNinja can test (criteria and a preview); otherwise every one is tried
    # and the ones that cannot start say why.
    preview: bool = False


async def resolve_keys(ctx: ForgeContext, tokens: ForgeTokens, body: BulkRequest) -> list[dict]:
    """The work items a bulk request covers, as far as the person can see them."""
    token = tokens.user or tokens.system
    if not token or not ctx.cloud_id:
        raise HTTPException(503, {"error": "Jira did not send a token; reload the page."})
    jira = JiraClient(ctx.cloud_id, token)
    if body.issueKeys:
        jql = "key in (" + ",".join(k for k in body.issueKeys if k.replace("-", "").isalnum()) + ")"
    elif body.sprintId:
        jql = f"sprint = {int(body.sprintId)}"
    elif body.jql:
        jql = body.jql
    elif body.projectKey:
        # A board's backlog: work items of the project not done and in no open sprint.
        jql = (f'project = "{body.projectKey}" AND statusCategory != Done AND '
               "(sprint is EMPTY OR sprint not in openSprints())")
    else:
        raise HTTPException(400, {"error": "Pick some work items first."})
    issues = await jira.search(jql + ("" if "order by" in jql.lower() else " ORDER BY rank"),
                               fields="summary,status,issuetype", limit=200)
    return [{"key": i["key"], "summary": (i.get("fields") or {}).get("summary"),
             "status": ((i.get("fields") or {}).get("status") or {}).get("name"),
             "type": ((i.get("fields") or {}).get("issuetype") or {}).get("name")}
            for i in issues]


@router.post("/forge/jira/bulk/preview")
async def bulk_preview(body: BulkRequest, ctx: Annotated[ForgeContext, Depends(forge_context)],
                       tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """What a bulk run would cover: each work item with its last TestNinja result."""
    items = await resolve_keys(ctx, tokens, body)
    states = await latest_states(ctx.installation_id, [i["key"] for i in items])
    for i in items:
        i.update(states.get(i["key"], {"state": None}))
    return {"items": items, "limit": MAX_BULK}


@router.post("/forge/jira/bulk/start")
async def bulk_start(body: BulkRequest, ctx: Annotated[ForgeContext, Depends(forge_context)],
                     tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    from .pullrequests import in_background
    from .runs import upsert_installation
    await upsert_installation(ctx)
    items = (await resolve_keys(ctx, tokens, body))[:MAX_BULK]
    keys = [i["key"] for i in items]
    in_background(start_many(ctx.installation_id, keys, body.mode, body.presetId,
                             ctx.account_id))
    return {"keys": keys}


async def start_many(installation_id: str, keys: list[str], mode: str, preset_id: str | None,
                     account_id: str | None) -> dict[str, str]:
    from .runs import CannotStart, StartRunRequest, begin_run, site_ticket
    outcome: dict[str, str] = {}
    for key in keys:
        try:
            ticket = await site_ticket(installation_id, key)
            _, already = await begin_run(
                installation_id, ticket,
                StartRunRequest(issueKey=key, mode=mode, presetId=preset_id),
                triggered_by=account_id, trigger="bulk")
            outcome[key] = "already running" if already else "started"
        except CannotStart as err:
            outcome[key] = str(err)
        except Exception as err:  # noqa: BLE001  (one work item must not stop the rest)
            log.exception("bulk run on %s", key)
            outcome[key] = f"Could not start: {err}"
    _skipped[installation_id] = {**_skipped.get(installation_id, {}),
                                 **{k: v for k, v in outcome.items()
                                    if v not in ("started", "already running")}}
    return outcome


# Why a bulk run could not start a work item, until the next bulk run (kept in memory: the
# panel shows it right after starting).
_skipped: dict[str, dict[str, str]] = {}


async def latest_states(installation_id: str, keys: list[str]) -> dict[str, dict]:
    from .summary import counts, status_line
    if not keys:
        return {}
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select distinct on (issue_key) issue_key, id, state, created_at
               from runs where installation_id = %s and issue_key = any(%s)
                 and purpose = 'test' order by issue_key, created_at desc""",
            (installation_id, keys))).fetchall()
        out = {}
        for key, run_id, state, created in rows:
            res = [{"status": s} for (s,) in await (await conn.execute(
                "select status from criterion_results where run_id = %s", (run_id,))).fetchall()]
            out[key] = {"state": state, "runId": str(run_id), "createdAt": created.isoformat(),
                        "statusLine": status_line(res, state), "counts": counts(res)}
    skipped = _skipped.get(installation_id, {})
    for k in keys:
        if k in skipped:
            out.setdefault(k, {"state": None})["skipped"] = skipped[k]
    return out


class KeysRef(BaseModel):
    keys: list[str] = Field(max_length=MAX_BULK)


@router.post("/forge/jira/bulk/status")
async def bulk_status(body: KeysRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    return {"states": await latest_states(ctx.installation_id, body.keys)}


# ---------------------------------------------------------------- Jira Automation

def automation_inputs(payload: dict) -> dict:
    """The action's inputs, wherever this version of Automation puts them."""
    for k in ("inputs", "payload", "data"):
        v = payload.get(k)
        if isinstance(v, dict):
            inner = v.get("inputs") if isinstance(v.get("inputs"), dict) else v
            return inner
    return payload


def automation_error(message: str) -> dict:
    return {"errors": [{"message": message}]}


@router.post("/forge/automation/run")
async def automation_run(request: Request,
                         ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .presets import find_by_name
    from .runs import CannotStart, StartRunRequest, begin_run, site_ticket, upsert_installation
    payload = await request.json()
    log.info("automation run payload keys: %s", list(payload)[:10])
    inputs = automation_inputs(payload)
    key = str(inputs.get("issueKey") or "").strip().upper()
    if not key:
        return automation_error("Run TestNinja needs a work item key, such as {{issue.key}}.")
    await upsert_installation(ctx)
    preset_id = None
    if inputs.get("preset"):
        async with db.pool.connection() as conn:
            preset = await find_by_name(conn, ctx.installation_id, str(inputs["preset"]))
        if not preset:
            return automation_error(f"TestNinja has no preset called {inputs['preset']}.")
        preset_id = preset["id"]
    only_failed = str(inputs.get("onlyFailed") or "").lower() in ("true", "1", "yes")
    # Where to test, in words: "android, ios", "desktop and phone", "both platforms".
    from .screens import from_text
    where = from_text(str(inputs.get("screens") or ""), apps=True) or None
    try:
        ticket = await site_ticket(ctx.installation_id, key)
        run, already = await begin_run(
            ctx.installation_id, ticket,
            StartRunRequest(issueKey=key, mode="rerun_failed" if only_failed else "run",
                            presetId=preset_id, screens=where,
                            previewUrl=(str(inputs.get("previewUrl") or "").strip() or None)),
            triggered_by=ctx.account_id, trigger="automation")
    except CannotStart as err:
        return automation_error(f"TestNinja could not test {key}: {err}")
    return {"runId": run["id"], "started": not already,
            "message": ("Already testing " if already else "Testing ") + key}


@router.post("/forge/automation/result")
async def automation_result(request: Request,
                            ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from . import workitems
    payload = await request.json()
    inputs = automation_inputs(payload)
    key = str(inputs.get("issueKey") or "").strip().upper()
    if not key:
        return automation_error("Get TestNinja result needs a work item key, such as "
                                "{{issue.key}}.")
    async with db.pool.connection() as conn:
        state = await workitems.compute(conn, ctx.installation_id, key)
        summary = None
        if state["runId"]:
            row = await (await conn.execute("select summary from runs where id = %s",
                                            (state["runId"],))).fetchone()
            summary = row[0] if row else None
    return {"status": state["status"], "approval": state["approval"],
            "failed": state["failed"], "passed": state["passed"], "total": state["total"],
            "summary": summary or "No TestNinja run yet.", "gate": state["gate"],
            "runId": state["runId"] or ""}
