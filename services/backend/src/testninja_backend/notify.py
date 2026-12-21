"""Chat notifications: Slack, Microsoft Teams and Google Chat, through incoming webhooks.

Off by default. An admin adds a channel's webhook address in settings and picks which changes
post there. TestNinja posts when a work item's testing changes state, not on every run:

  failed     the latest run has failures (it did not before)
  awaiting   a pull request's current commit passed and waits for someone to approve it
  approved   the work item's pull requests are approved
  changes    someone requested changes

Each message carries the work item, the one summary sentence, the reason it is held up when it
is, and buttons that open the work item and the pull request. The change is worked out in
workitems.sync, which already compares the work item's state with the last one it wrote.

Addresses are sealed per site (secrets_box) and must be a known chat service's webhook host, so
the setting cannot be used to make the TestNinja service call anything else.
"""

from __future__ import annotations

import logging
import re
from typing import Annotated
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .accounts import require_settings
from .forge_auth import ForgeContext, forge_context
from .secrets_box import seal, unseal

log = logging.getLogger("testninja.notify")
router = APIRouter()

EVENTS = ("failed", "awaiting", "approved", "changes", "question", "customer", "finished")
# A Jira Automation rule's "Incoming webhook" trigger gets "finished": every test run and suite
# run that ends, with its result as {{webhookData}} (and the work item as the rule's issue), so a
# rule reacts the moment TestNinja is done instead of waiting a guessed time.
AUTOMATION_PATHS = {"api-private.atlassian.com": "/automation/webhooks/",
                    "automation.atlassian.com": "/pro/hooks/"}
# Webhook hosts per chat service. Teams' Workflows webhooks live on Power Automate's hosts.
HOSTS = {
    "slack": (re.compile(r"^hooks\.slack\.com$"),),
    "teams": (re.compile(r"^[a-z0-9-]+\.webhook\.office\.com$"),
              re.compile(r"^[a-z0-9-.]+\.logic\.azure\.com$"),
              re.compile(r"^[a-z0-9-.]+\.environment\.api\.powerplatform\.com$")),
    "google_chat": (re.compile(r"^chat\.googleapis\.com$"),),
}
NAMES = {"slack": "Slack", "teams": "Microsoft Teams", "google_chat": "Google Chat",
         "automation": "Jira Automation"}


def kind_of(url: str) -> str | None:
    u = urlparse(url.strip())
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.port not in (None, 443):
        return None
    host = u.hostname.lower()
    if host in AUTOMATION_PATHS:
        return "automation" if u.path.startswith(AUTOMATION_PATHS[host]) else None
    for kind, pats in HOSTS.items():
        if any(p.match(host) for p in pats):
            return kind
    return None


def sealed_parts(value: str) -> tuple[str, str | None]:
    """A Jira Automation hook keeps its secret beside the address: "address\nsecret"."""
    url, _, secret = value.partition("\n")
    return url, secret or None


def hint(url: str) -> str:
    u = urlparse(url)
    return f"{u.hostname}/…{url.strip()[-6:]}"


# ---------------------------------------------------------------- what changed

def event_of(prev: dict | None, now: dict) -> str | None:
    """The change worth a message, comparing the work item's last written state with its new
    one (workitems.compute), or None."""
    before = prev or {}
    if now.get("status") == "Failed" and before.get("status") != "Failed":
        return "failed"
    if now.get("approval") == before.get("approval"):
        # A passing run on a pull request that already waited (a new commit): say it again only
        # when the run is new.
        if (now.get("approval") == "Awaiting approval" and now.get("status") == "Passed"
                and before.get("status") != "Passed"):
            return "awaiting"
        return None
    if now.get("approval") == "Approved":
        return "approved"
    if now.get("approval") == "Changes requested":
        return "changes"
    if now.get("approval") == "Awaiting approval" and now.get("status") == "Passed":
        return "awaiting"
    return None


