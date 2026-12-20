"""TestNinja as an agent in Jira.

Four ways in, one way of running:

- The Rovo agent connector (`rovo:agentConnector`) sends A2A 1.0 JSON-RPC to /forge/agent/a2a
  when someone assigns a work item to TestNinja, mentions it in a comment, assigns it in a
  workflow step or an automation rule, or chats with it in Rovo. A work item request starts a
  run; Jira polls GetTask, and the task completes with the results when the run finishes.
- Moving a work item into one of the statuses chosen in settings starts a run
  (`avi:jira:updated:issue`, /forge/jira/events).
- A comment starting with /testninja on a work item starts a run, as on a pull request
  (`avi:jira:commented:issue`).

Jira does not post the agent's answer on the work item, so every run started here ends with a
TestNinja comment on it (reports.py).
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from . import db, reports
from .asks import Ask, parse_ask
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, forge_tokens
from .runs import (CannotStart, NoCriteria, StartRunRequest, begin_run, load_run,
                   read_ticket_with)

log = logging.getLogger("testninja.agent")
router = APIRouter()

HELP = ("I test a work item's acceptance criteria on its preview, in a real browser, and post "
        "the results on the work item.\n\n"
        "- **Assign a work item to me** to test all of its criteria.\n"
        "- **Mention me in a comment** to test again, with instructions: \"re-test criterion 3 "
        "on a phone\", \"re-test the failed ones\", \"check the search with a very long "
        "title\". Ask \"what failed?\" for the latest results.\n"
        "- **In chat,** ask \"what failed in this sprint?\" or \"which work items are waiting "
        "for approval?\", or ask me to test a work item.")

WORK_ITEM_INVOCATIONS = ("ISSUE_ASSIGNMENT", "ISSUE_COMMENT_MENTION", "ISSUE_WORKFLOW_ASSIGNMENT",
                         "ISSUE_MANUAL_TRIGGER", "AUTOMATION")
ASKED = {"ISSUE_ASSIGNMENT": "Assigned by ", "ISSUE_WORKFLOW_ASSIGNMENT": "Assigned by ",
         "ISSUE_COMMENT_MENTION": "Asked by ", "ISSUE_MANUAL_TRIGGER": "Asked by ",
         "AUTOMATION": "Started by an automation rule for "}


class TaskNotFound(Exception):
    pass


# ---------------------------------------------------------------- A2A objects

def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def task_object(task_id: str, context_id: str | None, state: str, text: str) -> dict:
    """An A2A 1.0 Task with a status message (what Jira shows the person)."""
    return {
        "id": task_id, "contextId": context_id,
        "status": {
            "state": f"TASK_STATE_{state.upper()}",
            "message": {"role": "ROLE_AGENT", "parts": [{"text": text}],
                        "messageId": str(uuid.uuid4()), "taskId": task_id,
                        "contextId": context_id},
            "timestamp": _now(),
        },
    }


def rpc_error(rpc_id, code: int, message: str) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": rpc_id,
                         "error": {"code": code, "message": message}})


@router.post("/forge/agent/a2a")
async def a2a(request: Request, ctx: Annotated[ForgeContext, Depends(forge_context)],
              tokens: Annotated[ForgeTokens, Depends(forge_tokens)]):
    """JSON-RPC from the Rovo agent connector (A2A 1.0 method names; the 0.3 names are
    accepted too)."""
    from .pullrequests import remember
    body = await request.json()
    rpc_id, method = body.get("id"), body.get("method", "")
    params = body.get("params") or {}
    log.info("a2a %s %s", method, json.dumps(params)[:1500])
    await remember(ctx, tokens)
    try:
        if method in ("SendMessage", "message/send"):
            result = {"task": await send_message(ctx, tokens, params)}
        elif method in ("GetTask", "tasks/get"):
            result = await get_task(ctx, params.get("id") or params.get("taskId"))
        elif method in ("CancelTask", "tasks/cancel"):
            result = await cancel_task(ctx, params.get("id") or params.get("taskId"))
        else:
            return rpc_error(rpc_id, -32004, f"{method} is not supported")
    except TaskNotFound:
        return rpc_error(rpc_id, -32001, "Task not found")
    return {"jsonrpc": "2.0", "id": rpc_id, "result": result}


async def send_message(ctx: ForgeContext, tokens: ForgeTokens, params: dict) -> dict:
    message = params.get("message") or {}
    parts = message.get("parts") or []
    text = "\n".join(p["text"] for p in parts if isinstance(p.get("text"), str)).strip()
    data = next((p["data"] for p in parts if isinstance(p.get("data"), dict)), {})
    context_id = message.get("contextId") or str(uuid.uuid4())
    task_id = str(uuid.uuid4())
    issue = data.get("issue") or {}
    key = (issue.get("fields") or {}).get("key") or issue.get("key")
    invocation = data.get("invocationType")
    if key and invocation in WORK_ITEM_INVOCATIONS:
        if invocation == "ISSUE_COMMENT_MENTION":
            ask = parse_ask((data.get("comment") or {}).get("body") or "")
        elif invocation == "AUTOMATION":
            ask = parse_ask((data.get("automation") or {}).get("prompt") or "")
        else:
            ask = Ask()                      # assigned: test every criterion
        state, reply, run_id = await work_item_request(
            ctx, tokens, key, ask, asked_by=data.get("userAccountId") or ctx.account_id,
            asked=ASKED.get(invocation, "Asked by "), task_id=task_id)
    else:
        from .chat import answer
        state, reply, run_id = await answer(ctx, tokens, text, context_id, task_id)
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into agent_tasks (id, installation_id, context_id, issue_key, run_id,
                                        state, ask, reply)
               values (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (task_id, ctx.installation_id, context_id, key, run_id, state, text[:4000],
             reply[:8000]))
    return task_object(task_id, context_id, state, reply)


async def work_item_request(ctx: ForgeContext, tokens: ForgeTokens, key: str, ask: Ask, *,
                            asked_by: str | None, asked: str,
                            task_id: str | None = None) -> tuple[str, str, str | None]:
    """Carry out a request about one work item. Returns (A2A state, reply, run id)."""
    if ask.intent == "help":
        return "completed", HELP, None
    if ask.intent == "status":
        text, run = await latest_results(ctx.installation_id, key, with_run=True)
        if run and asked_by:
            # Jira keeps the agent's answer in a private panel; a mention ("why did PAY-88
            # fail?") is a question asked in front of the team, so the answer goes there too.
            from .media import has_recording, watch_url
            watch = watch_url(run["id"]) \
                if has_recording(run) else None
            args = {"watch": watch, "asked_by": asked_by, "asked": asked}
            await reports.post_comment(ctx.installation_id, key, reports.adf(run, **args),
                                       fallback=reports.simple_adf(run, **args))
        return "completed", text, None
    try:
        run_id, reply = await start_for_work_item(
            ctx.installation_id, key, ask, asked_by=asked_by, asked=asked, trigger="agent",
            task_id=task_id, cloud_id=ctx.cloud_id, token=tokens.system)
    except AskedInstead as err:
        return "completed", str(err), None
    except CannotStart as err:
        # The answer in Jira's agent panel is private to the person; the comment is not.
        await reports.post_comment(ctx.installation_id, key,
                                   reports.notice_adf(str(err), asked_by))
        return "completed", f"I could not start testing {key}: {err}", None
    return "working", reply, run_id


async def start_for_work_item(installation_id: str, key: str, ask: Ask, *,
                              asked_by: str | None, asked: str, trigger: str,
                              task_id: str | None = None, cloud_id: str | None = None,
                              token: str | None = None, test_account_id: str | None = None,
                              preview: str | None = None) -> tuple[str, str]:
    """Start a run that ends with a results comment on the work item. Returns (run id, a
    sentence saying what is being tested). Raises CannotStart."""
    if cloud_id and token:
        try:
            ticket = await read_ticket_with(cloud_id, token, key)
        except Exception as err:  # noqa: BLE001  (fall back to the kept token)
            log.warning("reading %s with this call's token failed: %s", key, err)
            from .runs import site_ticket
            ticket = await site_ticket(installation_id, key)
    else:
        from .runs import site_ticket
        ticket = await site_ticket(installation_id, key)
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select agent_screens, agent_places from installations where installation_id = %s",
            (installation_id,))).fetchone()
    report = {"comment": True, "askedBy": asked_by, "asked": asked}
    if task_id:
        report["task"] = task_id
    body = StartRunRequest(issueKey=key, mode="rerun_failed" if ask.failed_only else "run",
                           steering=ask.steering, screens=ask.screens or None,
                           places=ask.places or None, testAccountId=test_account_id,
                           previewUrl=preview)
    try:
        return await _begin_for_work_item(installation_id, key, ticket, body, ask, row, report,
                                          asked_by=asked_by, trigger=trigger)
    except NoCriteria:
        # Ask for criteria on the work item instead of stopping; the run starts on the answer.
        from . import questions
        q = await questions.ask(
            installation_id, key, "criteria", ticket=ticket, started_by=asked_by,
            resume={"via": "work_item", "askedBy": asked_by, "asked": asked,
                    "trigger": trigger, "numbers": ask.numbers, "screens": ask.screens,
                    "places": ask.places, "steering": ask.steering,
                    "failedOnly": ask.failed_only})
        if not q:
            raise
        raise AskedInstead(f"{key} has no acceptance criteria yet. I drafted some and asked on "
                           "the work item; I'll start testing as soon as they're confirmed.") \
            from None


class AskedInstead(CannotStart):
    """TestNinja asked a question on the work item instead of starting (the message says so);
    the question's own comment is the answer on the work item, so no notice is posted."""


