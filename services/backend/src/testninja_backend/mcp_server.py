"""TestNinja for other agents: an MCP server (Streamable HTTP, JSON responses, no sessions).

A coding agent connects with a key made in TestNinja settings (Agent tab) and can then test a
work item, wait for the result and read the failures: what was expected, what the tester saw,
the screenshot and the moment in the recording, console errors and failed requests. It fixes
the code, pushes, and asks again; the pull request's new preview is what gets tested.

    claude mcp add --transport http testninja https://<backend>/mcp \\
        --header "Authorization: Bearer tnk_..."

Tools: list_criteria, run_tests, get_results, get_failures.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from . import db, reports
from .asks import Ask
from .runs import CannotStart, StartRunRequest, begin_run, load_run, site_ticket
from .screens import ORDER

log = logging.getLogger("testninja.mcp")
router = APIRouter()

SERVER = {"name": "testninja", "title": "TestNinja", "version": "0.17.0"}
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_WAIT_S = 50
KEY_PREFIX = "tnk_"

INSTRUCTIONS = (
    "TestNinja tests a Jira work item's acceptance criteria in a real browser on the preview "
    "of its pull request, and reports each criterion as passed, failed or could not verify, "
    "with what was expected and what was seen. Typical loop: list_criteria; get_failures for "
    "what broke; fix and push to the work item's pull request; get_results with the commit you "
    "pushed and wait_seconds (TestNinja tests every new commit on its own once its preview is "
    "ready; run_tests with the commit starts one sooner or asks for specific criteria, screens "
    "or instructions); repeat until everything passes.")

SCREEN_SCHEMA = {"type": "array", "items": {"type": "string",
                                            "enum": ["desktop", "tablet", "phone", "firefox",
                                                     "edge", "safari", "android", "ios"]},
                 "description": "Where to test, in one run. desktop, tablet and phone test the "
                                "preview in Chrome at that size; firefox and edge test it in "
                                "desktop Firefox or Microsoft Edge; safari opens it in Safari on "
                                "a cloud iPhone; android and ios install the app build on a "
                                "cloud Android emulator or iPhone simulator. Default: desktop, "
                                "or the phones when the work item has app builds and no "
                                "preview."}
TOOLS = [
    {"name": "list_criteria", "title": "List acceptance criteria",
     "description": "The work item's acceptance criteria, numbered, and the preview and pull "
                    "request TestNinja would test.",
     "inputSchema": {"type": "object", "required": ["issue_key"], "properties": {
         "issue_key": {"type": "string", "description": "Jira work item key, e.g. KAN-3"}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "run_tests", "title": "Run TestNinja",
     "description": "Start testing a work item's acceptance criteria on the preview of its open "
                    "pull request (or a preview address you give). Returns the run id. A run "
                    "takes one to five minutes; use get_results with wait_seconds to wait.",
     "inputSchema": {"type": "object", "required": ["issue_key"], "properties": {
         "issue_key": {"type": "string", "description": "Jira work item key, e.g. KAN-3"},
         "criteria": {"type": "array", "items": {"type": "integer", "minimum": 1},
                      "description": "Test only these criteria (numbers from list_criteria)."},
         "only_failed": {"type": "boolean",
                         "description": "Re-test only what failed or could not be verified "
                                        "in the latest run."},
         "screens": SCREEN_SCHEMA,
         "places": {"type": "array", "items": {"type": "string"}, "maxItems": 6,
                    "description": "Test the web screens from these countries (each with its "
                                   "language and time zone), e.g. [\"Germany\", \"Japan\"] "
                                   "or ids such as \"de\"."},
         "instructions": {"type": "string",
                          "description": "Extra instructions for the tester, e.g. what you "
                                         "changed and what to look at closely."},
         "preview_url": {"type": "string",
                         "description": "Test this address instead of the pull request's "
                                        "preview."},
         "commit": {"type": "string",
                    "description": "The commit you just pushed. TestNinja tests only that "
                                   "commit's preview: if the pull request's preview still runs "
                                   "an older commit, nothing starts, and TestNinja tests yours "
                                   "on its own once its preview is ready (wait for it with "
                                   "get_results and the same commit)."},
         "wait_seconds": {"type": "integer", "minimum": 0, "maximum": MAX_WAIT_S,
                          "description": "Wait up to this long for the run to finish."}}}},
    {"name": "get_results", "title": "Get TestNinja results",
     "description": "The latest run's results for a work item (or one run by id): state, "
                    "summary and every criterion's result. Can wait for a running run.",
     "inputSchema": {"type": "object", "properties": {
         "issue_key": {"type": "string"}, "run_id": {"type": "string"},
         "commit": {"type": "string", "description": "The latest run on this commit (a "
                                                     "prefix is enough)."},
         "wait_seconds": {"type": "integer", "minimum": 0, "maximum": MAX_WAIT_S}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "get_failures", "title": "Get TestNinja failures",
     "description": "Everything needed to fix what failed in the latest run (or one run): per "
                    "failed criterion the expected and observed behaviour, TestNinja's root cause "
                    "analysis (category, the key error, the likely place in the diff, a suggested "
                    "fix), a screenshot link and the moment in the recording; console errors and "
                    "failed network requests; accessibility issues this change brings in (WCAG, "
                    "elements, how to fix); and visual changes the work item does not explain.",
     "inputSchema": {"type": "object", "properties": {
         "issue_key": {"type": "string"}, "run_id": {"type": "string"},
         "commit": {"type": "string"}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "list_suites", "title": "List test suites",
     "description": "The team's test suites (lasting tests for a feature, flow or API), with "
                    "how many tests each keeps and how its latest run went.",
     "inputSchema": {"type": "object", "properties": {
         "project": {"type": "string", "description": "Only this Jira project's suites."}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "run_suite", "title": "Run a test suite",
     "description": "Run a suite's kept tests on an address (default: the suite's own, usually "
                    "staging), optionally only some groups. Can wait for the results.",
     "inputSchema": {"type": "object", "required": ["suite"], "properties": {
         "suite": {"type": "string", "description": "The suite's name or id."},
         "address": {"type": "string", "description": "The app address to run on, e.g. your "
                                                      "branch's preview."},
         "groups": {"type": "array", "items": {"type": "string"},
                    "description": "Only these groups, e.g. [\"Checkout\"]."},
         "wait_seconds": {"type": "integer", "minimum": 0, "maximum": MAX_WAIT_S}}}},
    {"name": "get_suite_results", "title": "Get a test suite's results",
     "description": "A suite's latest run: summary and each failed test with what was seen.",
     "inputSchema": {"type": "object", "required": ["suite"], "properties": {
         "suite": {"type": "string"}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "get_coverage", "title": "Get test coverage gaps",
     "description": "Where the team's tests go in the app and where they never go (TestNinja's "
                    "coverage map, from every run's own steps): each screen's share of "
                    "interactions tested, and the gaps worth covering first (controls never "
                    "used, fields never sent empty, boxes never turned off, screens no test "
                    "opens). Give `paths` (screens your change touches, e.g. /settings/billing) "
                    "to see only those screens and their gaps.",
     "inputSchema": {"type": "object", "properties": {
         "repository": {"type": "string", "description": "workspace/repo or owner/repo; "
                                                         "default: the most recently tested."},
         "paths": {"type": "array", "items": {"type": "string"}},
         "days": {"type": "integer", "minimum": 1, "maximum": 365}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "explore_app", "title": "Explore the app",
     "description": "Send TestNinja's explorer agents into the app: they use it in a real "
                    "browser to map every screen (with a picture), how screens connect, and the "
                    "problems a user would hit (errors, failed requests, broken links, "
                    "accessibility, things that do nothing). Results land on TestNinja's app map "
                    "in Jira and come back from get_app_problems. Give `focus` to send them to "
                    "the screens your change touches.",
     "inputSchema": {"type": "object", "properties": {
         "address": {"type": "string", "description": "The app's address, e.g. a preview "
                                                      "or staging URL (default: the latest "
                                                      "one TestNinja knows)."},
         "repository": {"type": "string", "description": "workspace/repo or owner/repo, "
                                                         "to pick the app."},
         "focus": {"type": "string", "description": "Areas to explore, one per line."},
         "explorers": {"type": "integer", "minimum": 1, "maximum": 3},
         "minutes": {"type": "integer", "enum": [5, 10, 15]}}}},
    {"name": "get_app_problems", "title": "Get problems explorers found",
     "description": "The open problems TestNinja's explorers found in the app, most serious "
                    "first: each with its screen, what was seen, the request or console error, "
                    "and how to get there. Also says whether an exploration is still running.",
     "inputSchema": {"type": "object", "properties": {
         "repository": {"type": "string"},
         "paths": {"type": "array", "items": {"type": "string"},
                   "description": "Only these screens, e.g. /settings/billing."}}},
     "annotations": {"readOnlyHint": True}},
]


# ---------------------------------------------------------------- keys

def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def new_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(30)



def mcp_places(values) -> list[str] | None:
    """Places an agent named: ids ("de") or countries and cities ("Germany", "Doha")."""
    from .places import BUILTIN, from_text
    out = []
    for v in values or []:
        v = str(v).strip()
        if v.lower() in BUILTIN or v.startswith("c:"):
            out.append(v.lower() if v.lower() in BUILTIN else v)
        else:
            out += from_text(f"from {v}")
    return list(dict.fromkeys(out))[:6] or None

async def key_installation(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    scheme, _, key = auth.partition(" ")
    key = key.strip() if scheme.lower() == "bearer" else ""
    key = key or request.headers.get("x-testninja-key", "").strip()
    if not key.startswith(KEY_PREFIX):
        return None
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """update agent_keys set last_used_at = now()
               where key_hash = %s and revoked_at is null
               returning installation_id""", (hash_key(key),))).fetchone()
    return row[0] if row else None


# ---------------------------------------------------------------- protocol

@router.get("/mcp")
async def mcp_get() -> Response:
    return Response(status_code=405, headers={"Allow": "POST"})


@router.post("/mcp")
async def mcp_post(request: Request) -> Response:
    installation = await key_installation(request)
    if not installation:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {
            "code": -32001, "message": "A TestNinja key is required: create one in Jira > "
                                       "Settings > Apps > TestNinja > Agent and send it as "
                                       "'Authorization: Bearer <key>'."}}, status_code=401)
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32700, "message": "Parse error"}}, 400)
    batch = body if isinstance(body, list) else [body]
    answers = [a for a in [await handle(installation, m) for m in batch] if a is not None]
    if not answers:
        return Response(status_code=202)
    return JSONResponse(answers if isinstance(body, list) else answers[0])


async def handle(installation: str, msg: dict) -> dict | None:
    rpc_id, method = msg.get("id"), msg.get("method")
    if rpc_id is None:                       # a notification, such as notifications/initialized
        return None
    params = msg.get("params") or {}
    try:
        if method == "initialize":
            asked = params.get("protocolVersion")
            result = {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[1],
                      "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": SERVER, "instructions": INSTRUCTIONS}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            result = await call_tool(installation, params.get("name"),
                                     params.get("arguments") or {})
        else:
            return {"jsonrpc": "2.0", "id": rpc_id,
                    "error": {"code": -32601, "message": f"Unknown method {method}"}}
    except Exception as err:
        log.exception("mcp %s failed", method)
        return {"jsonrpc": "2.0", "id": rpc_id,
                "error": {"code": -32603, "message": "TestNinja could not do that just now. "
                                                     "Try again in a moment."}}
    return {"jsonrpc": "2.0", "id": rpc_id, "result": result}


def tool_result(text: str, data: Any = None, error: bool = False) -> dict:
    out: dict = {"content": [{"type": "text", "text": text}], "isError": error}
    if data is not None:
        out["structuredContent"] = data
    return out


async def call_tool(installation: str, name: str | None, args: dict) -> dict:
    try:
        if name == "list_criteria":
            return await list_criteria(installation, args)
        if name == "run_tests":
            return await run_tests(installation, args)
        if name == "get_results":
            return await get_results(installation, args)
        if name == "get_failures":
            return await get_failures(installation, args)
        if name in ("list_suites", "run_suite", "get_suite_results"):
            return await suite_tool(installation, name, args)
        if name == "get_coverage":
            return await coverage_tool(installation, args)
        if name == "explore_app":
            return await explore_tool(installation, args)
        if name == "get_app_problems":
            return await problems_tool(installation, args)
    except CannotStart as err:
        return tool_result(str(err), error=True)
    return tool_result(f"Unknown tool {name}", error=True)


async def suite_tool(installation: str, name: str, args: dict) -> dict:
    from . import suites
    if name == "list_suites":
        found = await suites.suites_for(installation, args.get("project"))
        if not found:
            return tool_result("No test suites yet. Create one on the TestNinja page in Jira.")
        lines = [f"- {s['name']} ({s['counts']['active']} tests kept, "
                 f"{s['counts']['passed']} passing, {s['counts']['failed']} failing)"
                 for s in found]
        return tool_result("\n".join(lines), {"suites": [{"id": s["id"], "name": s["name"],
                                                          "counts": s["counts"]}
                                                         for s in found]})
    suite = await suites.find_suite(installation, str(args.get("suite") or ""))
    if not suite:
        return tool_result(f"No test suite called \"{args.get('suite')}\".", error=True)
    if name == "run_suite":
        try:
            run_id = await suites.start_suite_run(
                installation, str(suite["id"]), triggered_by=None, trigger="mcp",
                target_url=args.get("address"), groups=args.get("groups"))
        except suites.CannotRun as err:
            return tool_result(str(err), error=True)
        wait = min(int(args.get("wait_seconds") or 0), MAX_WAIT_S)
        if wait:
            return await get_results(installation, {"run_id": run_id, "wait_seconds": wait})
        return tool_result(f"Started run {run_id} of the suite \"{suite['name']}\".",
                           {"run_id": run_id})
    text, data = await suites.results_text(installation, suite)
    return tool_result(text, data)


async def coverage_tool(installation: str, args: dict) -> dict:
    from . import coverage
    days = max(1, min(365, int(args.get("days") or 30)))
    repo = str(args.get("repository") or "").strip().lower()
    async with db.pool.connection() as conn:
        apps = await coverage.list_apps(conn, installation)
    app = next((a["id"] for a in apps if repo and a["id"].endswith(f":{repo}")), None)
    data = await coverage.build_map(installation, app, days)
    if not data["app"]:
        return tool_result("No coverage map yet: TestNinja has not tested this app.")
    wanted = {coverage.screen_path(p) or p for p in args.get("paths") or []}
    screens = [s for s in data["screens"] if not wanted or s["path"] in wanted]
    gaps = [g for g in data["gaps"] if not wanted or g["path"] in wanted][:25]
    sm = data["summary"]
    label, _ = coverage.app_label(data["app"])
    lines = [f"{label}, last {days} days: up to {sm['pct']}% of interactions tested on "
             f"{sm['reached']} of {sm['known']} screens; {sm['gaps']} gaps."
             if sm["pct"] is not None else f"{label}: no tested screens in the last {days} days."]
    for s in screens[:40]:
        figure = "not opened by any test" if s["state"] == "unvisited" else f"{s['pct']}%"
        lines.append(f"- {s['path']}{' (' + s['title'] + ')' if s.get('title') else ''}: {figure}")
    if gaps:
        lines += ["", "Gaps, most important first:"]
        lines += [f"- {coverage.where(g['path'])}: {g['name']}: {'; '.join(g['missing'])}"
                  + (f" ({', '.join(g['reasons'])})" if g["reasons"] else "") for g in gaps]
    if wanted and not screens:
        lines.append("None of those screens has been opened by a TestNinja run yet.")
    return tool_result("\n".join(lines), {
        "app": data["app"], "summary": sm,
        "screens": [{k: s.get(k) for k in ("path", "title", "state", "pct", "done", "need")}
                    for s in screens[:60]],
        "gaps": [{k: g.get(k) for k in ("path", "name", "role", "state", "missing", "reasons",
                                        "high")} for g in gaps]})


async def _app_for(installation: str, repository: str | None) -> str | None:
    from . import coverage
    repo = str(repository or "").strip().lower()
    async with db.pool.connection() as conn:
        apps = await coverage.list_apps(conn, installation)
    if repo:
        return next((a["id"] for a in apps if a["id"].endswith(f":{repo}")), None)
    return apps[0]["id"] if apps else None


async def explore_tool(installation: str, args: dict) -> dict:
    from .appmap import CannotExplore, ExploreIn, start_exploration
    app = await _app_for(installation, args.get("repository"))
    address = str(args.get("address") or "").strip() or None
    if not app and not address:
        return tool_result("Give the app's address: TestNinja has not seen this app yet.",
                           error=True)
    try:
        body = ExploreIn(app=app if not address else None, address=address,
                         explorers=max(1, min(3, int(args.get("explorers") or 2))),
                         minutes=int(args.get("minutes") or 10) if int(args.get("minutes") or 10)
                         in (5, 10, 15) else 10,
                         focus=(str(args.get("focus") or "").strip() or None))
        e = await start_exploration(installation, body, trigger="agent")
    except CannotExplore as err:
        return tool_result(str(err), error=True)
    except ValueError as err:
        return tool_result(f"Those settings do not work: {err}", error=True)
    return tool_result(
        f"Exploring {e['appLabel']} with {len(e['explorers'])} explorer"
        f"{'s' if len(e['explorers']) != 1 else ''} for up to {e['minutes']} minutes. Call "
        "get_app_problems in a few minutes for what they find.",
        {"explorationId": e["id"], "app": e["app"], "explorers": len(e["explorers"])})


async def problems_tool(installation: str, args: dict) -> dict:
    from .appmap import _rows, problem_prompt, recent_explorations
    from .coverage import screen_path
    app = await _app_for(installation, args.get("repository"))
    if not app:
        return tool_result("TestNinja has no map of this app yet: call explore_app first.")
    wanted = [screen_path(p) or p for p in args.get("paths") or []]
    async with db.pool.connection() as conn:
        rows = await _rows(conn, """select * from map_problems where installation_id = %s
                                    and app = %s and state = 'open'
                                    and (%s::text[] is null or path = any(%s))
                                    order by array_position(array['high','medium','low'], severity),
                                             last_seen_at desc limit 25""",
                           (installation, app, wanted or None, wanted or None))
    running = next((e for e in await recent_explorations(installation, app, 1)
                    if e["state"] == "running"), None)
    head = ("An exploration is still running; more may come. " if running else "")
    if not rows:
        return tool_result(head + "No open problems on the map.", {"problems": [],
                                                                   "running": bool(running)})
    lines = [head + f"{len(rows)} open problem{'s' if len(rows) != 1 else ''}, most serious first:"]
    for r in rows:
        lines += ["", f"[{r['severity']}] {problem_prompt(r, app)}"]
    return tool_result("\n".join(lines), {
        "running": bool(running),
        "problems": [{"path": r["path"], "kind": r["kind"], "severity": r["severity"],
                      "title": r["title"], "detail": r["detail"], "seen": r["seen"]}
                     for r in rows]})


# ---------------------------------------------------------------- tools

def _key(args: dict) -> str:
    key = str(args.get("issue_key") or "").strip().upper()
    if not key:
        raise CannotStart("issue_key is required, e.g. KAN-3.")
    return key


async def list_criteria(installation: str, args: dict) -> dict:
    key = _key(args)
    ticket = await site_ticket(installation, key)
    async with db.pool.connection() as conn:
        pr = await (await conn.execute(
            """select host, repo_full_name, pr_number, head_commit, preview_url, title
               from pull_requests where jira_installation = %s and issue_key = %s
                 and state = 'open' order by updated_at desc limit 1""",
            (installation, key))).fetchone()
    lines = [f"{key}: {ticket.get('summary')}", "", "Acceptance criteria:"]
    lines += [f"{i}. {c}" for i, c in enumerate(ticket["criteria"], 1)] or ["(none found)"]
    data = {"issueKey": key, "summary": ticket.get("summary"),
            "criteria": [{"number": i, "text": c} for i, c in enumerate(ticket["criteria"], 1)],
            "pullRequest": None, "previewUrl": ticket.get("previewUrl")}
    if pr:
        data["pullRequest"] = {"host": pr[0], "repository": pr[1], "number": pr[2],
                               "commit": pr[3], "previewUrl": pr[4], "title": pr[5]}
        lines += ["", f"Open pull request: #{pr[2]} in {pr[1]} ({pr[5]}), commit "
                      f"{(pr[3] or '')[:7]}; preview: {pr[4] or 'not ready yet'}"]
    elif ticket.get("previewUrl"):
        lines += ["", f"Preview from the description: {ticket['previewUrl']}"]
    # A mobile app: the builds the phones would install.
    from . import builds as app_builds
    async with db.pool.connection() as conn:
        have = await app_builds.for_issue(conn, installation, key)
    if have:
        data["appBuilds"] = {p: app_builds.present(b) for p, b in have.items()}
        lines += ["", "App builds (tested on cloud phones with screens android / ios):"]
        lines += [f"- {'Android' if p == 'android' else 'iPhone'}: "
                  f"{app_builds.build_name(app_builds.summary(b))}"
                  + (f", commit {b['commit_sha'][:7]}" if b.get("commit_sha") else "")
                  for p, b in sorted(have.items())]
    else:
        lines += ["", "No open pull request with a preview, and no preview in the description."]
    return tool_result("\n".join(lines), data)


async def run_tests(installation: str, args: dict) -> dict:
    key = _key(args)
    commit = _commit(args)
    if commit and not args.get("preview_url"):
        waiting = await preview_not_ready(installation, key, commit)
        if waiting:
            return tool_result(waiting, {"issueKey": key, "state": "waiting_for_preview",
                                         "commit": commit})
    ticket = await site_ticket(installation, key)
    screens = [s for s in args.get("screens") or [] if s in ORDER]
    ask = Ask(numbers=[int(n) for n in args.get("criteria") or []], screens=screens)
    body = StartRunRequest(
        issueKey=key, mode="rerun_failed" if args.get("only_failed") else "run",
        previewUrl=(args.get("preview_url") or None),
        steering=(str(args.get("instructions") or "").strip()[:2000] or None),
        screens=screens or None, places=mcp_places(args.get("places")))
    run, already = await begin_run(installation, ticket, body, triggered_by=None,
                                   trigger="mcp", numbers=ask.numbers or None)
    wait = min(int(args.get("wait_seconds") or 0), MAX_WAIT_S)
    if wait:
        run = await wait_for_run(installation, run["id"], wait) or run
    from .jira_agent import describe_start
    head = (f"A run is already going on {key}; this is that run." if already
            else describe_start(run).replace(" I will post the results on the work item in a "
                                             "few minutes.", ""))
    text = f"{head}\nRun id: {run['id']}\n\n{results_text(run)}"
    if run["state"] in ("queued", "running"):
        text += "\n\nCall get_results with this run id and wait_seconds to wait for the end."
    return tool_result(text, compact(run))


async def get_results(installation: str, args: dict) -> dict:
    wait = min(int(args.get("wait_seconds") or 0), MAX_WAIT_S)
    loop = asyncio.get_running_loop()
    end = loop.time() + wait
    while True:                     # a run on a commit may only start once its preview is up
        try:
            run = await find_run(installation, args)
            break
        except CannotStart:
            if not _commit(args) or loop.time() >= end:
                raise
            await asyncio.sleep(4)
    left = int(end - loop.time())
    if left > 0 and run["state"] in ("queued", "running"):
        run = await wait_for_run(installation, run["id"], left) or run
    text = results_text(run)
    if run["state"] in ("queued", "running"):
        text += "\n\nStill running; call get_results again with wait_seconds."
    elif any(r["status"] in ("failed", "could_not_verify") for r in run["results"]):
        text += "\n\nCall get_failures for the details of what failed."
    return tool_result(text, compact(run))


async def get_failures(installation: str, args: dict) -> dict:
    from .media import watch_url
    run = await find_run(installation, args, with_links=True)
    problems = [r for r in run["results"] if r["status"] in ("failed", "could_not_verify")]
    ev = run.get("evidence") or {}
    lines = [f"{run['issueKey']}, run {run['id']} ({run['state']}): {run['summary']}"]
    tested = reports.tested_line(run)
    if tested:
        from .builds import where_tested
        lines.append(f"Tested {tested}; on {where_tested(run['previewUrl'], run.get('builds'))}.")
    if run["state"] in ("queued", "running"):
        lines.append("The run is still going; these are the failures so far.")
    if not problems:
        lines.append("Nothing failed.")
    has_video = bool(ev.get("recordingSeconds"))
    items = []
    for r in problems:
        name = reports.check_name(r, run)
        lines += ["", f"Criterion {r['position']}: {name}",
                  f"  Result: {reports.LABEL[r['status']]}"]
        if r["status"] == "could_not_verify":
            lines.append(f"  Blocker: {reports.plain(r.get('blocker') or r.get('observed'), 600)}")
        if r.get("expected"):
            lines.append(f"  Expected: {reports.plain(r['expected'], 800)}")
        if r.get("observed") and r["status"] == "failed":
            lines.append(f"  Observed: {reports.plain(r['observed'], 1200)}")
        if r.get("mainStatus") == "failed":
            lines.append("  This also fails on the branch the pull request merges into.")
        a = r.get("analysis")
        if a:
            lines.append(f"  Likely cause ({a.get('categoryLabel')}, {a.get('confidence')} "
                         f"confidence): {reports.plain(a.get('explanation'), 700)}")
            if a.get("headline"):
                lines.append(f"  Key error: {reports.plain(a['headline'], 300)}")
            code = a.get("code") or {}
            focus = next((x for x in code.get("lines") or [] if x.get("focus")), {})
            if code.get("file"):
                lines.append(f"  Likely place: {code['file']}"
                             + (f":{focus['n']}" if focus.get("n") else "")
                             + (f" ({code['why']})" if code.get("why") else ""))
            if a.get("fix"):
                lines.append(f"  Suggested fix: {reports.plain(a['fix'], 400)}")
        if r.get("screenshotUrl"):
            lines.append(f"  Screenshot: {r['screenshotUrl']}")
        if has_video:
            lines.append(f"  Recording of this step: {watch_url(run['id'], r['position'])}")
        items.append({"number": r["position"], "criterion": r["criterion"],
                      "screen": r.get("screen"), "status": r["status"],
                      "expected": r.get("expected"), "observed": r.get("observed"),
                      "blocker": r.get("blocker"), "alsoFailsOnMain": r.get("mainStatus") == "failed",
                      "screenshotUrl": r.get("screenshotUrl"), "analysis": r.get("analysis")})
    # Accessibility issues this change brings in, and visual changes nobody asked for.
    pages = (run.get("pageChecks") or {}).get("pages") or []
    a11y_new = [(p, x) for p in pages for x in ((p.get("a11y") or {}).get("rules") or [])
                if x.get("newElements")]
    if a11y_new:
        lines += ["", "Accessibility issues this change brings in:"]
        for p, x in a11y_new[:10]:
            lines.append(f"  - {x['impact']}: {x.get('help')} (WCAG {', '.join(x.get('wcag') or []) or '-'}) "
                         f"on {p['url']}")
            for n in [n for n in x.get("nodes") or [] if n.get("new")][:3]:
                lines.append(f"      {n.get('target')}: {reports.plain(n.get('html'), 200)}")
                if n.get("summary"):
                    lines.append(f"      {reports.plain(n['summary'], 300)}")
    unexplained = [(p, c) for p in pages if (p.get("visual") or {}).get("state") == "changed"
                   and (p.get("review") or {}).get("decision") != "accepted"
                   for c in (p.get("triage") or {}).get("changes") or [] if not c.get("expected")]
    if unexplained:
        lines += ["", "Visual changes the work item does not explain:"]
        lines += [f"  - {p['path']} ({p['screen']}): {c.get('what')}" for p, c in unexplained[:8]]
    console = ev.get("consoleErrors") or []
    requests = ev.get("failedRequests") or []
    if console:
        lines += ["", "Console errors during the run:"]
        lines += [f"  - {e.get('text', '')[:300]}" for e in console[:15]]
    if requests:
        lines += ["", "Failed network requests during the run:"]
        lines += [f"  - {q.get('method')} {q.get('url', '')[:200]} -> {q.get('status')}"
                  for q in requests[:15]]
    return tool_result("\n".join(lines), {
        "runId": run["id"], "issueKey": run["issueKey"], "state": run["state"],
        "summary": run["summary"], "commit": run.get("commit"), "previewUrl": run["previewUrl"],
        "failures": items, "consoleErrors": console[:30], "failedRequests": requests[:30],
        "accessibilityNew": [{"page": p["url"], "rule": x["id"], "impact": x["impact"],
                              "help": x.get("help"), "wcag": x.get("wcag"),
                              "elements": [n for n in x.get("nodes") or [] if n.get("new")]}
                             for p, x in a11y_new[:10]],
        "visualUnexplained": [{"page": p["url"], "screen": p["screen"], "what": c.get("what")}
                              for p, c in unexplained[:8]]})


# ---------------------------------------------------------------- helpers

def _commit(args: dict) -> str | None:
    commit = str(args.get("commit") or "").strip().lower()
    return commit if len(commit) >= 7 else None


async def preview_not_ready(installation: str, key: str, commit: str) -> str | None:
    """Why the pull request's preview cannot be tested as `commit` yet; None when it can."""
    async with db.pool.connection() as conn:
        pr = await (await conn.execute(
            """select pr_number, head_commit, preview_url from pull_requests
               where jira_installation = %s and issue_key = %s and state = 'open'
               order by updated_at desc limit 1""", (installation, key))).fetchone()
    if not pr:
        return None
    number, head, preview = pr
    if not (head or "").lower().startswith(commit) and not commit.startswith((head or "-").lower()):
        return (f"Pull request #{number} is at commit {(head or '?')[:7]} in TestNinja, not "
                f"{commit[:7]}. If you just pushed, GitHub or Bitbucket has not told TestNinja "
                "yet; call run_tests again in a few seconds.")
    if not preview:
        return (f"The preview of commit {commit[:7]} is not ready yet. TestNinja tests it on its "
                "own as soon as it is; call get_results with this commit and wait_seconds.")
    return None


