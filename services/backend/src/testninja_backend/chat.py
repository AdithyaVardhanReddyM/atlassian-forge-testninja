"""TestNinja in Rovo chat: answers questions about test results across work items.

A small ADK agent (the same model settings as the runner) with ten tools: what failed (in the
open sprint or a recent period), which pull requests wait for approval, one work item's latest
results, starting a test, creating, running and reading test suites, coverage gaps, the app
map's open problems, and exploring the app. The tools read only what the person asking can see
in Jira. The agent writes nothing but its answer; numbers and keys come from the tools.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os

from . import db, insights
from .asks import Ask
from .forge_auth import ForgeContext
from .jira import ForgeTokens, JiraClient
from .screens import ORDER

log = logging.getLogger("testninja.chat")

INSTRUCTION = """\
You are TestNinja in Rovo chat. TestNinja tests Jira work items: it checks each acceptance
criterion on the pull request's preview in a real browser and records passed, failed or could
not verify, with a recording. You answer questions about those results.

Rules:
- Answer only from tool results. Never invent work items, counts or results. If a tool returns
  nothing, say so plainly.
- "This sprint" means the open sprint: call failed_work_items with period "current_sprint". If
  the tool says there is no open sprint, say that and give its recent results instead.
- Lists of work items: one bullet each, starting with the key as a link
  ([KAN-3](<site>/browse/KAN-3)), then the summary, then what failed in a few words.
- Keep answers short and plain. No headings for a short answer. Do not mention tools.
- To start a test, the person must ask for it; then call test_work_item once.
- Test suites are lasting tests for a feature, flow or API. To create one, the person gives
  the app's address and the documents (Confluence page links, work item keys, links); call
  create_test_suite once. TestNinja explores the app and proposes tests for review in Jira.
  Never ask for passwords: the site's saved test account is used, and accounts are managed in
  TestNinja's settings.
- To run a suite, call run_test_suite; for its results, suite_results.
- Questions about what the tests cover, miss or never touch ("which screens are untested",
  "what do our tests never do on checkout"): call coverage_gaps, with screen paths when the
  person names screens. Say the figure is "up to" a share of interactions, list the gaps that
  matter most first, and link the coverage map.
- Questions about how testing is going over time (pass rate, failures by day, "are we getting
  better"): call quality_chart. Put the chart it returns on its own line as a Markdown image,
  exactly as given (![...](...)), then two or three sentences with the numbers.
- "Is <release> ready?", "can we ship 2.4.0?", or any question naming a release or fix
  version: call release_readiness with the release's name (not failed_work_items, and not the
  sprint). Start with a plain verdict (Ready, or Not ready and why in one sentence), then the
  chart it returns on its own line as a Markdown image exactly as given, then the pass rate,
  then one bullet per failing work item, then the work items not tested yet.
- Questions about who approved what, approvals with failing checks, overrides, merges without
  approval, or audit evidence: call approvals_log.
- "Has this failed before?", "how did we fix this last time?": call seen_before with the work
  item key.
- "What's waiting for me?", "what should I review?": call my_reviews.
- If you are asked something unrelated to testing, say what you can help with.
- If you are asked which AI model or company you run on, say TestNinja uses its own model, or
  the team's own provider when an admin chose one in TestNinja settings. Never name a model or
  a model company.
