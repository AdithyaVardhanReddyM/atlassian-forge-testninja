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
- If you are asked something unrelated to testing, say what you can help with.
"""

MAX_CALLS = 8
TIMEOUT_S = 45


def build_model():
    """The model through OpenRouter (default) or Vertex AI, chosen as the runner chooses it: an
    OpenRouter id such as deepseek/deepseek-v4.1-flash-1214 (the default), or a bare Gemini name.
    Only OpenRouter providers that neither keep nor train on the conversation are used."""
    name = (os.environ.get("TESTNINJA_CHAT_MODEL") or os.environ.get("TESTNINJA_MODEL")
            or "deepseek/deepseek-v4.1-flash-1214").strip()
    name = name if "/" in name else f"google/{name}"
    provider = os.environ.get("TESTNINJA_MODEL_PROVIDER", "openrouter")
    if provider == "openrouter":
        from google.adk.models.lite_llm import LiteLlm
        return LiteLlm(model=f"openrouter/{name}",
                       extra_body={"provider": {"data_collection": "deny"}})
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

    agent = LlmAgent(name="testninja_chat", model=build_model(), instruction=INSTRUCTION,
                     tools=[failed_work_items, waiting_for_approval, work_item_results,
                            test_work_item, create_test_suite, run_test_suite, suite_results,
                            coverage_gaps, app_problems, explore_the_app])
    runner = InMemoryRunner(agent=agent, app_name="testninja-chat")
    session = await runner.session_service.create_session(app_name="testninja-chat",
                                                          user_id="rovo")
    history = "".join(f"Earlier question: {q}\nYour answer: {(a or '')[:1500]}\n\n"
                      for q, a in reversed(earlier))
    message = (f"Jira site: {site}\n\n{history}Question: {text}" if history
               else f"Jira site: {site}\n\nQuestion: {text}")
    reply = ""
    async for event in runner.run_async(
            user_id="rovo", session_id=session.id,
            new_message=types.Content(role="user", parts=[types.Part(text=message)]),
            run_config=RunConfig(max_llm_calls=MAX_CALLS)):
        for part in (event.content.parts if event.content else []):
            if part.function_call:
                log.info("chat -> %s(%s)", part.function_call.name,
                         json.dumps(dict(part.function_call.args or {}))[:200])
            elif part.text and not part.thought and event.author == "testninja_chat":
                reply = part.text
    return reply.strip() or "I could not find an answer to that."
