"""Runs: started from Jira, executed by the runner, reported back here, shown in Jira.

Forge routes (/forge/jira/...) carry a Forge Invocation Token and act for one installation.
Runner routes (/runner/runs/{id}) carry the per-run token from launcher.run_token, so a runner
can read and report only the run it was started for.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
import logging
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from . import db, launcher
from . import screens as screen_sizes
from .accounts import record_login_check
from .secrets_box import unseal
from .criteria import parse_description
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens
from .summary import counts, status_line, summary_sentence

log = logging.getLogger("testninja.runs")
router = APIRouter()

ACTIVE = ("queued", "running")
STALE_MINUTES = 40          # a run still "running" after this is reported as failed
MAX_CRITERIA = 20


# ---------------------------------------------------------------- helpers

async def upsert_installation(ctx: ForgeContext) -> None:
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into installations (installation_id, app_environment, cloud_id, site_url)
               values (%s, %s, %s, %s)
               on conflict (installation_id) do update
                 set last_seen_at = now(), cloud_id = excluded.cloud_id,
                     site_url = excluded.site_url""",
            (ctx.installation_id, ctx.environment_type, ctx.cloud_id, ctx.site_url))


async def read_ticket(ctx: ForgeContext, tokens: ForgeTokens, issue_key: str) -> dict:
    return await read_ticket_with(ctx.cloud_id, tokens.system or tokens.user, issue_key)


async def read_ticket_with(cloud_id: str, token: str, issue_key: str) -> dict:
    issue = await JiraClient(cloud_id, token).issue(issue_key)
    fields = issue.get("fields") or {}
    parsed = parse_description(fields.get("description"))
    project = fields.get("project") or {}

    def person(p):
        return {"accountId": p.get("accountId"), "name": p.get("displayName")} \
            if isinstance(p, dict) and p.get("accountId") else None

    return {"id": issue.get("id"), "key": issue.get("key", issue_key),
            "summary": fields.get("summary"),
            "type": (fields.get("issuetype") or {}).get("name"),
            "projectType": project.get("projectTypeKey"),
            "status": (fields.get("status") or {}).get("name"),
            "reporter": person(fields.get("reporter")),
            "assignee": person(fields.get("assignee")),
            **parsed.to_dict()}


async def expire_stale_runs(conn) -> None:
    await conn.execute(
        """update runs set state = 'error', finished_at = now(),
                  error = 'The runner stopped reporting; the run was abandoned.'
           where state in ('queued', 'running')
             and created_at < now() - make_interval(mins => %s)""", (STALE_MINUTES,))


async def load_run(conn, run_id: str, installation_id: str | None = None,
                   with_links: bool = True) -> dict | None:
    q = ("select r.*, a.label as account_label from runs r "
         "left join test_accounts a on a.id = r.test_account_id where r.id = %s"
         + (" and r.installation_id = %s" if installation_id else ""))
    args = (run_id, installation_id) if installation_id else (run_id,)
    cur = await conn.execute(q, args)
    row = await cur.fetchone()
    if not row:
        return None
    cols = [c.name for c in cur.description]
    run = dict(zip(cols, row))
    cur = await conn.execute(
        "select * from criterion_results where run_id = %s order by position", (run_id,))
    rcols = [c.name for c in cur.description]
    results = [dict(zip(rcols, r)) for r in await cur.fetchall()]
    cur = await conn.execute("select * from run_evidence where run_id = %s", (run_id,))
    erow = await cur.fetchone()
    evidence = dict(zip([c.name for c in cur.description], erow)) if erow else {}
    out = await present_run(run, results, evidence, with_links)
    if run["state"] in ("queued", "running"):
        # The runner reports its action count when it finishes; until then, count the actions
        # the live steps show so far (taps and typing on phones too).
        n = await (await conn.execute(
            "select count(*) from run_steps where run_id = %s and kind = 'action'",
            (run_id,))).fetchone()
        out["browserActions"] = max(out["browserActions"] or 0, n[0] if n else 0)
    out["mainCheck"] = await main_check(conn, run)
    if out.get("places"):
        from .places import BUILTIN, custom_places, public
        custom = {p["id"]: p for p in await custom_places(conn, run["installation_id"])} \
            if any(p.startswith("c:") for p in out["places"]) else {}
        out["placeInfo"] = [public(BUILTIN.get(p) or custom.get(p) or
                                   {"id": p, "name": "A removed place"}) for p in out["places"]]
    if any(r.get("testId") for r in out["results"]):
        from .suites import test_info
        info = await test_info(conn, [r["testId"] for r in out["results"] if r.get("testId")])
        for r in out["results"]:
            if r.get("testId") in info:
                r.update(info[r["testId"]])
    if with_links and run.get("impact_id"):
        from .impact import for_run
        out["impact"] = await for_run(conn, str(run["impact_id"]))
    if with_links:
        from . import analysis, coverage, design, pagechecks, platforms
        out["pageChecks"] = await pagechecks.for_run(conn, run_id)
        out["platformChecks"] = await platforms.for_run(conn, run_id)
        out["designChecks"] = await design.for_run(conn, run_id)
        from . import reviews
        out["reviews"] = await reviews.for_run(conn, run_id)
        try:
            out["coverage"] = await coverage.run_view(conn, run)
        except Exception as err:  # the results show without it
            log.warning("coverage of run %s: %s", run_id, err)
        found = await analysis.for_run(conn, run_id)
        for r in out["results"]:
            if r["position"] in found:
                r["analysis"] = found[r["position"]]
        # Analysis arrives a few seconds after the run ends: the panel looks again meanwhile.
        problems = [r for r in out["results"] if r["status"] in ("failed", "could_not_verify")
                    and not r.get("byPerson")]
        finished = run.get("finished_at")
        out["analysisPending"] = bool(
            problems and run["purpose"] == "test" and finished
            and any("analysis" not in r for r in problems)
            and (datetime.now(UTC) - finished).total_seconds() < 240)
    if with_links:
        from .feedback import bugs_by_criterion, notes_for
        notes = await notes_for(conn, run_id)
        bugs = await bugs_by_criterion(conn, run["installation_id"], run["issue_key"])
        for r in out["results"]:
            r["notes"] = [n for n in notes if n["position"] == r["position"]]
            r["bugs"] = bugs.get(r["criterion"].lower(), [])
    return out