async def _begin_for_work_item(installation_id: str, key: str, ticket: dict,
                               body: StartRunRequest, ask: Ask, row, report: dict, *,
                               asked_by: str | None, trigger: str) -> tuple[str, str]:
    run, already = await begin_run(installation_id, ticket, body, triggered_by=asked_by,
                                   trigger=trigger, numbers=ask.numbers or None,
                                   report_to=report,
                                   default_screens=list(row[0]) if row and row[0] else None,
                                   default_places=list(row[1]) if row and row[1] else None)
    if already:
        async with db.pool.connection() as conn:
            await conn.execute(
                "update runs set report_to = coalesce(report_to, %s) where id = %s",
                (json.dumps(report), run["id"]))
        return run["id"], (f"I am already testing {key}. I will post the results on the work "
                           "item when this run finishes.")
    return run["id"], describe_start(run)


def describe_start(run: dict) -> str:
    from .screens import describe
    n = len({r["criterion"] for r in run["results"]})
    what = f"{n} acceptance {'criterion' if n == 1 else 'criteria'}"
    where = reports.tested_line(run) or run["previewUrl"]
    out = f"Testing {what} of {run['issueKey']}{describe(run.get('screens'))}, on {where}."
    if run.get("steering"):
        out += f" Instructions for the tester: \"{run['steering']}\"."
    return out + " I will post the results on the work item in a few minutes."