"""

# Follow-up questions offered under an answer, by the tool the answer used (the first that
# matches); the general ones otherwise.
FOLLOW_UPS = {
    "failed_work_items": ["Has this failure happened before?", "Show our pass rate as a chart",
                          "Which work items are waiting for approval?"],
    "waiting_for_approval": ["What's waiting for me?", "Who approved changes with failing "
                             "checks this month?", "What failed in this sprint?"],
    "work_item_results": ["Has this failure happened before?", "Test it again on a phone",
                          "What do our tests never cover?"],
    "release_readiness": ["Has this failure happened before?",
                          "Which work items are waiting for approval?",
                          "Who approved changes with failing checks this month?"],
    "quality_chart": ["Which checks fail most?", "What failed in this sprint?",
                      "Who approved changes with failing checks this month?"],
    "approvals_log": ["Which pull requests were merged without approval?",
                      "Show our pass rate as a chart", "What's waiting for me?"],
    "seen_before": ["What failed in this sprint?", "Show our pass rate as a chart",
                    "What do our tests never cover?"],
    "my_reviews": ["What failed in this sprint?", "Show our pass rate as a chart",
                   "What do our tests never cover?"],
    "coverage_gaps": ["What problems did the explorers find?", "Explore the app",
                      "Show our pass rate as a chart"],
}
GENERAL = ["What failed in this sprint?", "Show our pass rate as a chart",
           "What's waiting for me?"]


def with_follow_ups(reply: str, used: list[str]) -> str:
    asks = next((FOLLOW_UPS[t] for t in used if t in FOLLOW_UPS), GENERAL)
    return reply.rstrip() + "\n\n**You could also ask:**\n" + "\n".join(f"- {a}" for a in asks)


MAX_CALLS = 8
TIMEOUT_S = 45


def build_model(own: dict | None = None):
    """The site's own model when it set one (own_model.py); otherwise the model through
    OpenRouter (default) or Vertex AI, chosen as the runner chooses it: an OpenRouter id such as
    deepseek/deepseek-v4.1-flash-1214 (the default), or a bare Gemini name. Only OpenRouter
    providers that neither keep nor train on the conversation are used."""
    if own:
        from google.adk.models.lite_llm import LiteLlm
        return LiteLlm(**own)
    name = (os.environ.get("TESTNINJA_CHAT_MODEL") or os.environ.get("TESTNINJA_MODEL")
            or "deepseek/deepseek-v4.1-flash-1214").strip()
    name = name if "/" in name else f"google/{name}"
    provider = os.environ.get("TESTNINJA_MODEL_PROVIDER", "openrouter")
    if provider == "openrouter":  # Gemini Helium on Vertex AI when out of credits (fallback.py)
        from google.adk.models.lite_llm import LiteLlm

        from .fallback import fallback_llm
        return fallback_llm(LiteLlm(model=f"openrouter/{name}",
                                    extra_body={"provider": {"data_collection": "deny"}}))
    os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
    return name.removeprefix("google/")


async def answer(ctx: ForgeContext, tokens: ForgeTokens, text: str, context_id: str,
                 task_id: str) -> tuple[str, str, str | None]:
    """Answer one chat message. Returns (A2A state, reply, run id if a test was started)."""
    from .jira_agent import HELP
    if not text.strip() or text.strip().lower() in ("help", "?", "hi", "hello"):
        return "completed", HELP, None
    started: dict = {}
    try:
        reply = await asyncio.wait_for(
            _ask_model(ctx, tokens, text, context_id, task_id, started), TIMEOUT_S)
    except TimeoutError:
        reply = "That took too long to look up. Please ask again, or ask about one work item."
    except Exception:
        log.exception("chat failed")
        reply = ("Something went wrong while I looked that up. Please try again in a moment.")
    if started.get("run_id"):
        return "working", reply, started["run_id"]
    return "completed", reply, None


async def _ask_model(ctx: ForgeContext, tokens: ForgeTokens, text: str, context_id: str,
                     task_id: str, started: dict) -> str:
    from google.adk.agents import LlmAgent
    from google.adk.agents.run_config import RunConfig
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    installation = ctx.installation_id
    async with db.pool.connection() as conn:
        site = (await (await conn.execute(
            "select site_url from installations where installation_id = %s",
            (installation,))).fetchone() or [None])[0]
        earlier = await (await conn.execute(
            """select ask, reply from agent_tasks where installation_id = %s
                 and context_id = %s and ask is not null order by created_at desc limit 4""",
            (installation, context_id))).fetchall()
    # The person's own token decides what they can see; the app token is the fallback when
    # Forge sent none (then every result on the site is visible, as in the panel).
    token = tokens.user or tokens.system
    jira = JiraClient(ctx.cloud_id, token) if ctx.cloud_id and token else None

    async def failed_work_items(period: str = "current_sprint", project_key: str = "") -> str:
        """Work items whose latest TestNinja run has failed or unverified checks.
        period: "current_sprint" (the open sprint), "last_7_days", "last_14_days" or
        "last_30_days". project_key: optional Jira project key such as "KAN"."""
        project = project_key.strip().upper() or None
        note = ""
        keys = None
        if period == "current_sprint" and jira:
            keys = await insights.sprint_keys(jira, project)
            if keys is None:
                note = "There is no open sprint; these are the last 14 days. "
                period = "last_14_days"
        rows = await insights.failures(installation, keys=keys, project=project,
                                       since=insights.period_start(period))
        seen = await insights.visible(jira, [r["key"] for r in rows])
        rows = [{**r, "title": seen[r["key"]].get("summary"),
                 "jiraStatus": seen[r["key"]].get("status")} for r in rows if r["key"] in seen]
        return note + json.dumps({"site": site, "workItems": rows}, default=str)

    async def waiting_for_approval(project_key: str = "") -> str:
        """Open pull requests whose current commit TestNinja has tested and that wait for
        someone to approve or request changes in Jira. project_key: optional."""
        rows = await insights.awaiting_approval(installation, project_key.strip() or None)
        seen = await insights.visible(jira, [r["key"] for r in rows])
        rows = [{**r, "workItem": seen[r["key"]].get("summary")} for r in rows
                if r["key"] in seen]
        return json.dumps({"site": site, "pullRequests": rows}, default=str)

    async def work_item_results(issue_key: str) -> str:
        """The latest TestNinja results for one work item, such as "KAN-3"."""
        key = issue_key.strip().upper()
        if not (await insights.visible(jira, [key])):
            return f"{key} does not exist or you cannot see it."
        from .jira_agent import latest_results
        return await latest_results(installation, key)

    async def test_work_item(issue_key: str, criteria_numbers: list[int] | None = None,
                             screens: list[str] | None = None, instructions: str = "") -> str:
        """Start a TestNinja run on one work item; results are posted on the work item.
        criteria_numbers: test only these (1-based); screens: any of "desktop", "tablet",
        "phone" (the preview in Chrome at that size), "firefox", "edge" (desktop Firefox or
        Microsoft Edge), "safari" (Safari on a cloud iPhone), "android", "ios" (the app build
        on a cloud Android emulator or iPhone simulator); instructions: extra instructions for
        the tester."""
        from .jira_agent import start_for_work_item
        from .runs import CannotStart
        key = issue_key.strip().upper()
        if not (await insights.visible(jira, [key])):
            return f"{key} does not exist or you cannot see it."
        if started.get("run_id"):
            return "A test was already started in this answer."
        ask = Ask(numbers=[int(n) for n in criteria_numbers or []],
                  screens=[s for s in screens or [] if s in ORDER],
                  steering=instructions.strip() or None)
        try:
            run_id, said = await start_for_work_item(
                installation, key, ask, asked_by=ctx.account_id, asked="Asked in Rovo chat by ",
                trigger="agent", task_id=task_id)
        except CannotStart as err:
            return f"Could not start: {err}"
        started["run_id"] = run_id
        return said

    async def create_test_suite(name: str, address: str, documents: str,
                                goal: str = "") -> str:
        """Create a test suite and start exploring the app to propose its tests.
        name: e.g. "Checkout". address: the app to explore (https://...). documents: the
        Confluence page links, work item keys and other links to read, in one text.
        goal: what the person wants covered, in their words."""
        from . import suites
        if started.get("suite"):
            return "A suite was already created in this answer."
        try:
            made = await suites.create_for_agent(installation, name=name, address=address,
                                                 documents=documents, goal=goal or None,
                                                 account_id=ctx.account_id)
        except suites.CannotRun as err:
            return f"Could not create it: {err}"
        started["suite"] = made["suiteId"]
        hub = suites.hub_url(site)
        return json.dumps({"created": name, "documents": len(made["sources"]),
                           "signedIn": made["signedIn"], "reviewAt": hub,
                           "note": "Exploring takes about ten minutes; proposed tests appear "
                                   "on the TestNinja page in Jira for review."})

    async def run_test_suite(suite: str, address: str = "") -> str:
        """Run a test suite's kept tests. suite: its name. address: optional app address."""
        from . import suites
        found = await suites.find_suite(installation, suite)
        if not found:
            return f"No test suite called {suite}."
        try:
            run_id = await suites.start_suite_run(installation, str(found["id"]),
                                                  triggered_by=ctx.account_id, trigger="agent",
                                                  target_url=address or None)
        except suites.CannotRun as err:
            return f"Could not start: {err}"
        return json.dumps({"started": found["name"], "runId": run_id,
                           "watchAt": suites.hub_url(site)})

    async def suite_results(suite: str = "") -> str:
        """A test suite's latest results, or the list of suites when no name is given."""
        from . import suites
        if not suite.strip():
            return json.dumps([{"name": x["name"], "counts": x["counts"]}
                               for x in await suites.suites_for(installation)])
        found = await suites.find_suite(installation, suite)
        if not found:
            return f"No test suite called {suite}."
        return (await suites.results_text(installation, found))[0]

    async def coverage_gaps(repository: str = "", screens: list[str] | None = None) -> str:
        """Where the team's tests go in the app and where they never go: each screen's share of
        interactions tested and the gaps to cover first. repository: workspace/repo or
        owner/repo (default: the most recently tested app). screens: paths such as
        "/checkout" to look at only those."""
        from . import mcp_server, suites
        res = await mcp_server.coverage_tool(installation, {"repository": repository,
                                                           "paths": screens or []})
        hub = suites.hub_url(site)
        text = res["content"][0]["text"]
        return text + (f"\n\nApp map: {hub}/map" if hub else "")

    async def app_problems(repository: str = "", screens: list[str] | None = None) -> str:
        """The problems TestNinja's explorers found in the app (errors, failed requests, broken
        links, accessibility, things that do nothing), most serious first. repository:
        workspace/repo or owner/repo (default: the most recent app). screens: paths such as
        "/settings" to look at only those."""
        from . import mcp_server, suites
        res = await mcp_server.problems_tool(installation, {"repository": repository,
                                                            "paths": screens or []})
        hub = suites.hub_url(site)
        return res["content"][0]["text"][:6000] + (f"\n\nApp map: {hub}/map" if hub else "")

    async def explore_the_app(address: str = "", focus: str = "") -> str:
        """Send TestNinja's explorer agents into the app to map its screens and find problems.
        address: the app's address (default: the latest one TestNinja knows). focus: areas to
        explore, one per line."""
        from . import mcp_server, suites
        res = await mcp_server.explore_tool(installation, {"address": address, "focus": focus,
                                                           "explorers": 2, "minutes": 10})
        hub = suites.hub_url(site)
        return res["content"][0]["text"] + (f"\n\nWatch it on the app map: {hub}/map"
                                            if hub and not res.get("isError") else "")

    async def quality_chart(project_key: str = "", days: int = 14) -> str:
        """Pass rate and checks by day as a chart picture, with the numbers. project_key:
        optional Jira project key; days: 7, 14 or 30."""
        from . import charts, quality
        days = 30 if days > 14 else 14 if days > 7 else 7
        report = await quality.report_for(installation, project_key.strip().upper() or None,
                                          days, jira)
        series = report.get("days") or []
        if not report.get("hasData"):
            return "No test runs in that period."
        labels = [d["date"][5:].replace("-", "/") for d in series]
        url = charts.chart_url("stack", {
            "title": f"Checks by day, last {days} days"
                     + (f" ({project_key.upper()})" if project_key else ""),
            "labels": labels, "passed": [d["passed"] for d in series],
            "failed": [d["failed"] + d["couldNotVerify"] for d in series]})
        t = report["tiles"]
        return json.dumps({"chartMarkdown": f"![Checks by day]({url})",
                           "passRate": t["passRate"], "runs": t["runs"],
                           "newFailures": t["newFailures"], "flaky": t["flaky"],
                           "topFailing": report.get("topFailing", [])[:3]}, default=str)

    async def release_readiness(release: str, project_key: str = "") -> str:
        """Whether a release is ready to ship: every work item in the Jira release (fix
        version) such as "Winter release" or "2.4.0", with its latest TestNinja result and
        approval, a chart of checks passed and failed per work item, and the pass rate.
        project_key: optional Jira project key when two projects share a release name."""
        from . import charts
        from .confluence_routes import statuses
        name = release.strip().strip('"').replace('"', "")
        if not name:
            return "Say which release, for example \"Winter release\"."
        if not jira:
            return "Jira can't be read right now, so the release's work items are unknown."
        project = project_key.strip().upper()
        jql = (f'fixVersion = "{name}"' + (f" AND project = {project}" if project else "")
               + " ORDER BY rank")
        try:
            issues = await jira.search(jql, fields="summary,status", limit=60)
        except Exception:  # noqa: BLE001  (an unknown version is a 400 from Jira)
            return f'Jira has no release called "{name}" that you can see.'
        if not issues:
            return f'The release "{name}" has no work items.'
        keys = [i["key"] for i in issues]
        fields = {i["key"]: i.get("fields") or {} for i in issues}
        items = await statuses(installation, keys)
        rows, passed, total = [], 0, 0
        for it in items:
            f = fields.get(it["key"], {})
            failed_checks = (it["total"] or 0) - (it["passed"] or 0)
            passed += it["passed"] or 0
            total += it["total"] or 0
            rows.append({"key": it["key"], "title": f.get("summary") or it.get("title"),
                         "jiraStatus": (f.get("status") or {}).get("name"),
                         "testNinja": it["status"], "approval": it["approval"],
                         "checksPassed": it["passed"], "checksFailedOrUnverified":
                         failed_checks if it["total"] else None,
                         "whatFailed": it.get("statusLine") or it.get("summary")})
        tested = [r for r in rows if r["checksFailedOrUnverified"] is not None]
        failing = [r for r in tested if r["checksFailedOrUnverified"]]
        url = charts.chart_url("stack", {
            "title": f"{name}: checks per work item",
            "labels": [r["key"] for r in tested],
            "passed": [r["checksPassed"] or 0 for r in tested],
            "failed": [r["checksFailedOrUnverified"] for r in tested]}) if tested else None
        ready = bool(tested) and not failing and len(tested) == len(rows) and all(
            r["approval"] in ("Approved", "Merged", "No pull request") for r in rows)
        return json.dumps({
            "site": site, "release": name, "ready": ready,
            "passRate": round(100 * passed / total) if total else None,
            "checksPassed": passed, "checks": total,
            "chartMarkdown": f"![{name}: checks per work item]({url})" if url else None,
            "failing": failing, "notTestedYet": [r for r in rows if r not in tested],
            "passing": [r for r in tested if r not in failing]}, default=str)

    async def approvals_log(project_key: str = "", days: int = 30, kind: str = "") -> str:
        """The approvals and overrides log: approvals (and approvals with failing checks, with
        the reason given), change requests, accepted known issues, checks done by hand, merges
        without approval. kind: optional, one of approved, approved_anyway,
        changes_requested, accepted, checked_by_hand, merged_without_approval."""
        from . import audit
        rows = await audit.entries(installation, days=max(1, min(days, 365)),
                                   project=project_key or None, kind=kind or None)
        if jira:
            seen = await insights.visible(jira, [r["issueKey"] for r in rows if r["issueKey"]
                                                 and not r["issueKey"].startswith("page:")])
            rows = [r for r in rows if r["issueKey"] in seen]
        hub = f"{(site or '').rstrip('/')}"
        return json.dumps({"site": hub, "entries": [
            {k: r[k] for k in ("at", "kindLabel", "issueKey", "who", "detail", "evidence",
                               "pullRequest")} for r in rows[:25]],
            "total": len(rows)}, default=str)

    async def seen_before(issue_key: str) -> str:
        """Whether the latest failures of a work item happened before on this site, and what
        fixed them then (the pull request and the files it changed)."""
        key = issue_key.strip().upper()
        if jira and not await insights.visible(jira, [key]):
            return f"{key} does not exist or you cannot see it."
        from .analysis import seen_before_for
        found = await seen_before_for(installation, key)
        if not found:
            return f"{key} has no analysed failures on its latest run."
        return json.dumps({"site": site, "failures": found}, default=str)

    async def my_reviews() -> str:
        """What waits for the person asking: questions TestNinja asked them, checks to do by
        hand, pull requests to review (theirs first) and their work items' results."""
        from . import personchecks, questions
        me = ctx.account_id
        async with db.pool.connection() as conn:
            asked = await questions.asked_of(conn, installation, me) if me else []
            checks = await personchecks.waiting_for(conn, installation, me) if me else []
        waiting = await insights.awaiting_approval(installation)
        return json.dumps({"site": site, "questionsForYou": asked, "checksForYou": checks,
                           "waitingForAReviewer": waiting[:10]}, default=str)

    from .own_model import site_model
    agent = LlmAgent(name="testninja_chat", model=build_model(await site_model(installation)),
                     instruction=INSTRUCTION,
                     tools=[failed_work_items, waiting_for_approval, work_item_results,
                            test_work_item, create_test_suite, run_test_suite, suite_results,
                            coverage_gaps, app_problems, explore_the_app, quality_chart,
                            release_readiness, approvals_log, seen_before, my_reviews])
    runner = InMemoryRunner(agent=agent, app_name="testninja-chat")
    session = await runner.session_service.create_session(app_name="testninja-chat",
                                                          user_id="rovo")
    history = "".join(f"Earlier question: {q}\nYour answer: {(a or '')[:1500]}\n\n"
                      for q, a in reversed(earlier))
    message = (f"Jira site: {site}\n\n{history}Question: {text}" if history
               else f"Jira site: {site}\n\nQuestion: {text}")
    reply = ""
    used: list[str] = []
    async for event in runner.run_async(
            user_id="rovo", session_id=session.id,
            new_message=types.Content(role="user", parts=[types.Part(text=message)]),
            run_config=RunConfig(max_llm_calls=MAX_CALLS)):
        for part in (event.content.parts if event.content else []):
            if part.function_call:
                used.append(part.function_call.name)
                log.info("chat -> %s(%s)", part.function_call.name,
                         json.dumps(dict(part.function_call.args or {}))[:200])
            elif part.text and not part.thought and event.author == "testninja_chat":
                reply = part.text
    if not reply.strip():
        return "I could not find an answer to that."
    return with_follow_ups(reply.strip(), used)