async def main_check(conn, run: dict) -> dict | None:
    """For a pull request run with failures: did they also fail on the destination branch?"""
    base = await (await conn.execute(
        """select state, baseline_branch, commit_sha from runs where baseline_of = %s
           order by created_at desc limit 1""", (run["id"],))).fetchone()
    if base:
        return {"state": base[0], "branch": base[1], "commit": base[2], "note": None}
    if run.get("baseline_note"):
        return {"state": "skipped", "branch": None, "commit": None, "note": run["baseline_note"]}
    return None


async def present_run(run: dict, results: list[dict], evidence: dict, with_links: bool) -> dict:
    """The run as the Jira UI sees it: camelCase, summary text, signed evidence links."""
    res = []
    for r in results:
        res.append({
            "position": r["position"], "criterion": r["criterion"], "status": r["status"],
            "expected": r["expected"], "observed": r["observed"], "blocker": r["blocker"],
            "attempts": r["attempts"],
            "startedAt": float(r["started_at_s"]) if r["started_at_s"] is not None else None,
            "judgedAt": float(r["judged_at_s"]) if r["judged_at_s"] is not None else None,
            "screenshotUrl": await launcher.signed_url(r["screenshot_path"])
            if with_links else None,
            "overrideReason": r["override_reason"],
            "mainStatus": r.get("main_status"),
            "screen": r.get("screen") or run["viewport"],
            "steps": r.get("steps") or [],
            "disputed": bool(r.get("disputed")),
            "standing": bool(r.get("standing_check_id")),
            "api": r.get("api") or None,
            "testId": str(r["test_id"]) if r.get("test_id") else None,
            "place": r.get("place"),
            "byPerson": bool(r.get("by_person")),
            "checkedBy": r.get("checked_by"),
            "checkedAt": r["checked_at"].isoformat() if r.get("checked_at") else None,
            "checkNote": r.get("check_note"),
        })
    state = run["state"]
    out = {
        "id": str(run["id"]), "issueKey": run["issue_key"], "state": state,
        "trigger": run["trigger"], "triggeredBy": run["triggered_by"],
        "steering": run.get("steering"),
        "previewUrl": run["preview_url"], "viewport": run["viewport"],
        "screens": run.get("screens") or [run["viewport"]],
        "places": run.get("places") or [],
        "builds": run.get("app_builds") or None, "devices": run.get("devices") or None,
        "commit": run["commit_sha"], "pullRequest": run["pull_request"],
        "repository": run.get("repository"), "outdated": bool(run.get("outdated")),
        "testAccountId": str(run["test_account_id"]) if run.get("test_account_id") else None,
        "testAccount": run.get("account_label"),
        "preset": {"id": str(run["preset_id"]) if run.get("preset_id") else None,
                   "name": run.get("preset_name")} if run.get("preset_name") else None,
        "error": run["error"],
        "summary": run["summary"] or summary_sentence(res, state),
        "statusLine": status_line(res, state), "counts": counts(res),
        "createdAt": run["created_at"].isoformat(),
        "startedAt": run["started_at"].isoformat() if run["started_at"] else None,
        "finishedAt": run["finished_at"].isoformat() if run["finished_at"] else None,
        "model": run["model"], "modelCalls": run["model_calls"],
        "costUsd": float(run["cost_usd"] or 0), "browserActions": run["browser_actions"],
        "results": res,
        "live": bool(run.get("live")) and state in ("queued", "running"),
        "suiteId": str(run["suite_id"]) if run.get("suite_id") else None,
        "impactId": str(run["impact_id"]) if run.get("impact_id") else None,
        "purpose": run.get("purpose"),
    }
    if evidence and with_links and (evidence.get("recording_path") or
                                     evidence.get("device_recordings")):
        # A signed link to the recording page, which anyone with it can open: the panel copies
        # it with "&c=<criterion>" to point at one moment (media.watch_url).
        from .media import watch_url
        out["watchUrl"] = watch_url(str(run["id"]))
    if evidence:
        out["evidence"] = {
            "recordingUrl": await launcher.signed_url(evidence.get("recording_path"))
            if with_links else None,
            "recordingSeconds": float(evidence["recording_seconds"])
            if evidence.get("recording_seconds") is not None else None,
            "contactSheetUrl": await launcher.signed_url(evidence.get("contact_sheet_path"))
            if with_links else None,
            "consoleErrors": evidence.get("console_errors") or [],
            "failedRequests": evidence.get("failed_requests") or [],
            "notTested": evidence.get("not_tested") or [],
            "agentNotes": evidence.get("agent_notes"),
            "deviceRecordings": [
                {**{k: v for k, v in rec.items() if k != "path"},
                 "url": await launcher.signed_url(rec.get("path")) if with_links else None}
                for rec in (evidence.get("device_recordings") or [])],
            "sideBySideUrl": await launcher.signed_url(evidence.get("side_by_side_path"))
            if with_links else None,
            "appProblems": evidence.get("app_problems") or [],
            "deviceLabels": evidence.get("device_labels") or None,
            "places": evidence.get("places") or [],
            "browserRecordings": [
                {**{k: v for k, v in rec.items() if k != "path"},
                 "url": await launcher.signed_url(rec.get("path")) if with_links else None}
                for rec in (evidence.get("browser_recordings") or [])],
        }
        if with_links:
            out["evidence"].update(evidence_logs(evidence))
    return out


def evidence_logs(evidence: dict) -> dict:
    """The network and console logs as lists for the results view, without bodies and headers
    (those load one request at a time: /forge/jira/runs/request)."""
    network = [{"i": i, "at": r.get("at"), "method": r.get("method"),
                "url": (r.get("url") or "")[:600], "status": r.get("status"),
                "type": r.get("type"), "mime": r.get("mime"), "ms": r.get("ms"),
                "size": r.get("size"), "position": r.get("position"),
                "screen": r.get("screen"), "api": bool(r.get("api")),
                "error": r.get("error"),
                "detail": bool(r.get("resBody") or r.get("reqBody") or r.get("reqHeaders"))}
               for i, r in enumerate(evidence.get("network") or [])]
    console = [{**{k: v for k, v in m.items() if k != "text"},
                "text": (m.get("text") or "")[:800]}
               for m in (evidence.get("console_log") or [])]
    return {"network": network, "console": console, "vitals": evidence.get("vitals") or []}


# ---------------------------------------------------------------- Forge routes

class IssueRequest(BaseModel):
    issueKey: str