async def latest_results(installation_id: str, key: str, *, with_run: bool = False):
    """The latest finished test of a work item as Markdown, with the recording and the work
    item's address. With with_run, returns (text, run or None)."""
    from .media import has_recording, watch_url
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select id from runs where installation_id = %s and issue_key = %s
                 and purpose = 'test' and state in ('finished', 'error')
               order by created_at desc limit 1""",
            (installation_id, key))).fetchone()
        run = await load_run(conn, str(row[0]), installation_id, with_links=False) if row \
            else None
        site = (await (await conn.execute(
            "select site_url from installations where installation_id = %s",
            (installation_id,))).fetchone() or [None])[0]
    if not run:
        text = f"{key} has not been tested yet. Assign it to me, or ask me to test it."
        return (text, None) if with_run else text
    watch = watch_url(str(run["id"])) if has_recording(run) \
        else None
    panel = f"{site.rstrip('/')}/browse/{key}" if site else None
    text = reports.markdown(run, watch=watch, panel=panel)
    return (text, run) if with_run else text


async def get_task(ctx: ForgeContext, task_id: str | None) -> dict:
    from .media import has_recording, watch_url
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select context_id, run_id, state, reply, issue_key from agent_tasks
               where id = %s and installation_id = %s""",
            (task_id, ctx.installation_id))).fetchone()
        if not row:
            raise TaskNotFound
        context_id, run_id, state, reply, key = row
        if not run_id:
            return task_object(task_id, context_id, state, reply or "")
        run = await load_run(conn, str(run_id), ctx.installation_id, with_links=False)
        site = (await (await conn.execute(
            "select site_url from installations where installation_id = %s",
            (ctx.installation_id,))).fetchone() or [None])[0]
    if not run:
        return task_object(task_id, context_id, "failed", "The run was removed.")
    if run["state"] in ("queued", "running"):
        return task_object(task_id, context_id, "working", f"{run['summary']}\n\n{reply or ''}")
    watch = watch_url(str(run_id)) if has_recording(run) \
        else None
    panel = f"{site.rstrip('/')}/browse/{run['issueKey']}" if site else None
    state = {"finished": "completed", "cancelled": "canceled"}.get(run["state"], "failed")
    text = reports.markdown(run, watch=watch, panel=panel)
    async with db.pool.connection() as conn:
        await conn.execute(
            "update agent_tasks set state = %s, reply = %s, updated_at = now() where id = %s",
            (state, text[:8000], task_id))
    return task_object(task_id, context_id, state, text)


async def cancel_task(ctx: ForgeContext, task_id: str | None) -> dict:
    from .runs import cancel
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select run_id from agent_tasks where id = %s and installation_id = %s",
            (task_id, ctx.installation_id))).fetchone()
    if not row:
        raise TaskNotFound
    if row[0]:
        await cancel(ctx.installation_id, str(row[0]))
    async with db.pool.connection() as conn:
        await conn.execute("update agent_tasks set state = 'canceled' where id = %s",
                           (task_id,))
    return await get_task(ctx, task_id)


