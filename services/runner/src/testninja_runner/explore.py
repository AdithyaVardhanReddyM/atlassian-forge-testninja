"""Exploring an app to propose a test suite.

The team gives TestNinja what it already has (product specs and user-flow pages in Confluence,
work items, links, an OpenAPI description), the address of a build or environment and, if
needed, a saved test account. The explorer reads the documents, then uses the app in a real
browser (and calls its API when the suite covers APIs) to map its pages and flows, and proposes
tests grouped by feature or flow: plain steps a person could follow and the expected result,
each linked to the document it came from. Nothing counts until someone reviews it in Jira.

The run is recorded and watchable live like any test run. Proposals reach the backend one by one
as they are made, so the suite fills in while the explorer works.
"""

from __future__ import annotations

import json
import logging
import shlex
import tempfile
from pathlib import Path

from google.adk.agents import LlmAgent

from .access import wait_until_ready
from .agent import RunState, browser_tools, build_model, fixed
from .apitools import secret_values
from .capture import start_network, stop_network
from .coverage import PageLog
from .live import StepLog, start_relay
from .sandbox import open_browser_sandbox

log = logging.getLogger("testninja.explore")

EXPLORE_DEADLINE_S = 14 * 60

INSTRUCTION = """\
You are TestNinja, a careful QA engineer. A team asked you to propose a test suite for their app:
a set of tests, grouped by feature or user flow, that a tester can run again on every build.

How to work:
1. Read the product documents you were given. List to yourself the features, flows and rules
   they describe (what a user can do, limits, error cases, permissions).
2. Explore the app in the browser. It is already open. Call `snapshot` to see the page; act
   with `click`, `fill`, `press`, `open_url` (only the app's own pages). Sign in with the test
   account when the app asks (the password via `type_password`). Visit each main area once and
   call `note_page` for each distinct page or screen: its address and what it is for.
3. Propose tests with `propose_test` as you go, for the flows the documents describe and the app
   really has. A good test:
   - checks one behaviour a user cares about, with a clear expected result;
   - has 2 to 8 short steps a person could follow without knowing the code ("Open **Cart**",
     "Enter promo code `AUTUMN10`", "Press **Apply**");
   - names concrete data and texts you saw in the app, not placeholders;
   - covers the rules and error cases in the documents, not only the happy path;
   - says which document it comes from (its title), or "explored" when only the app showed it.
   Group related tests under the same group name ("Checkout", "Sign in", "Orders API").
4. When the app does not match a document (a button missing, a different rule, a page the spec
   describes that does not exist), call `note_mismatch` with what the document says and what
   the app does. Still propose the test as the document describes it.
5. When you cannot reach part of the app (a role you don't have, data that does not exist, a
   payment step), call `note_unreachable` with what and why.
6. For APIs (when the suite covers them): read the API description, call a few endpoints with
   `api_request` to learn real ids and shapes, and propose API tests whose steps name the method,
   address and body, and whose expected result names the status and the values to check.

Rules:
- Do not delete, pay, send messages or emails to real people, or change settings, unless the
  team said changes are allowed. Creating a test record to see a flow is fine when allowed.
- Prefer breadth: cover every main flow with a few tests before going deep on one.
- Avoid duplicates of the tests the suite already has.
- People watch you live. When you move to a new area, say so in one short sentence.
- Stop when you have proposed about {max_tests} tests or covered every flow, then call `finish`
  with a two-sentence summary of what the suite covers and what it leaves out.
"""