@router.post("/forge/jira/issue-state")
async def issue_state(body: IssueRequest,
                      ctx: Annotated[ForgeContext, Depends(forge_context)],
                      tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Everything the ticket panel shows: what would be tested, the latest run, history."""
    from .pullrequests import remember
    await remember(ctx, tokens)
    ticket = await read_ticket(ctx, tokens, body.issueKey)
    async with db.pool.connection() as conn:
        await expire_stale_runs(conn)
        cur = await conn.execute(
            """select id from runs where installation_id = %s and issue_key = %s
                 and purpose = 'test'
               order by created_at desc limit 20""", (ctx.installation_id, body.issueKey))
        ids = [str(r[0]) for r in await cur.fetchall()]
        latest = await load_run(conn, ids[0], ctx.installation_id) if ids else None
        history = [await load_run(conn, i, ctx.installation_id, with_links=False)
                   for i in ids[1:]]
    for h in history:
        h.pop("results", None)
    from .accounts import list_accounts
    from .pullrequests import prs_for_issue
    from .feedback import coding_agent, standing_for
    from .presets import list_presets
    async with db.pool.connection() as conn:
        pull_requests = await prs_for_issue(conn, ctx.installation_id, body.issueKey)
        presets = await list_presets(conn, ctx.installation_id)
        agent = await coding_agent(conn, ctx.installation_id)
        standing = await standing_for(conn, ctx.installation_id, body.issueKey)
        from .places import catalog as place_catalog
        places = await place_catalog(conn, ctx.installation_id)
    accounts = [{"id": a["id"], "label": a["label"], "username": a["username"],
                 "isDefault": a["isDefault"], "lastLoginOkAt": a["lastLoginOkAt"]}
                for a in await list_accounts(ctx.installation_id)]
    from . import customers, personchecks, questions, specdrift
    async with db.pool.connection() as conn:
        question = await questions.for_issue(conn, ctx.installation_id, body.issueKey)
        person = await personchecks.for_issue(conn, ctx.installation_id, body.issueKey)
        spec = await specdrift.for_issue(conn, ctx.installation_id, body.issueKey)
        customer = await customers.for_issue(conn, ctx.installation_id, body.issueKey,
                                             ticket) if ticket.get("projectType") \
            == "service_desk" else None
        bug_of = await customers.request_for_bug(conn, ctx.installation_id, body.issueKey)
    return {"ticket": ticket, "latestRun": latest, "history": history, "accounts": accounts,
            "pullRequests": pull_requests, "presets": presets, "codingAgent": agent,
            "standingChecks": standing, "places": places, "question": question,
            "personChecks": person, "specFindings": spec, "customerReport": customer,
            "customerRequest": bug_of,
            "site": ctx.site_url, "accountId": ctx.account_id}


class StartRunRequest(BaseModel):
    issueKey: str
    mode: Literal["run", "rerun", "rerun_failed"] = "run"
    previewUrl: str | None = None
    criteria: list[str] | None = Field(default=None, max_length=MAX_CRITERIA)
    steering: str | None = Field(default=None, max_length=2000)
    viewport: Literal["desktop", "phone", "tablet", "android", "ios", "firefox", "edge",
                      "safari"] = "desktop"
    # Several screens in one run; overrides viewport when given. android and ios test the app
    # build on a cloud device; the others test the preview in a browser.
    screens: list[Literal["desktop", "phone", "tablet", "android", "ios", "firefox", "edge",
                          "safari"]] | None = Field(default=None, max_length=8)
    # The build each phone installs: a build id or a download link. Omitted: the pull
    # request's head commit build, else the work item's newest build.
    builds: dict[str, str] | None = None
    # Device model and OS per platform, e.g. {"ios": {"model": "ipad", "os": "26"}}.
    devices: dict[str, dict] | None = None
    # Saved test account to sign in with: an id, "none", or omitted for the default account.
    testAccountId: str | None = None
    # A run preset (presets.py): colour scheme, language, account, screens, instructions.
    presetId: str | None = None
    # Places the web screens test from (places.py): ids such as "de" or "c:<uuid>". Omitted:
    # the preset's places, else the runner's own connection.
    places: list[str] | None = Field(default=None, max_length=6)


class CannotStart(Exception):
    """A run could not start; the message says why, in words for the person who asked."""


class NoCriteria(CannotStart):
    """The work item has no acceptance criteria (questions.py asks for them)."""


@router.post("/forge/jira/runs")
async def start_run(body: StartRunRequest,
                    ctx: Annotated[ForgeContext, Depends(forge_context)],
                    tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    await upsert_installation(ctx)
    ticket = await read_ticket(ctx, tokens, body.issueKey)
    try:
        run, already = await begin_run(ctx.installation_id, ticket, body,
                                       triggered_by=ctx.account_id)
    except CannotStart as err:
        raise HTTPException(400, {"error": str(err)}) from err
    return {"alreadyRunning": already, "run": run}


async def begin_run(installation_id: str, ticket: dict, body: StartRunRequest, *,
                    triggered_by: str | None, trigger: str | None = None,
                    numbers: list[int] | None = None, report_to: dict | None = None,
                    default_screens: list[str] | None = None,
                    default_places: list[str] | None = None) -> tuple[dict, bool]:
    """Start a test run on a work item, from any surface: the panel, the agent, a status
    change, a comment, another agent. Returns (run, already running); raises CannotStart.

    numbers: test only these criteria (1-based, as numbered on the work item).
    default_screens: the screens when the request names none (the agent's setting)."""
    issue_key = body.issueKey
    async with db.pool.connection() as conn:
        await expire_stale_runs(conn)
        active = await (await conn.execute(
            """select id from runs where installation_id = %s and issue_key = %s
               and purpose = 'test' and state in ('queued', 'running') limit 1""",
            (installation_id, issue_key))).fetchone()
        if active:
            return await load_run(conn, str(active[0]), installation_id), True

        previous = None
        if body.mode != "run":
            prev = await (await conn.execute(
                """select id from runs where installation_id = %s and issue_key = %s
                   and purpose = 'test' order by created_at desc limit 1""",
                (installation_id, issue_key))).fetchone()
            previous = await load_run(conn, str(prev[0]), installation_id,
                                      with_links=False) if prev else None

    # A run on a ticket with an open pull request tests that PR's preview and commit.
    pr_link = None
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select id, preview_url, repo_full_name, pr_number, head_commit, preview_trusted,
                      host, from_fork, repo_uuid
               from pull_requests
               where jira_installation = %s and issue_key = %s and state = 'open'
               order by (preview_url is not null) desc, updated_at desc limit 1""",
            (installation_id, issue_key))
        row = await cur.fetchone()
    # The panel sends the address it shows; when that is the pull request's own preview, the
    # run still tests that pull request (its commit, its approval, its blast radius).
    same = bool(row and body.previewUrl and row[1]
                and body.previewUrl.strip().rstrip("/") == row[1].strip().rstrip("/"))
    if row and (not body.previewUrl or same):
        pr_link = {"id": str(row[0]), "host": row[6], "repo": row[2], "number": row[3],
                   "commit": row[4], "preview": row[1], "trusted": row[5], "fork": row[7],
                   "repoUuid": row[8]}
    criteria = [c.strip() for c in (body.criteria or ticket["criteria"]) if c and c.strip()]
    if numbers:
        missing = [n for n in numbers if not 1 <= n <= len(criteria)]
        if missing:
            have = (f"it has {len(criteria)}" if criteria else "it has none")
            raise CannotStart(f"{issue_key} has no criterion {missing[0]} ({have}).")
        criteria = [criteria[n - 1] for n in dict.fromkeys(numbers)]
    preview = (body.previewUrl or (pr_link or {}).get("preview")
               or (previous or {}).get("previewUrl") or ticket["previewUrl"] or "").strip()
    checks = None
    if body.mode == "rerun_failed" and previous:
        checks = [(r["criterion"], r["screen"], r.get("place")) for r in previous["results"]
                  if r["status"] in ("failed", "could_not_verify", "pending")]
        criteria = list(dict.fromkeys(c[0] for c in checks))
        if not criteria:
            raise CannotStart("Nothing failed in the last run.")
    if not criteria:
        raise NoCriteria("No acceptance criteria found on this work item. Add an "
                         "\"Acceptance criteria\" heading with a list under it, or type the "
                         "criteria in the panel.")
    criteria = criteria[:MAX_CRITERIA]
    preset = None
    if body.presetId:
        from .presets import get_preset, instructions
        async with db.pool.connection() as conn:
            preset = await get_preset(conn, installation_id, body.presetId)
        if not preset:
            raise CannotStart("That run preset no longer exists.")
        notes = instructions(preset)
        body = body.model_copy(update={
            "steering": "\n".join(x for x in (notes, body.steering) if x) or None,
            "screens": body.screens or preset["screens"] or None,
            "testAccountId": body.testAccountId or preset["testAccountId"],
            "places": body.places if body.places is not None else (preset.get("places") or None)})
    from . import places as place_list
    if body.places is not None:
        asked_places = body.places
    elif body.mode != "run" and previous:
        asked_places = previous.get("places")
    else:
        asked_places = default_places
    async with db.pool.connection() as conn:
        places = await place_list.normalise(conn, installation_id, asked_places)
    # Standing checks of the project join a full run (not a re-run of some criteria).
    standing: dict[str, str] = {}
    if body.mode == "run" and not body.criteria and not numbers:
        from .feedback import standing_for
        async with db.pool.connection() as conn:
            have = {c.strip().lower() for c in criteria}
            for sc in await standing_for(conn, installation_id, issue_key):
                if sc["criterion"].strip().lower() not in have \
                        and len(criteria) < MAX_CRITERIA:
                    criteria.append(sc["criterion"])
                    standing[sc["criterion"]] = sc["id"]
    if body.screens:
        screens = body.screens
    elif body.mode != "run" and previous:
        screens = previous.get("screens")
    else:
        screens = default_screens if body.viewport == "desktop" else None
    from . import builds as app_builds
    # Screens nobody asked for (none, or the agent's default browser sizes) give way to the
    # phones when the work item has app builds but no preview, as on a mobile-only PR.
    defaulted = not body.screens and not (body.mode != "run" and previous) \
        and (not screens or screens == default_screens)
    if defaulted and body.viewport == "desktop" \
            and not preview.startswith(("https://", "http://")):
        # No preview but app builds: test the app on the phones it has builds for.
        async with db.pool.connection() as conn:
            have = await app_builds.for_issue(conn, installation_id, issue_key)
            if pr_link:
                have.update(await app_builds.for_commit(
                    conn, installation_id, host=pr_link["host"], repo_uuid=pr_link["repoUuid"],
                    repo_full_name=pr_link["repo"], commit=pr_link["commit"]))
        screens = [p for p in screen_sizes.APPS if p in have] or screens or None
    planned = screen_sizes.normalise(screens or ([body.viewport] if body.viewport else None))
    if body.mode == "rerun_failed" and checks:
        planned = screen_sizes.normalise([c[1] for c in checks])
    if any(sc in screen_sizes.WEB for sc in planned) \
            and not preview.startswith(("https://", "http://")):
        raise CannotStart("No preview address. Open a pull request for this work item, add a "
                          "line like \"Preview: https://…\" to the description, or paste it "
                          "in the panel.")
    platforms = [sc for sc in planned if sc in screen_sizes.APPS]
    run_builds: dict = {}
    run_devices: dict = {}
    if platforms:
        async with db.pool.connection() as conn:
            try:
                rows = await app_builds.resolve(
                    conn, installation_id, issue_key, platforms, explicit=body.builds,
                    pr=pr_link, previous=previous if body.mode != "run" else None,
                    created_by=triggered_by)
            except app_builds.CannotUse as err:
                raise CannotStart(str(err)) from err
            conf = await app_builds.settings(conn, installation_id)
        run_builds = {p: app_builds.summary(r) for p, r in rows.items()}
        run_devices = {p: {**conf["devices"][p], **((body.devices or {}).get(p) or {})}
                       for p in platforms}

    # A full run on a pull request also runs the suite tests its changes reach (impact.py).
    picked, impact_id = [], None
    if pr_link and body.mode == "run" and not numbers \
            and any(sc in screen_sizes.WEB for sc in planned):
        from .pullrequests import load_pr, with_impact
        async with db.pool.connection() as conn:
            pr_full = await load_pr(conn, pr_link["id"])
            if pr_full:
                criteria, picked, impact_id = await with_impact(
                    conn, pr_full, {**ticket, "criteria": criteria})

    async with db.pool.connection() as conn:
        account_id = None
        if body.testAccountId == "none" or (
                pr_link and pr_link.get("fork") and preview == pr_link.get("preview")):
            account_id = None                  # a fork's preview runs code from outside the team
        elif body.testAccountId:
            ok = await (await conn.execute(
                "select 1 from test_accounts where id = %s and installation_id = %s",
                (body.testAccountId, installation_id))).fetchone()
            if not ok:
                raise CannotStart("That test account no longer exists.")
            account_id = body.testAccountId
        else:
            from .accounts import account_for_app
            account_id = await account_for_app(
                conn, installation_id, preview=preview or None,
                repo_full_name=(pr_link or {}).get("repo"),
                last_used=(previous or {}).get("testAccountId"))
        run_id = await insert_and_launch(
            conn, installation_id=installation_id, issue_key=issue_key, ticket=ticket,
            preview=preview or None, criteria=criteria, trigger=trigger or body.mode,
            triggered_by=triggered_by, steering=body.steering, viewport=body.viewport,
            account_id=account_id, pr=pr_link, screens=screens, checks=checks,
            report_to=report_to, preset=preset, standing=standing,
            app_builds=run_builds or None, devices=run_devices or None,
            # An address typed in Jira is trusted; a pull request's keeps that PR's trust.
            preview_trusted=(pr_link or {}).get("trusted", True) is not False
            if preview == (pr_link or {}).get("preview") else True, impact_id=impact_id,
            places=places)
        if picked:
            from .pullrequests import link_suite_tests
            await link_suite_tests(conn, run_id, picked)
        return await load_run(conn, str(run_id), installation_id), False


async def site_ticket(installation_id: str, issue_key: str) -> dict:
    """Read a work item with the app token kept for the site (for runs nobody started from the
    panel). Raises CannotStart when the site or the work item cannot be read."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select cloud_id, system_token from installations where installation_id = %s",
            (installation_id,))).fetchone()
    if not row or not row[0] or not row[1]:
        raise CannotStart("TestNinja has no access to this Jira site yet. Open any work item "
                          "once so the app can connect.")
    try:
        return await read_ticket_with(row[0], row[1], issue_key)
    except HTTPException as err:
        detail = err.detail if isinstance(err.detail, dict) else {}
        raise CannotStart(detail.get("error") or f"Could not read {issue_key}.") from err