# ---------------------------------------------------------------- Jira events

@router.post("/forge/jira/events")
async def jira_event(request: Request, ctx: Annotated[ForgeContext, Depends(forge_context)],
                     tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Work item events from the Jira app's trigger (answered within Forge's 5 seconds)."""
    from .pullrequests import in_background, remember
    await remember(ctx, tokens)
    event = await request.json()
    kind = event.get("eventType", "")
    issue = event.get("issue") or {}
    key = issue.get("key")
    if not key:
        return {"ok": True}
    # A retried event (after an error here) may arrive again; begin_run never starts a second
    # run while one is active on the work item.
    if kind == "avi:jira:updated:issue":
        moved = next((i for i in (event.get("changelog") or {}).get("items") or []
                      if i.get("field") == "status" or i.get("fieldId") == "status"), None)
        if moved:
            in_background(on_status_change(ctx.installation_id, key, moved,
                                           (event.get("atlassianId")
                                            or (event.get("user") or {}).get("accountId"))))
    elif kind == "avi:jira:commented:issue":
        comment = event.get("comment") or {}
        text = adf_text(comment.get("body"))
        from .pullrequests import COMMAND
        author = (comment.get("author") or {}).get("accountId")
        if COMMAND.search(text or "") and not comment_edited(comment):
            command_text = COMMAND.search(text).group(1)
            in_background(on_comment_command(ctx.installation_id, key, command_text, author))
        elif text and not comment_edited(comment):
            # A reply to a question TestNinja asked on this work item (questions.py).
            from . import questions
            in_background(questions.on_reply(ctx.installation_id, key, text, author))
    return {"ok": True}


def comment_edited(comment: dict) -> bool:
    """The comment event fires on edits too; only a new comment is a request."""
    created, updated = comment.get("created"), comment.get("updated")
    return bool(created and updated and created != updated)


def adf_text(node) -> str:
    """Plain text of an Atlassian document (comment bodies in events are ADF)."""
    if isinstance(node, str):
        return node
    if not isinstance(node, dict):
        return ""
    if node.get("type") == "text":
        return node.get("text", "")
    if node.get("type") == "mention":
        return (node.get("attrs") or {}).get("text", "")
    if node.get("type") == "hardBreak":
        return "\n"
    inner = "".join(adf_text(c) for c in node.get("content") or [])
    return inner + ("\n" if node.get("type") in ("paragraph", "heading", "listItem") else "")


async def on_status_change(installation_id: str, key: str, moved: dict,
                           actor: str | None) -> None:
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select start_statuses from installations where installation_id = %s",
            (installation_id,))).fetchone()
    wanted = row[0] if row else []
    to_id, to_name = str(moved.get("to") or ""), (moved.get("toString") or "").strip()
    if not any(str(s.get("id")) == to_id or (s.get("name") or "").lower() == to_name.lower()
               for s in wanted or []):
        return
    try:
        await start_for_work_item(installation_id, key, Ask(), asked_by=actor,
                                  asked=f"Moved to {to_name} by ", trigger="workflow")
    except AskedInstead:
        pass
    except CannotStart as err:
        await reports.post_comment(installation_id, key, reports.notice_adf(
            f"{key} moved to {to_name}, but TestNinja could not start testing: {err}", actor))
    except Exception:
        log.exception("could not start a run for %s after its status changed", key)


async def on_comment_command(installation_id: str, key: str, command: str,
                             author: str | None) -> None:
    ask = parse_ask(command)
    if ask.intent == "help":
        await reports.post_comment(installation_id, key, reports.notice_adf(
            HELP.replace("**", ""), author))
        return
    if ask.intent == "status":
        async with db.pool.connection() as conn:
            row = await (await conn.execute(
                """select id from runs where installation_id = %s and issue_key = %s
                     and purpose = 'test' order by created_at desc limit 1""",
                (installation_id, key))).fetchone()
            run = await load_run(conn, str(row[0]), installation_id, with_links=False) \
                if row else None
        body = reports.adf(run, asked_by=author) if run else reports.notice_adf(
            f"{key} has not been tested yet.", author)
        await reports.post_comment(installation_id, key, body)
        return
    try:
        await start_for_work_item(installation_id, key, ask, asked_by=author,
                                  asked="Asked by ", trigger="comment")
    except AskedInstead:
        pass
    except CannotStart as err:
        await reports.post_comment(installation_id, key, reports.notice_adf(
            f"Could not start testing: {err}", author))
    except Exception:
        log.exception("could not act on the /testninja comment on %s", key)