HEADLINE = {
    "test": "🔔 TestNinja is connected to this channel",
    "failed": "❌ {key} failed testing",
    "awaiting": "👀 {key} passed and waits for a reviewer",
    "approved": "✅ {key} is approved",
    "changes": "✋ Changes requested on {key}",
    "question": "❓ TestNinja needs an answer on {key}",
    "customer": "📣 A customer's problem is fixed: {key}",
}


def message(kind: str, event: str, item: dict) -> dict:
    """The webhook body for one chat service."""
    key = item["key"]
    title = HEADLINE[event].format(key=key)
    lines = [x for x in (item.get("summary"), item.get("sentence"), item.get("reason")) if x]
    buttons = [("Open in Jira", item["url"])] + ([("Open the pull request", item["prUrl"])]
                                                 if item.get("prUrl") else []) \
        + ([("Watch the recording", item["watchUrl"])] if item.get("watchUrl") else [])
    buttons = [(label, url) for label, url in buttons if url]
    if kind == "slack":
        blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": f"*{_slack(title)}*\n"
                                               + "\n".join(_slack(x) for x in lines)}}]
        if buttons:
            blocks.append({"type": "actions", "elements": [
                {"type": "button", "text": {"type": "plain_text", "text": label}, "url": url}
                for label, url in buttons]})
        return {"text": title, "blocks": blocks}
    if kind == "teams":
        card = {"type": "AdaptiveCard", "version": "1.4",
                "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                "body": [{"type": "TextBlock", "text": title, "weight": "Bolder", "wrap": True}]
                + [{"type": "TextBlock", "text": x, "wrap": True, "spacing": "Small"} for x in lines],
                "actions": [{"type": "Action.OpenUrl", "title": label, "url": url}
                            for label, url in buttons]}
        return {"type": "message", "attachments": [
            {"contentType": "application/vnd.microsoft.card.adaptive", "content": card}]}
    # Google Chat
    return {"cardsV2": [{"cardId": f"testninja-{key}", "card": {
        "header": {"title": title, "subtitle": "TestNinja"},
        "sections": [{"widgets": [{"textParagraph": {"text": x}} for x in lines]
                      + ([{"buttonList": {"buttons": [
                          {"text": label, "onClick": {"openLink": {"url": url}}}
                          for label, url in buttons]}}] if buttons else [])}]}}],
            "text": title}