def explore_tools(state, backend, proposals: list, pages: list, notes: list) -> list:
    async def note_page(url: str, title: str, what_it_does: str) -> str:
        """Record a distinct page or screen of the app (its address and purpose), for the
        suite's map of the app."""
        item = {"kind": "page", "url": url[:500], "title": title[:120],
                "text": what_it_does[:400]}
        if any(p["url"] == item["url"] for p in pages):
            return "Already noted."
        pages.append(item)
        state.step("page", f"Found page {title[:80]}", url=url)
        await backend.event(type="explore", item=item)
        return "Noted."

    async def propose_test(group: str, title: str, steps: list[str], expected: str,
                           kind: str = "web", source: str = "", priority: str = "normal",
                           page_url: str = "") -> str:
        """Propose one test for the suite.
        group: the feature or flow, e.g. "Checkout".
        title: what the test checks, e.g. "Promo code takes 10% off the cart total".
        steps: short steps a person can follow, in order.
        expected: the result that means the test passes, concretely.
        kind: "web" (in the browser) or "api" (an API call and its answer).
        source: the title of the document it comes from, or "explored".
        priority: "high" for core flows (sign in, checkout, saving data), else "normal".
        page_url: the app page where the test starts."""
        steps = [str(s).strip() for s in (steps or []) if str(s).strip()][:12]
        if not title.strip() or not steps or not expected.strip():
            return "ERROR: a test needs a title, steps and an expected result."
        if any(p["title"].lower() == title.strip().lower() for p in proposals):
            return "You already proposed a test with that title."
        item = {"kind": "test", "group": (group or "General").strip()[:80],
                "title": title.strip()[:200], "steps": steps,
                "expected": expected.strip()[:1200],
                "testKind": "api" if kind == "api" else "web",
                "source": (source or "explored").strip()[:200],
                "priority": "high" if priority == "high" else "normal",
                "pageUrl": page_url[:500] or None}
        proposals.append(item)
        state.step("proposal", f"Proposed: {item['group']} — {item['title']}")
        await backend.event(type="explore", item=item)
        return f"Proposed test {len(proposals)}."

    async def note_mismatch(document: str, says: str, app_does: str) -> str:
        """The app does not match a document: what the document says and what the app does."""
        item = {"kind": "mismatch", "source": document[:200], "says": says[:600],
                "text": app_does[:600]}
        notes.append(item)
        state.step("mismatch", f"Differs from {document[:60]}: {app_does[:120]}", ok=False)
        await backend.event(type="explore", item=item)
        return "Noted."

    async def note_unreachable(what: str, why: str) -> str:
        """Part of the app you could not reach, and why."""
        item = {"kind": "unreachable", "title": what[:200], "text": why[:400]}
        notes.append(item)
        await backend.event(type="explore", item=item)
        return "Noted."

    async def finish(summary: str) -> str:
        """Finish exploring, with a two-sentence summary of what the suite covers and leaves
        out."""
        notes.append({"kind": "summary", "text": summary[:800]})
        await backend.event(type="explore", item={"kind": "summary", "text": summary[:800]})
        return "Done. Stop now."

    return [note_page, propose_test, note_mismatch, note_unreachable, finish]


async def read_sources(browser, suite: dict, access_for) -> list[str]:
    """Text of the links and API descriptions the team gave, read from inside the sandbox."""
    out = []
    for url in (suite.get("links") or [])[:6]:
        text = await browser.browser("read", url, check=False, timeout=90)
        if text and not text.startswith("✗"):
            out.append(f"Linked page {url}:\n{text[:8000]}")
    for url in (suite.get("openapi") or [])[:2]:
        headers = await access_for(url)
        spec = {"method": "GET", "url": url, "headers": headers}
        import base64
        from .apitools import FETCH_JS, _last_json
        encoded = base64.b64encode(json.dumps(spec).encode()).decode()
        res = _last_json(await browser.sh(f"node -e {shlex.quote(FETCH_JS)} {encoded}",
                                          check=False, timeout=60,
                                          log_as=f"node -e <read api description> {url}")) or {}
        out.append(f"API description {url}:\n{openapi_summary(res.get('body') or '')}")
    return out


def openapi_summary(text: str, limit: int = 12000) -> str:
    """Endpoints of an OpenAPI or Swagger document, one line each; the raw text when it is
    not JSON (YAML is readable as it is)."""
    try:
        doc = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return text[:limit]
    lines = []
    servers = [s.get("url") for s in doc.get("servers") or [] if isinstance(s, dict)]
    if servers:
        lines.append("Servers: " + ", ".join(servers[:3]))
    elif doc.get("host"):
        lines.append(f"Host: {doc.get('host')}{doc.get('basePath', '')}")
    for path, ops in (doc.get("paths") or {}).items():
        for method, op in (ops or {}).items():
            if method.lower() not in ("get", "post", "put", "patch", "delete"):
                continue
            op = op or {}
            params = ", ".join(p.get("name", "") for p in op.get("parameters") or []
                               if isinstance(p, dict))
            codes = ", ".join(list((op.get("responses") or {}).keys())[:6])
            lines.append(f"{method.upper()} {path} — {op.get('summary') or op.get('operationId') or ''}"
                         f"{f' (params: {params})' if params else ''}"
                         f"{f' -> {codes}' if codes else ''}")
    return "\n".join(lines)[:limit]


def explore_message(inputs: dict, suite: dict, extra_texts: list[str]) -> str:
    parts = [f"App to explore: {inputs['previewUrl']}",
             f"Suite: {suite.get('name') or 'New suite'}"]
    if suite.get("goal"):
        parts.append(f"What the team wants covered:\n{suite['goal']}")
    kinds = suite.get("kinds") or ["web"]
    parts.append("Kinds of tests to propose: "
                 + (" and ".join({"web": "browser tests", "api": "API tests"}[k]
                                 for k in kinds if k in ("web", "api")) or "browser tests"))
    parts.append("Changes allowed: " + ("yes, creating test records is fine"
                                        if suite.get("allowChanges") else
                                        "no, only look and read; don't create, edit or delete"))
    account = inputs.get("account")
    if account:
        parts.append(f"Test account \"{account['label']}\": username `{account['username']}`."
                     + (" Use `type_password` for the password field." if account.get(
                         "hasPassword") else "")
                     + (f" Sign-in page: {account['loginUrl']}" if account.get("loginUrl")
                        else "")
                     + (f" Notes: {account['notes']}" if account.get("notes") else ""))
    if inputs.get("apiHosts"):
        parts.append("API calls may go to: " + ", ".join(inputs["apiHosts"][:12]))
    for src in suite.get("sources") or []:
        parts.append(f"Document \"{src.get('title')}\" ({src.get('kind')}):\n"
                     f"{(src.get('text') or '')[:14000]}")
    parts += extra_texts
    if suite.get("existing"):
        parts.append("Tests the suite already has (don't repeat them):\n" + "\n".join(
            f"- {t.get('group')}: {t.get('title')}" for t in suite["existing"][:80]))
    if inputs.get("steering"):
        parts.append(f"Extra instructions from the team:\n{inputs['steering']}")
    parts.append("Start by reading the documents, then explore and propose tests.")
    return "\n\n".join(parts)