async def insert_and_launch(conn, *, installation_id: str, issue_key: str, ticket: dict,
                            preview: str | None, criteria: list[str], trigger: str,
                            triggered_by: str | None, steering: str | None = None,
                            viewport: str = "desktop", account_id: str | None = None,
                            pr: dict | None = None, purpose: str = "test",
                            baseline_of: str | None = None, baseline_branch: str | None = None,
                            commit: str | None = None, preview_trusted: bool = True,
                            screens: list[str] | None = None,
                            checks: list[tuple[str, str]] | None = None,
                            report_to: dict | None = None, preset: dict | None = None,
                            standing: dict[str, str] | None = None,
                            app_builds: dict | None = None,
                            devices: dict | None = None, suite_id: str | None = None,
                            impact_id: str | None = None, exploration_id: str | None = None,
                            explorer: int | None = None, app: str | None = None,
                            places: list[str] | None = None) -> str:
    """Create a run with one pending result per criterion and screen, then start its runner.
    `screens` tests every criterion on each screen in turn (default: `viewport` alone);
    `checks` gives the (criterion, screen) pairs directly, as a re-run of failures does.
    `report_to` says where the outcome goes when nobody is watching the panel (see
    reports.py).
    `places` tests each web check from each of those places (places.py); `checks` may give a
    place as a third item.
    `pr` links the run to a pull request: {id, host, repo, number, commit}. A baseline run
    (purpose "baseline") repeats another run's failures on the branch its pull request
    merges into; it is not linked to the pull request itself."""
    pr = pr or {}
    if checks:
        screens = screen_sizes.normalise([c[1] for c in checks], viewport)
        checks = [(c[0], c[1] if c[1] in screens else screens[0], *c[2:]) for c in checks]
        checks.sort(key=lambda cs: screens.index(cs[1]))       # screen by screen, stable
    else:
        screens = screen_sizes.normalise(screens, viewport)
        checks = screen_sizes.plan(criteria, screens)
    viewport = screens[0]
    from .places import plan as place_plan
    rows = place_plan(checks, places, screen_sizes.PLACED)
    used = [p for p in dict.fromkeys(r[2] for r in rows) if p]
    # Checks a person does (personchecks.py): kept out of the browser, waiting for them.
    manual: set[str] = set()
    if purpose == "test":
        from .personchecks import manual_criteria
        owner = (ticket.get("assignee") or ticket.get("reporter") or {}).get("accountId")
        manual = await manual_criteria(conn, installation_id, issue_key,
                                       ticket.get("byHand") or [], owner)
    from .criteria import norm_criterion
    by_person = [norm_criterion(r[0]) in manual for r in rows]
    async with conn.transaction():
        run_id = (await (await conn.execute(
            """insert into runs (installation_id, issue_key, issue_id, preview_url, trigger,
                                 triggered_by, steering, viewport, test_account_id,
                                 ticket_summary, ticket_context, host, repository,
                                 pull_request, commit_sha, pull_request_id, purpose,
                                 baseline_of, baseline_branch, preview_trusted, screens,
                                 report_to, preset_id, preset_name, color_scheme, locale,
                                 app_builds, devices, suite_id, impact_id, exploration_id,
                                 explorer, app, places)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s)
               returning id""",
            (installation_id, issue_key, ticket.get("id"), preview, trigger, triggered_by,
             steering, viewport, account_id, ticket.get("summary"), ticket.get("context"),
             pr.get("host"), pr.get("repo"), str(pr["number"]) if pr.get("number") else None,
             commit or pr.get("commit"), pr.get("id"), purpose, baseline_of,
             baseline_branch, preview_trusted, screens,
             json.dumps(report_to) if report_to else None,
             (preset or {}).get("id"), (preset or {}).get("name"),
             (preset or {}).get("colorScheme"), (preset or {}).get("locale"),
             json.dumps(app_builds) if app_builds else None,
             json.dumps(devices) if devices else None, suite_id, impact_id, exploration_id,
             explorer, app, used or None))).fetchone())[0]
        for i, (c, screen, place) in enumerate(rows, 1):
            hand = by_person[i - 1]
            await conn.execute(
                """insert into criterion_results (run_id, position, criterion, screen,
                                                  standing_check_id, place, by_person, status,
                                                  blocker)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (run_id, i, c, screen, (standing or {}).get(c), place, hand,
                 "could_not_verify" if hand else "pending",
                 WAITING_FOR_PERSON if hand else None))
        await conn.execute(
            "insert into run_evidence (run_id, not_tested) values (%s, %s)",
            (run_id, json.dumps([{"what": o, "why": "Listed as out of scope on the work item"}
                                 for o in ticket.get("outOfScope", [])])))
    if rows and all(by_person):
        # Nothing for the browser: every check is a person's. The run is done until they are.
        from .summary import summary_sentence
        await conn.execute(
            """update runs set state = 'finished', started_at = now(), finished_at = now(),
                      summary = %s where id = %s""",
            (summary_sentence([{"status": "could_not_verify", "blocker": WAITING_FOR_PERSON,
                                "observed": None, "screen": r[1]} for r in rows], "finished"),
             run_id))
        if purpose == "test":
            from . import workitems
            workitems.later(installation_id, issue_key)
        return str(run_id)
    try:
        execution = await launcher.launch(str(run_id))
        await conn.execute("update runs set job_execution = %s where id = %s",
                           (execution, run_id))
    except Exception as err:
        log.exception("launch failed")
        await conn.execute(
            """update runs set state = 'error', finished_at = now(), error = %s
               where id = %s""", ("TestNinja could not start a test runner just now. Try again in a minute.", run_id))
    if purpose == "test":
        from . import devpanel, workitems
        workitems.later(installation_id, issue_key)
        devpanel.later(str(run_id))
    return str(run_id)


WAITING_FOR_PERSON = "Waiting for a person to check this by hand"


class RunRef(BaseModel):
    runId: str


@router.post("/forge/jira/runs/get")
async def get_run(body: RunRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        run = await load_run(conn, body.runId, ctx.installation_id)
    if not run:
        raise HTTPException(404, {"error": "Run not found"})
    return {"run": run}


@router.post("/forge/jira/runs/cancel")
async def cancel_run(body: RunRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    return {"run": await cancel(ctx.installation_id, body.runId)}


async def cancel(installation_id: str, run_id: str) -> dict | None:
    """Stop a queued or running run; returns the run as it is now."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """update runs set state = 'cancelled', finished_at = now()
               where id = %s and installation_id = %s and state in ('queued', 'running')
               returning job_execution""", (run_id, installation_id))).fetchone()
        if row:
            await conn.execute(
                """update criterion_results set status = 'not_tested',
                          observed = 'Run cancelled before this was checked'
                   where run_id = %s and status = 'pending'""", (run_id,))
        run = await load_run(conn, run_id, installation_id)
    if row:
        try:
            await launcher.cancel(row[0])
        except Exception:
            log.exception("cancel failed")
        if run:
            from . import devpanel, workitems
            workitems.later(installation_id, run["issueKey"])
            devpanel.later(run_id)
    return run


# ---------------------------------------------------------------- runner routes

def runner_auth(run_id: str, authorization: str = Header(default="")) -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not launcher.check_run_token(run_id, token):
        raise HTTPException(401, {"error": "bad run token"})
    return run_id


@router.get("/runner/runs/{run_id}")
async def runner_inputs(run_id: Annotated[str, Depends(runner_auth)]) -> dict:
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select r.issue_key, r.preview_url, r.steering, r.viewport, r.state,
                      r.installation_id, r.purpose, a.label, a.login_url, a.username, a.notes,
                      a.secret_ciphertext is not null, r.ticket_summary, r.ticket_context,
                      r.preview_trusted, r.color_scheme, r.locale, r.app_builds, r.devices,
                      r.places
               from runs r left join test_accounts a on a.id = r.test_account_id
               where r.id = %s""", (run_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(404, {"error": "run not found"})
        crit = await (await conn.execute(
            "select position, criterion, screen, place, after_position from criterion_results "
            "where run_id = %s and not by_person order by position", (run_id,))).fetchall()
        from .places import runner_places
        places = await runner_places(conn, row[5], row[19])
        ev = await (await conn.execute(
            "select not_tested from run_evidence where run_id = %s", (run_id,))).fetchone()
        # Where the test password may be typed: the team's own addresses, the account's
        # sign-in address, and the preview itself unless anyone could have posted its link.
        from .previews import app_addresses, host_of
        password_hosts = list(await app_addresses(conn, row[5]))
        for url, ok in ((row[8], True), (row[1], row[14] is not False)):
            if ok and host_of(url) and host_of(url) not in password_hosts:
                password_hosts.append(host_of(url))
    from . import builds as app_builds
    from . import guidance
    context = await guidance.for_run(row[5], row[0]) if row[6] == "test" else None
    async with db.pool.connection() as conn:
        apps = await app_builds.run_apps(conn, row[17]) if row[17] else {}
        hosts = await api_hosts(conn, row[5], row[1],
                                [c[1] for c in crit] + [row[2] or "", row[13] or ""])
        suite = None
        if row[6] == "explore":
            from .suites import explore_inputs
            suite = await explore_inputs(conn, run_id)
            hosts = list(dict.fromkeys(hosts + (suite or {}).get("hosts", [])))
        from .pagechecks import runner_checks
        page_checks = await runner_checks(conn, row[5], row[6], row[1])
        exploration = None
        if row[6] == "map":
            from .appmap import explorer_inputs
            exploration = await explorer_inputs(conn, run_id)
        from . import design, platforms
        designs = await design.runner_designs(conn, run_id)
        compare_platforms = await platforms.runner_flag(conn, row[5], row[6])
        ai_check = None
        if row[6] == "ai":
            from .aichecks import runner_plan
            ai_check = await runner_plan(conn, run_id)
    return {"passwordHosts": password_hosts, "apiHosts": hosts, "suite": suite,
            "pageChecks": page_checks, "exploration": exploration, "designs": designs,
            "platformChecks": compare_platforms, "aiCheck": ai_check,
            "runId": run_id, "issueKey": row[0],
            "previewUrl": row[1], "steering": row[2],
            "viewport": row[3], "state": row[4],
            "colorScheme": row[15], "locale": row[16], "guidance": context,
            "criteria": [{"position": p, "text": c, "screen": sc or row[3], "place": pl,
                          "after": af} for p, c, sc, pl, af in crit],
            "places": places,
            "outOfScope": [n["what"] for n in (ev[0] if ev else [])],
            "evidencePrefix": f"{row[5]}/runs/{run_id}", "purpose": row[6],
            "ticketSummary": row[12], "ticketContext": row[13],
            "apps": apps, "devices": row[18] or {},
            "account": {"label": row[7], "loginUrl": row[8], "username": row[9],
                        "notes": row[10], "hasPassword": row[11]} if row[9] else None}


@router.get("/runner/runs/{run_id}/secret")
async def runner_secret(run_id: Annotated[str, Depends(runner_auth)]) -> dict:
    """The test account password for this run only, while the run is active."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select r.installation_id, a.secret_ciphertext from runs r
               join test_accounts a on a.id = r.test_account_id
               where r.id = %s and r.state in ('queued', 'running')""", (run_id,))).fetchone()
    if not row or not row[1]:
        raise HTTPException(404, {"error": "no password for this run"})
    return {"password": unseal(row[0], row[1])}