def _slack(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


async def post(kind: str, url: str, body: dict) -> str | None:
    """Send one message; returns the problem, or None when it went through."""
    url, secret = sealed_parts(url)
    headers = {"X-Automation-Webhook-Token": secret} if kind == "automation" and secret else {}
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as http:
            r = await http.post(url, json=body, headers=headers)
        if r.status_code >= 300:
            return f"{NAMES[kind]} answered {r.status_code}: {r.text[:160]}"
    except httpx.HTTPError as err:
        return f"Could not reach {NAMES[kind]}: {type(err).__name__}"
    return None


async def on_change(installation_id: str, issue_key: str, prev: dict | None, now: dict) -> None:
    """Called by workitems.sync after it worked out a work item's new state."""
    event = event_of(prev, now)
    if not event:
        return
    await send(installation_id, issue_key, event, now)


async def question_asked(installation_id: str, q: dict) -> None:
    """TestNinja asked someone on a work item (questions.py)."""
    lines = {"criteria": "It has no acceptance criteria; TestNinja drafted some to confirm.",
             "preview": "TestNinja can't find where the pull request is running.",
             "sign_in": "Checks need a sign-in TestNinja doesn't have; a one-time form is "
                        "linked on the work item."}
    await send(installation_id, q["issue_key"], "question", {},
               extra={"sentence": lines.get(q["kind"])})


async def customer_fixed(installation_id: str, request_key: str, sentence: str) -> None:
    """A customer's reported problem was fixed, tested and merged (customers.py)."""
    await send(installation_id, request_key, "customer", {}, extra={"sentence": sentence})


async def send(installation_id: str, issue_key: str, event: str, now: dict,
               extra: dict | None = None) -> None:
    project = issue_key.split("-")[0]
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select id, kind, url_sealed from chat_webhooks where installation_id = %s
               and %s = any(events) and (cardinality(projects) = 0 or %s = any(projects))""",
            (installation_id, event, project))).fetchall()
        if not rows:
            return
        item = {**await details(conn, installation_id, issue_key, now), **(extra or {})}
    for hook_id, kind, sealed in rows:
        try:
            problem = await post(kind, unseal(installation_id, sealed), message(kind, event, item))
        except Exception as err:  # noqa: BLE001  (never let a chat message break a sync)
            problem = f"Could not send: {type(err).__name__}"
        async with db.pool.connection() as conn:
            if problem:
                await conn.execute(
                    """update chat_webhooks set last_error = %s, last_error_at = now()
                       where id = %s""", (problem, hook_id))
                log.info("chat webhook %s: %s", hook_id, problem)
            else:
                await conn.execute(
                    "update chat_webhooks set last_sent_at = now(), last_error = null where id = %s",
                    (hook_id,))


async def details(conn, installation_id: str, issue_key: str, now: dict) -> dict:
    row = await (await conn.execute(
        "select site_url from installations where installation_id = %s",
        (installation_id,))).fetchone()
    site = ((row[0] if row else None) or "").rstrip("/")
    run = await (await conn.execute(
        """select r.id, r.summary, r.ticket_summary, e.recording_path is not null
           from runs r left join run_evidence e on e.run_id = r.id
           where r.id = %s""", (now.get("runId"),))).fetchone() if now.get("runId") else None
    pr = await (await conn.execute(
        """select host, repo_full_name, pr_number, html_url, repo_private from pull_requests
           where jira_installation = %s and issue_key = %s and state = 'open'
           order by updated_at desc limit 1""", (installation_id, issue_key))).fetchone()
    pr_link = None
    if pr:
        pr_link = pr[3] or (f"https://github.com/{pr[1]}/pull/{pr[2]}" if pr[0] == "github"
                            else f"https://bitbucket.org/{pr[1]}/pull-requests/{pr[2]}")
    watch = None
    if run and run[3] and pr and pr[4]:
        # Recordings go into chat only for private repositories, as on pull requests.
        from .media import watch_url
        watch = watch_url(str(run[0]))
    return {"key": issue_key, "summary": (run[2] if run else None),
            "sentence": (run[1] if run else None),
            "reason": now.get("gateReason") if now.get("gate") == "block" else None,
            "url": f"{site}/browse/{issue_key}" if site else None,
            "prUrl": pr_link, "watchUrl": watch}


# ---------------------------------------------------------------- settings

class Hook(BaseModel):
    id: str | None = None
    label: str = Field(min_length=1, max_length=80)
    url: str | None = Field(default=None, max_length=1000)
    secret: str | None = Field(default=None, max_length=300)    # Jira Automation's token
    events: list[str] = Field(default_factory=lambda: list(EVENTS), max_length=len(EVENTS))
    projects: list[str] = Field(default_factory=list, max_length=30)


class HookRef(BaseModel):
    id: str


async def listing(installation_id: str) -> dict:
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select id, kind, label, url_hint, events, projects, created_at, last_sent_at,
                      last_error, last_error_at from chat_webhooks where installation_id = %s
               order by created_at""", (installation_id,))
        cols = [c.name for c in cur.description]
        rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
    return {"hooks": [{
        "id": str(r["id"]), "kind": r["kind"], "service": NAMES[r["kind"]], "label": r["label"],
        "hint": r["url_hint"], "events": r["events"], "projects": r["projects"],
        "createdAt": r["created_at"].isoformat(),
        "lastSentAt": r["last_sent_at"].isoformat() if r["last_sent_at"] else None,
        "lastError": r["last_error"],
        "lastErrorAt": r["last_error_at"].isoformat() if r["last_error_at"] else None,
    } for r in rows], "events": list(EVENTS)}