async def find_run(installation: str, args: dict, with_links: bool = False) -> dict:
    async with db.pool.connection() as conn:
        run_id = str(args.get("run_id") or "").strip()
        if not run_id:
            key = _key(args)
            commit = _commit(args)
            row = await (await conn.execute(
                f"""select id from runs where installation_id = %s and issue_key = %s
                      and purpose = 'test' {"and commit_sha like %s" if commit else ""}
                    order by created_at desc limit 1""",
                (installation, key, f"{commit}%") if commit else (installation, key))).fetchone()
            if not row:
                raise CannotStart(
                    f"No run on commit {commit[:7]} of {key} yet: its preview may still be "
                    "deploying. Wait with get_results and wait_seconds." if commit
                    else f"{key} has not been tested yet. Call run_tests.")
            run_id = str(row[0])
        try:
            run = await load_run(conn, run_id, installation, with_links=with_links)
        except Exception as err:  # noqa: BLE001  (not a uuid)
            raise CannotStart(f"No run {run_id}.") from err
    if not run:
        raise CannotStart(f"No run {run_id}.")
    return run


async def wait_for_run(installation: str, run_id: str, seconds: int) -> dict | None:
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    run = None
    while loop.time() < end:
        async with db.pool.connection() as conn:
            run = await load_run(conn, run_id, installation, with_links=False)
        if not run or run["state"] not in ("queued", "running"):
            return run
        await asyncio.sleep(min(4, max(0.5, end - loop.time())))
    return run


def results_text(run: dict) -> str:
    lines = [f"State: {run['state']}. {run['summary']}"]
    for r in run["results"]:
        lines.append(f"{r['position']}. [{reports.LABEL.get(r['status'], r['status'])}] "
                     f"{reports.check_name(r, run)}")
    return "\n".join(lines)


def compact(run: dict) -> dict:
    return {"runId": run["id"], "issueKey": run["issueKey"], "state": run["state"],
            "summary": run["summary"], "commit": run.get("commit"),
            "pullRequest": run.get("pullRequest"), "previewUrl": run["previewUrl"],
            "screens": run.get("screens"),
            "results": [{"number": r["position"], "criterion": r["criterion"],
                         "screen": r.get("screen"), "status": r["status"]}
                        for r in run["results"]]}


def dumps(x) -> str:
    return json.dumps(x, default=str)