@router.get("/runner/runs/{run_id}/access")
async def runner_access(run_id: Annotated[str, Depends(runner_auth)],
                        url: str | None = None) -> dict:
    """Headers that get the browser past the preview's protection (a Vercel bypass secret, a
    password, a service token), for this run's preview address, while the run is active.
    With `url`: the headers saved for that address (an API of the team's app), the same rule:
    a saved entry goes only to the addresses it was saved for."""
    from .previews import access_headers
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select installation_id, preview_url from runs
               where id = %s and state in ('queued', 'running')""", (run_id,))).fetchone()
        if not row:
            raise HTTPException(404, {"error": "run not active"})
        target = url if url and url.startswith(("https://", "http://")) else row[1]
        return {"url": target, "headers": await access_headers(conn, row[0], target or "")}


HOST_IN_TEXT = re.compile(r"https?://([a-z0-9.-]+\.[a-z]{2,})", re.I)


async def api_hosts(conn, installation_id: str, preview: str | None,
                    texts: list[str]) -> list[str]:
    """Addresses the tester may call with api_request: the team's own addresses, the preview,
    addresses with saved access, and addresses the team wrote in the criteria or the work
    item (they chose them)."""
    from .previews import access_rows, app_addresses, host_of
    out: list[str] = list(await app_addresses(conn, installation_id))
    for row in await access_rows(conn, installation_id):
        out += [a for a in (row.get("addresses") or []) if isinstance(a, str)]
    if host_of(preview):
        out.append(host_of(preview))
    for text in texts:
        out += [h.lower() for h in HOST_IN_TEXT.findall(text or "")]
    return list(dict.fromkeys(h for h in out if h))[:40]


class RunnerEvent(BaseModel):
    type: Literal["started", "result", "finished", "error", "steps", "live", "explore", "map"]
    position: int | None = None
    status: str | None = None
    expected: str | None = None
    observed: str | None = None
    blocker: str | None = None
    attempts: int | None = None
    startedAt: float | None = None
    judgedAt: float | None = None
    screenshotPath: str | None = None
    steps: list[str] | None = None
    # A phone whose part of the run stopped: mark only what was not judged yet.
    onlyIfPending: bool = False
    error: str | None = None
    model: str | None = None
    usage: dict | None = None
    evidence: dict | None = None
    # A criterion's API calls, checks and saved values.
    api: dict | None = None
    # Live view: a batch of the step log (live.py). Not `steps`, which a result uses for the
    # steps to reproduce it.
    log: list[dict] | None = Field(default=None, max_length=500)
    screen: str | None = Field(default=None, max_length=40)
    url: str | None = Field(default=None, max_length=2000)
    # Exploring for a test suite: one proposal, page or note.
    item: dict | None = None


@router.post("/runner/runs/{run_id}/events")
async def runner_event(event: RunnerEvent,
                       run_id: Annotated[str, Depends(runner_auth)]) -> dict:
    async with db.pool.connection() as conn:
        state = await (await conn.execute("select state from runs where id = %s",
                                          (run_id,))).fetchone()
        if not state:
            raise HTTPException(404, {"error": "run not found"})
        if state[0] == "cancelled":
            return {"cancelled": True}
        if event.type == "steps":
            from .live import save_steps
            await save_steps(conn, run_id, event.log or [])
            return {"ok": True}
        if event.type == "live":
            if event.url and event.url.startswith("https://") and event.screen:
                await conn.execute(
                    """update runs set live = coalesce(live, '{}'::jsonb)
                                              || jsonb_build_object(%s::text, %s::text)
                       where id = %s""", (event.screen, event.url, run_id))
            return {"ok": True}
        if event.type == "explore":
            from .suites import on_explore_item
            await on_explore_item(conn, run_id, event.item or {})
            return {"ok": True}
        if event.type == "map":
            # A screen an explorer reached or a problem it found: on the map at once.
            from .appmap import on_map_event
            try:
                async with conn.transaction():
                    await on_map_event(conn, run_id, event.item or {})
            except Exception as err:  # one bad report must not stop the explorer
                log.warning("map event of %s not kept: %s", run_id, err)
            return {"ok": True}
        if event.type == "started":
            await conn.execute(
                """update runs set state = 'running', started_at = now(), model = %s
                   where id = %s and state = 'queued'""", (event.model, run_id))
        elif event.type == "result":
            await conn.execute(
                """update criterion_results set status = %s, expected = %s, observed = %s,
                          blocker = %s, attempts = coalesce(%s, attempts + 1),
                          started_at_s = %s, judged_at_s = %s,
                          screenshot_path = coalesce(%s, screenshot_path),
                          steps = coalesce(%s, steps), api = coalesce(%s, api)
                   where run_id = %s and position = %s
                     and (not %s or status = 'pending')""",
                (event.status, event.expected, event.observed, event.blocker, event.attempts,
                 event.startedAt, event.judgedAt, event.screenshotPath,
                 json.dumps(event.steps[:12]) if event.steps else None,
                 json.dumps(event.api) if event.api else None, run_id, event.position,
                 event.onlyIfPending))
        elif event.type in ("finished", "error"):
            u = event.usage or {}
            async with conn.transaction():
                if event.type == "finished":
                    # AI checks: each rule's result from how often it held (aichecks.py).
                    from .aichecks import finish_rules
                    await finish_rules(conn, run_id)
                    await conn.execute(
                        """update criterion_results set status = 'could_not_verify',
                                  blocker = 'The agent did not reach this criterion before its '
                                            'step limit'
                           where run_id = %s and status = 'pending'""", (run_id,))
                else:
                    await conn.execute(
                        """update criterion_results set status = 'not_tested',
                                  observed = 'The run stopped before this was checked'
                           where run_id = %s and status = 'pending'""", (run_id,))
                ev = event.evidence or {}
                if ev:
                    await conn.execute(
                        """update run_evidence set recording_path = %s, recording_seconds = %s,
                                  contact_sheet_path = %s, console_errors = %s,
                                  failed_requests = %s,
                                  not_tested = not_tested || %s::jsonb,
                                  actions = %s, agent_notes = %s, next_notes = %s
                           where run_id = %s""",
                        (ev.get("recordingPath"), ev.get("recordingSeconds"),
                         ev.get("contactSheetPath"), json.dumps(ev.get("consoleErrors") or []),
                         json.dumps(ev.get("failedRequests") or []),
                         json.dumps(ev.get("notTested") or []),
                         json.dumps(ev.get("actions") or []), ev.get("agentNotes"),
                         json.dumps([str(n)[:400] for n in (ev.get("nextNotes") or [])][:6]),
                         run_id))
                    await conn.execute(
                        """update run_evidence set device_recordings = %s, side_by_side_path = %s,
                                  app_problems = %s, device_labels = %s
                           where run_id = %s""",
                        (json.dumps(ev.get("deviceRecordings") or []), ev.get("sideBySidePath"),
                         json.dumps(ev.get("appProblems") or []),
                         json.dumps(ev.get("devices")) if ev.get("devices") else None, run_id))
                    await conn.execute(
                        """update run_evidence set network = %s, console_log = %s, vitals = %s,
                                  browser_recordings = %s
                           where run_id = %s""",
                        (json.dumps((ev.get("network") or [])[-1200:]),
                         json.dumps((ev.get("console") or [])[-400:]),
                         json.dumps((ev.get("vitals") or [])[-60:]),
                         json.dumps(ev.get("browserRecordings") or []), run_id))
                    if ev.get("places"):
                        await conn.execute("update run_evidence set places = %s where run_id = %s",
                                           (json.dumps(ev["places"]), run_id))
                    if ev.get("pages"):
                        from .pagechecks import save_pages
                        await save_pages(conn, run_id, ev["pages"])
                    if ev.get("coverage"):
                        from .coverage import save_run_pages
                        try:
                            async with conn.transaction():
                                await save_run_pages(conn, run_id, ev["coverage"])
                        except Exception as err:  # the run's results stand without its map
                            log.warning("coverage of %s not kept: %s", run_id, err)
                    # Pictures of the screens checks were judged on, the same check on two
                    # platforms side by side, and designs against the built screens.
                    from . import design, platforms
                    from . import reviews
                    for name, save in (("captures", platforms.save_captures),
                                       ("platforms", platforms.save_checks),
                                       ("designs", design.save_checks),
                                       ("reviews", reviews.save_reviews)):
                        if ev.get(name):
                            try:
                                async with conn.transaction():
                                    await save(conn, run_id, ev[name])
                            except Exception as err:  # the results stand without them
                                log.warning("%s of %s not kept: %s", name, run_id, err)
                    for position, path in (ev.get("clips") or {}).items():
                        await conn.execute(
                            """update criterion_results set clip_path = %s
                               where run_id = %s and position = %s""",
                            (path, run_id, int(position)))
                rows = await (await conn.execute(
                    """select status, observed, blocker, screen from criterion_results
                       where run_id = %s""", (run_id,))).fetchall()
                results = [{"status": s, "observed": o, "blocker": b, "screen": sc}
                           for s, o, b, sc in rows]
                final_state = "finished" if event.type == "finished" else "error"
                await conn.execute(
                    """update runs set state = %s, finished_at = now(), error = %s,
                              summary = %s, model_calls = %s, tokens_in = %s, tokens_out = %s,
                              cost_usd = %s, browser_actions = %s
                       where id = %s""",
                    (final_state, event.error, summary_sentence(results, final_state),
                     u.get("modelCalls", 0), u.get("tokensIn", 0), u.get("tokensOut", 0),
                     u.get("costUsd", 0), u.get("browserActions", 0), run_id))
                await record_login_check(conn, run_id)
                await conn.execute("update runs set live = null where id = %s", (run_id,))
                await conn.execute("delete from run_frames where run_id = %s", (run_id,))
    if event.type in ("started", "finished", "error"):
        from . import workitems
        async with db.pool.connection() as conn:
            row = await (await conn.execute(
                "select installation_id, issue_key, purpose from runs where id = %s",
                (run_id,))).fetchone()
        if row and row[2] == "test":
            workitems.later(row[0], row[1])
            from . import devpanel
            devpanel.later(run_id)
    if event.type in ("finished", "error"):
        from . import reports, suites
        from .pullrequests import in_background, on_run_finished
        in_background(on_run_finished(run_id))
        in_background(reports.on_run_finished(run_id))
        in_background(analyse_then_follow_up(run_id))
        in_background(suites.on_run_finished(run_id))
        from . import notify
        in_background(notify.run_finished(run_id))
        from . import aichecks
        in_background(aichecks.after_test_run(run_id))
        from . import customers, questions
        in_background(questions.after_run(run_id))
        in_background(customers.after_run(run_id))
        from . import appmap, coverage
        in_background(coverage.on_run_finished(run_id))
        in_background(appmap.on_run_finished(run_id))
        in_background(appmap.explore_pull_request(run_id))
    return {"ok": True}


async def analyse_then_follow_up(run_id: str) -> None:
    """Work out why checks failed (analysis.py), then the follow-ups that show it: report pages
    in Confluence, comments on bugs."""
    from . import analysis, followups
    await analysis.on_run_finished(run_id)
    await followups.on_run_finished(run_id)


@router.post("/runner/runs/{run_id}/frame/{screen}")
async def runner_frame(screen: str, request: Request,
                       run_id: Annotated[str, Depends(runner_auth)]) -> dict:
    """The newest picture of a phone's screen while the run goes (the live view)."""
    data = await request.body()
    if not data or len(data) > 600_000 or not data.startswith(b"\xff\xd8"):
        raise HTTPException(400, {"error": "a JPEG under 600 KB"})
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into run_frames (run_id, screen, jpeg, at)
               select %s, %s, %s, now() where exists
                 (select 1 from runs where id = %s and state in ('queued', 'running'))
               on conflict (run_id, screen) do update set jpeg = excluded.jpeg, at = now()""",
            (run_id, screen[:40], data, run_id))
    return {"ok": True}