@router.post("/forge/settings/notifications")
async def get_hooks(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    return await listing(ctx.installation_id)


@router.post("/forge/settings/notifications/save")
async def save_hook(body: Hook, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    new_kind = kind_of(body.url) if body.url else None
    automation = new_kind == "automation" if new_kind else bool(body.id) and await _is_automation(
        ctx.installation_id, body.id)
    events = ["finished"] if automation else [e for e in dict.fromkeys(body.events)
                                                 if e in EVENTS and e != "finished"]
    if not events:
        raise HTTPException(400, {"error": "Pick at least one change to post about."})
    if new_kind == "automation" and not (body.secret or "").strip():
        raise HTTPException(400, {"error": "Paste the rule's secret too: Jira Automation shows "
                                           "it under the webhook address."})
    stored = (lambda url: f"{url.strip()}\n{(body.secret or '').strip()}"
              if new_kind == "automation" else url.strip())
    projects = [p.strip().upper() for p in body.projects if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,19}", p.strip())]
    async with db.pool.connection() as conn:
        if body.id:
            sets, args = ["label = %s", "events = %s", "projects = %s"], [body.label.strip(), events, projects]
            if body.url:
                kind = kind_of(body.url)
                if not kind:
                    raise HTTPException(400, {"error": BAD_URL})
                sets += ["kind = %s", "url_sealed = %s", "url_hint = %s"]
                args += [kind, seal(ctx.installation_id, stored(body.url)), hint(body.url)]
            await conn.execute(f"update chat_webhooks set {', '.join(sets)} "
                               "where id = %s and installation_id = %s",
                               (*args, body.id, ctx.installation_id))
        else:
            kind = kind_of(body.url or "")
            if not kind:
                raise HTTPException(400, {"error": BAD_URL})
            count = (await (await conn.execute(
                "select count(*) from chat_webhooks where installation_id = %s",
                (ctx.installation_id,))).fetchone())[0]
            if count >= 10:
                raise HTTPException(400, {"error": "A site can post to ten channels at most."})
            await conn.execute(
                """insert into chat_webhooks (installation_id, kind, label, url_sealed, url_hint,
                                              events, projects, created_by)
                   values (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (ctx.installation_id, kind, body.label.strip(), seal(ctx.installation_id,
                                                                     stored(body.url)),
                 hint(body.url), events, projects, ctx.account_id))
    return await listing(ctx.installation_id)


BAD_URL = ("Paste the channel's incoming webhook address: it starts with "
           "https://hooks.slack.com/ for Slack, https://chat.googleapis.com/ for Google Chat, "
           "a Workflows webhook address (…webhook.office.com, …logic.azure.com or "
           "…powerplatform.com) for Microsoft Teams, or "
           "https://api-private.atlassian.com/automation/webhooks/ for a Jira Automation rule.")


async def _is_automation(installation_id: str, hook_id: str) -> bool:
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select kind from chat_webhooks where id = %s and installation_id = %s",
            (hook_id, installation_id))).fetchone()
    return bool(row and row[0] == "automation")


@router.post("/forge/settings/notifications/delete")
async def delete_hook(body: HookRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    async with db.pool.connection() as conn:
        await conn.execute("delete from chat_webhooks where id = %s and installation_id = %s",
                           (body.id, ctx.installation_id))
    return await listing(ctx.installation_id)


@router.post("/forge/settings/notifications/test")
async def test_hook(body: HookRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Post a sample message, so the admin sees it arrive in the channel."""
    require_settings(ctx)
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select kind, url_sealed from chat_webhooks where id = %s and installation_id = %s",
            (body.id, ctx.installation_id))).fetchone()
    if not row:
        raise HTTPException(404, {"error": "That channel was removed."})
    site = (ctx.site_url or "").rstrip("/")
    item = {"key": "TestNinja",
            "sentence": "Messages arrive here when a work item fails testing, waits for a "
                        "reviewer, is approved or gets a change request, with buttons that open "
                        "it in Jira and on the pull request.",
            "url": f"{site}/jira/settings/apps" if site else None}
    body_out = sample_finished(site) if row[0] == "automation" else message(row[0], "test", item)
    problem = await post(row[0], unseal(ctx.installation_id, row[1]), body_out)
    async with db.pool.connection() as conn:
        await conn.execute(
            """update chat_webhooks set last_error = %s,
                      last_error_at = case when %s::text is null then last_error_at else now() end,
                      last_sent_at = case when %s::text is null then now() else last_sent_at end
               where id = %s""", (problem, problem, problem, body.id))
    out = await listing(ctx.installation_id)
    out["sent"] = problem is None
    out["problem"] = problem
    return out


# ---------------------------------------------------------------- Jira Automation

def sample_finished(site: str) -> dict:
    """What "Send a test" sends to an Automation rule: the shape of a real run's message."""
    return {"issues": [], "data": {
        "event": "finished", "test": True, "kind": "suite", "suite": "Release smoke test",
        "issueKey": "", "status": "Passed", "passed": 5, "failed": 0, "notVerified": 0,
        "total": 5, "summary": "5 of 5 tests passed.", "address": "https://staging.example.com",
        "release": "", "trigger": "automation", "runId": "",
        "watchUrl": "", "url": f"{site}/jira/apps" if site else ""}}


async def run_finished(run_id: str) -> None:
    """A test run or a suite run ended: start every Jira Automation rule that listens. The
    work item (for a work item's run) is the rule's issue; the result is {{webhookData}}."""
    from .media import has_recording, watch_url
    from .runs import load_run
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select r.installation_id, r.purpose, r.issue_key, r.trigger, r.report_to,
                      s.name, s.project_key, i.site_url
               from runs r left join test_suites s on s.id = r.suite_id
               left join installations i on i.installation_id = r.installation_id
               where r.id = %s""",
            (run_id,))).fetchone()
        if not row or row[1] not in ("test", "suite"):
            return
        installation_id, purpose, issue_key, trigger, report, suite, suite_project, site = row
        work_item = purpose == "test" and issue_key and not str(issue_key).startswith(
            ("page:", "suite:", "map:"))
        project = issue_key.split("-")[0] if work_item else (suite_project or "")
        hooks = await (await conn.execute(
            """select id, url_sealed from chat_webhooks where installation_id = %s
               and kind = 'automation' and 'finished' = any(events)
               and (cardinality(projects) = 0 or %s = any(projects))""",
            (installation_id, project))).fetchall()
        if not hooks:
            return
        run = await load_run(conn, run_id, installation_id, with_links=False)
    if not run:
        return
    c = run["counts"]
    status = ("Did not finish" if run["state"] != "finished" else "Failed" if c["failed"]
              else "Not verified" if c["could_not_verify"] else "Passed")
    from .suites import hub_url
    body = {"issues": [issue_key] if work_item else [], "data": {
        "event": "finished", "kind": "work item" if work_item else "suite",
        "issueKey": issue_key if work_item else "", "suite": suite or "",
        "status": status, "passed": c["passed"] + c["overridden"], "failed": c["failed"],
        "notVerified": c["could_not_verify"], "total": len(run["results"]),
        "summary": run.get("summary") or "", "address": run.get("previewUrl") or "",
        "release": (report or {}).get("release") or "", "trigger": trigger or "",
        "runId": str(run_id),
        "watchUrl": watch_url(str(run_id)) if has_recording(run) else "",
        "failing": [r.get("title") or r["criterion"].splitlines()[0] for r in run["results"]
                    if r["status"] == "failed"][:10],
        "url": hub_url(site) or ""}}
    for hook_id, sealed in hooks:
        try:
            problem = await post("automation", unseal(installation_id, sealed), body)
        except Exception as err:  # noqa: BLE001
            problem = f"Could not send: {type(err).__name__}"
        async with db.pool.connection() as conn:
            if problem:
                await conn.execute("""update chat_webhooks set last_error = %s,
                                      last_error_at = now() where id = %s""", (problem, hook_id))
                log.info("automation webhook %s: %s", hook_id, problem)
            else:
                await conn.execute("""update chat_webhooks set last_sent_at = now(),
                                      last_error = null where id = %s""", (hook_id,))