async def explore_run(backend, inputs: dict) -> None:
    """Explore the app and propose tests; reports to the backend like a test run."""
    from .main import Evidence, model_id, run_agent_pass, within

    suite = inputs.get("suite") or {}
    preview = inputs["previewUrl"]
    account = inputs.get("account")
    password = await backend.password() if account and account.get("hasPassword") else None
    headers = await backend.access_headers()
    secrets = secret_values(headers, password)
    evidence = Evidence(inputs["evidencePrefix"])
    usage = {"modelCalls": 0, "tokensIn": 0, "tokensOut": 0, "costUsd": 0.0,
             "browserActions": 0}
    await backend.event(type="started", model=model_id())
    steps = StepLog(backend)
    steps.start()
    browser = await open_browser_sandbox(run_id=f"{backend.run_id[:8]}-explore")
    browser.env["AGENT_BROWSER_STREAM_PORT"] = "9223"
    workdir = Path(tempfile.mkdtemp(prefix="testninja-explore-"))
    proposals: list[dict] = []
    pages: list[dict] = []
    notes: list[dict] = []
    ev: dict = {}
    try:
        await browser.browser("set", "viewport", "1440", "900", "1", check=False)
        blocker = await wait_until_ready(browser, preview, headers)
        if blocker:
            await backend.event(type="finished", usage=usage,
                                evidence={"agentNotes": blocker})
            return
        har = await start_network(browser, "chrome")
        args = ["open", preview] + (["--headers", json.dumps(headers)] if headers else [])
        await browser.browser(*args, timeout=60, log_as=["open", preview, "<access>"])
        live = await start_relay(browser)
        if live:
            await backend.event(type="live", screen="chrome", url=live)
        await browser.start_recording("/tmp/explore.webm")
        state = RunState(browser=browser, criteria=["Explore the app"], positions=[1],
                         password=password, password_hosts=inputs.get("passwordHosts"),
                         preview_url=preview, steps=steps, screen="desktop",
                         api_hosts=inputs.get("apiHosts"), access_for=backend.access_for,
                         secrets=secrets, pagelog=PageLog())
        steps.add("screen", "Reading the documents", screen="desktop", at=0.0)
        extra = await read_sources(browser, suite, backend.access_for)
        max_tests = max(5, min(60, int(suite.get("maxTests") or 25)))
        agent = LlmAgent(
            name="testninja_explorer", model=build_model(),
            instruction=fixed(INSTRUCTION.replace("{max_tests}", str(max_tests))),
            tools=[*browser_tools(state), *explore_tools(state, backend, proposals, pages,
                                                         notes)])

        def build(_state):
            return agent
        await within(run_agent_pass(state, explore_message(inputs, suite, extra),
                                    max_tests * 5 + 40, usage, build=build),
                     EXPLORE_DEADLINE_S, usage)
        await browser.stop_recording()
        seconds = state.offset()
        await browser.download("/tmp/explore.webm", str(workdir / "explore.webm"))
        ev["recordingPath"] = await evidence.upload(str(workdir / "explore.webm"),
                                                    "recording.webm", "video/webm")
        ev["recordingSeconds"] = seconds
        rows = await stop_network(browser, "net-explore", har, secrets)
        ev["network"] = [{**r, "at": None, "position": None, "screen": "desktop"}
                         for r in rows][-600:]
        ev["actions"] = state.actions[-400:]
        # The screens and controls exploring found: the map learns the app's pages from them
        # (what exploring clicks is not counted as tested).
        ev["coverage"] = [{**p, "browser": "chrome"} for p in state.pagelog.export()]
        summary = next((n["text"] for n in notes if n["kind"] == "summary"), None)
        ev["agentNotes"] = summary or (f"Proposed {len(proposals)} tests from {len(pages)} pages."
                                       if proposals else "The explorer proposed no tests.")
        if usage.get("limitHit"):
            ev["agentNotes"] += f" Stopped early: {usage['limitHit']}."
    finally:
        await steps.close()
        try:
            await browser.delete()
        except Exception as err:
            log.warning("sandbox delete failed: %s", err)
    usage["browserActions"] = len(ev.get("actions") or [])
    await backend.event(type="finished", usage=usage, evidence=ev)
    log.info("explored: %d tests, %d pages, $%.3f", len(proposals), len(pages),
             usage["costUsd"])
