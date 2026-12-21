"""The TestNinja test agent: an ADK agent that tests acceptance criteria in a real browser.

The browser lives in a Daytona sandbox (see sandbox.py). Each tool runs one
agent-browser command there. The agent records one result per criterion; the
time of each result is kept relative to the start of the recording, so the video
can be chaptered by criterion.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import urlparse

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm

from .access import host_allowed
from .apitools import ApiState
from .coverage import PageLog
from .fallback import backup_model, fallback_llm, on_backup
from .live import StepLog, describe, element_names
from .sandbox import BrowserSandbox, SandboxCommandError

log = logging.getLogger("testninja.agent")
RESULT_STATUSES = ("passed", "failed", "could_not_verify")

INSTRUCTION = """\
You are TestNinja, a careful QA engineer. You test a pull request's preview app in a real
browser against the ticket's acceptance criteria, then report one result per criterion.

How to work:
- The browser is already open on the preview app. Call `snapshot` to see the page as an
  accessibility tree; elements have references like @e3 that `click` and `fill` accept.
- Take a fresh snapshot after every action that changes the page; references can change.
- The snapshot lists interactive elements only: plain text such as prices, totals, counts,
  dates and messages is not in it. Before you report any such value, read it from the page
  after the action with `read_text` (a CSS selector such as `[data-testid=total]`, or a
  region such as "main" or "aside"). Never infer a value from option labels, from what the
  criterion says, or from an earlier reading.
- Test each criterion by doing what a user would do, and observe the outcome yourself.
  Never assume a behaviour works because the code or the criterion says it should.
- Work through the criteria in order. As soon as you finish testing one, call
  `record_result` for it before starting the next (the recording is split per criterion).
- For every criterion call `record_result` exactly once with:
  passed: you performed the steps and saw the expected outcome.
  failed: you performed the steps and saw a different outcome; say what you saw.
  could_not_verify: you could not reach or perform the steps (login wall, missing data,
  broken page, feature switched off, ambiguous criterion); name the blocker and how a person
  could remove it.
- `expected` is what the criterion says should happen, in concrete terms for this page.
  `observed` must quote what you saw on the page (texts, counts, states), not intentions.
- Write `expected` and `observed` as short Markdown for a reviewer who reads the ticket, not
  the code: quote exact page text in double quotes ("2 items left"), put selectors, URLs and
  values in backticks (`.todo-count`), bold the control you used (**Clear completed**), and use
  a short "- " list when you observed several separate facts. Two or three sentences at most.
- Read the ticket context. When it says a feature is behind a feature flag (or not released
  yet) and the feature is missing from the page, report could_not_verify with the blocker
  "feature flag <name> is off", not failed. Missing behaviour is only a failure when nothing
  says it may be switched off.
- Visual properties (strikethrough, colour, hidden, bold) are not in the accessibility tree;
  check them with `computed_style` before deciding you cannot verify them.
- If you notice something relevant that you deliberately did not exercise (another page,
  a destructive action, a payment), call `note_not_tested` once for it with the reason.
- Act like a real user: hover over menus and tooltips, drag items where the UI is
  drag-and-drop, scroll to reach content, double-click to edit in place.
- Be efficient: no more than about eight browser actions per criterion.
- People watch the run live. When you start a criterion, and when you notice something that
  matters, say so in one short plain sentence (e.g. "The cart shows 10 units; applying the
  promo code next."). Don't narrate every click.

APIs and data behind the screen:
- For a criterion about an API ("GET /orders/42 returns the order", "the API rejects an empty
  title with 400"), call it with `api_request` and judge it with `check_response`: status,
  headers and values in the JSON body. Checks are evaluated exactly and shown to reviewers.
- To confirm what the app stored or sent, call its API after the UI step, or read the app's
  own requests with `page_requests` and check them (P ids) the same way.
- Keep values between steps with `save_value` (from a response) or `remember_value` (from the
  page), then use {{name}} in later API calls, checks and typed text.
- A criterion with a failed check cannot be recorded as passed: record it as failed and quote
  the check, or re-check if the check itself was wrong.
- Never put tokens or passwords in requests yourself: saved access headers are added
  automatically, and {{password}} stands for the test account password. Never look for
  credentials in the app's pages, scripts or source either.
- When every criterion has a result, reply with a one-line summary and stop.
"""


# The model, as an OpenRouter id. DeepSeek V4.1 Flash since 16 Dec 2026 (close to Gemini on agent
# benchmarks at about a fifth of the cost); Gemini 4 Hydrogen is the fallback, one setting away:
# TESTNINJA_MODEL=google/gemini-4-hydrogen. A bare name such as "gemini-4-hydrogen" means Google's.
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash-1214"
# Sign-in attempts without a passed or failed result in between before the tester is told the
# app rejects the account (a result means a sign-in worked, so the count starts again).
MAX_PASSWORD_TRIES = 3
FALLBACK_MODEL = "google/gemini-4-hydrogen"
# OpenRouter list prices, $ per million tokens (in, out), for the run's spending limit.
PRICES = {
    "deepseek/deepseek-v4.1-flash-1214": (0.30, 1.20),
    "google/gemini-4-hydrogen": (1.50, 7.50),
    "google/gemini-helium": (1.50, 7.50),
    "moonshotai/kimi-k3.1-pro": (0.21, 8.10),
}
# Runs send screens of teams' private apps: only providers that neither keep nor train on them.
OPENROUTER_PROVIDER = {"data_collection": "deny"}


# The team's own model (settings → AI model), set once at the start of a run from the backend:
# LiteLLM options {model, api_key, api_base?}. None: TestNinja's model, chosen by environment.
# There is no fallback from the team's model to ours: the team chose where its screens go.
SITE_MODEL: dict | None = None


def use_site_model(own: dict | None) -> None:
    global SITE_MODEL
    SITE_MODEL = own or None


def model_id() -> str:
    if SITE_MODEL:
        return SITE_MODEL["model"]
    name = (os.environ.get("TESTNINJA_MODEL") or DEFAULT_MODEL).strip()
    return name if "/" in name else f"google/{name}"


def model_prices() -> tuple[float, float]:
    """$ per million input and output tokens: TESTNINJA_PRICE_IN/OUT, else the list price. For
    the team's own model, LiteLLM's price list when it knows the model (the spending limit then
    guards the team's bill), else the fallback's price."""
    if SITE_MODEL:
        try:
            import litellm
            info = litellm.get_model_info(SITE_MODEL["model"])
            if info.get("input_cost_per_token") and info.get("output_cost_per_token"):
                return info["input_cost_per_token"] * 1e6, info["output_cost_per_token"] * 1e6
        except Exception as err:  # noqa: BLE001 - unknown to LiteLLM
            log.info("no list price for %s (%s); using the fallback's", SITE_MODEL["model"], err)
        return PRICES[FALLBACK_MODEL]
    if on_backup():  # OpenRouter is out of credits (fallback.py)
        return PRICES.get(f"google/{backup_model()}", PRICES[FALLBACK_MODEL])
    given = os.environ.get("TESTNINJA_PRICE_IN"), os.environ.get("TESTNINJA_PRICE_OUT")
    if all(given):
        return float(given[0]), float(given[1])
    return PRICES.get(model_id(), PRICES[FALLBACK_MODEL])


def litellm_model() -> tuple[str, dict]:
    """The model name and extra request options for LiteLLM (also used for screenshots)."""
    if SITE_MODEL:
        return SITE_MODEL["model"], {k: v for k, v in SITE_MODEL.items() if k != "model"}
    provider = os.environ.get("TESTNINJA_MODEL_PROVIDER", "openrouter")
    if provider == "openrouter":
        return f"openrouter/{model_id()}", {"extra_body": {"provider": OPENROUTER_PROVIDER}}
    if provider == "vertex":
        return f"vertex_ai/{model_id().removeprefix('google/')}", {}
    raise ValueError(f"Unknown TESTNINJA_MODEL_PROVIDER: {provider}")


def build_model():
    """The team's own model, else TestNinja's through OpenRouter (default) or Vertex AI (Gemini
    only), chosen by environment. Through OpenRouter, the model moves to Gemini Helium on
    Vertex AI when OpenRouter runs out of credits (fallback.py)."""
    if SITE_MODEL:
        name, extra = litellm_model()
        return LiteLlm(model=name, **extra)
    if os.environ.get("TESTNINJA_MODEL_PROVIDER", "openrouter") == "vertex":
        os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
        return model_id().removeprefix("google/")
    name, extra = litellm_model()
    return fallback_llm(LiteLlm(model=name, **extra))


@dataclass
class CriterionResult:
    position: int
    criterion: str
    status: str
    expected: str
    observed: str
    started_at: float  # offsets into the recording
    at_seconds: float
    attempt: int = 1
    blocker: str | None = None
    steps: list[str] | None = None
    # API calls, checks and saved values made for this criterion (apitools.py).
    api: dict | None = None


@dataclass
class Checklist:
    """What any tester (browser or phone) tracks while it works through the criteria."""
    criteria: list[str]
    recording_started: float = field(default_factory=time.monotonic)
    results: list[CriterionResult] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)
    not_tested: list[dict] = field(default_factory=list)
    # Practical notes for the next tester, added to the team's report page in Confluence.
    next_notes: list[str] = field(default_factory=list)
    # Criterion numbers shown to the agent map to these positions on the ticket.
    positions: list[int] | None = None
    attempt: int = 1
    on_result: Callable[[CriterionResult], Awaitable[None]] | None = None
    last_judged_at: float = 0.0
    # The live step log (live.py) and the screen this tester works on (desktop, firefox, ios).
    steps: StepLog | None = None
    screen: str | None = None
    api: ApiState = field(default_factory=ApiState)
    # The pages the tester saw and the controls it used, for the coverage map (coverage.py).
    pagelog: PageLog | None = None
    # The latest actions in words, for a problem's "how to get there".
    recent_words: list[str] = field(default_factory=list)

    def offset(self) -> float:
        return round(time.monotonic() - self.recording_started, 1)

    def position(self, criterion_number: int) -> int:
        return self.positions[criterion_number - 1] if self.positions else criterion_number

    def current_position(self) -> int | None:
        """The criterion being worked on: the first one in the list without a result."""
        judged = {r.position for r in self.results}
        for i in range(1, len(self.criteria) + 1):
            if self.position(i) not in judged:
                return self.position(i)
        return None

    def step(self, kind: str, text: str, ok: bool | None = None, url: str | None = None,
             detail: dict | None = None) -> None:
        if kind == "action" and text:
            self.recent_words = (self.recent_words + [text])[-12:]
        if self.steps is not None:
            self.steps.add(kind, text, screen=self.screen, position=self.current_position(),
                           at=self.offset(), ok=ok, url=url, detail=detail)


@dataclass
class RunState(Checklist):
    browser: BrowserSandbox | None = None
    # Saved test account password; typed by `type_password`, never shown to the model or logged.
    password: str | None = None
    # Addresses the password may be typed on (the team's own, the account's sign-in page, and
    # the preview unless its link came from a comment). None: no restriction (older backend).
    password_hosts: list[str] | None = None
    # Password typed since the last passed or failed result (see MAX_PASSWORD_TRIES): retrying
    # an account the app rejects only burns the run's steps.
    password_tries: int = 0
    # The app under test; `open_url` stays on its address and the trusted ones.
    preview_url: str | None = None
    # API testing: addresses the tester may call (None: any, an older backend), saved access
    # headers per address (async url -> dict), and values never to show unmasked.
    api_hosts: list[str] | None = None
    access_for: Callable[[str], Awaitable[dict]] | None = None
    secrets: list[str] = field(default_factory=list)
    # Element names from the latest snapshot, to describe actions in words.
    names: dict = field(default_factory=dict)
    # Called after every snapshot with the page's address and tree (the explorer captures each
    # new screen for the app map this way).
    on_page: Callable[[str, str], Awaitable[None]] | None = None


def reporting_tools(state: Checklist) -> list:
    """The tools every tester uses to report: one result per criterion, things it chose not to
    test, and notes for the next tester. Shared by the browser and the phone agents."""

    async def record_result(criterion_number: int, status: str, expected: str,
                            observed: str, blocker: str = "",
                            steps: list[str] | None = None) -> str:
        """Record the result for one acceptance criterion, right after testing it.

        criterion_number: 1-based number of the criterion in the list you were given.
        status: one of "passed", "failed", "could_not_verify".
        expected: what should happen according to the criterion, concretely for this screen.
        observed: what you actually saw; for could_not_verify, what blocked you and how a
        person could unblock it.
        blocker: for could_not_verify only, the blocker in under eight plain words, e.g.
        "feature flag bulk-archive is off" or "sign-in page rejected the account".
        steps: the steps you took for this criterion, as a person would write them to
        reproduce it, one short line each, e.g. ["Add the task \"Buy milk\"",
        "Tap **Archive completed**"]. No element references like @e3.
        """
        if status not in RESULT_STATUSES:
            return f"ERROR: status must be one of {RESULT_STATUSES}"
        if not 1 <= criterion_number <= len(state.criteria):
            return f"ERROR: criterion_number must be 1..{len(state.criteria)}"
        if any(r.position == state.position(criterion_number) for r in state.results):
            return f"Criterion {criterion_number} already has a result; move on."
        failed_checks = state.api.open_failed_checks()
        if status == "passed" and failed_checks:
            c = failed_checks[0]
            return (f"ERROR: check {c['call']} {c['path']} {c['operator']} {c['expected']!r} "
                    f"failed (actual {c['actual']}), so criterion {criterion_number} cannot pass. "
                    "Record it as failed and quote the check, or repeat the check if it was "
                    "wrong.")
        now = state.offset()
        result = CriterionResult(
            state.position(criterion_number), state.criteria[criterion_number - 1], status,
            expected, observed, state.last_judged_at, now, state.attempt,
            blocker.strip() or None,
            [str(x).strip() for x in (steps or []) if str(x).strip()][:12] or None,
            state.api.since_last_result())
        state.last_judged_at = now
        state.results.append(result)
        if status != "could_not_verify" and hasattr(state, "password_tries"):
            state.password_tries = 0
        if state.pagelog is not None:
            state.pagelog.on_result(result.position)
        word = {"passed": "Passed", "failed": "Failed",
                "could_not_verify": "Could not verify"}[status]
        if state.steps is not None:
            state.steps.add("result", word + (f": {blocker.strip()}" if blocker.strip() else ""),
                            screen=state.screen, position=result.position, at=now,
                            ok={"passed": True, "failed": False}.get(status))
        if state.on_result:
            await state.on_result(result)
        return f"Recorded criterion {criterion_number} as {status}."

    async def note_not_tested(what: str, why: str) -> str:
        """Note something you deliberately did not exercise, and why (for the reviewer)."""
        state.not_tested.append({"what": what, "why": why})
        return "Noted."

    async def note_for_next_time(note: str) -> str:
        """Leave one short, practical note for whoever tests this feature next (it goes on the
        team's test report page in Confluence): how to reach the feature, test data that
        worked, a sign-in or loading quirk, a step that is easy to get wrong. Only facts you
        found out in this run and that the testing notes you were given do not already say.
        At most two notes per run; skip it when there is nothing new."""
        text = " ".join((note or "").split())[:300]
        if not text:
            return "Nothing noted."
        if len(state.next_notes) >= 3:
            return "Enough notes for this run."
        if text.lower() not in (n.lower() for n in state.next_notes):
            state.next_notes.append(text)
        return "Noted for next time."

    return [record_result, note_not_tested, note_for_next_time]


def build_agent(state: RunState) -> LlmAgent:
    return LlmAgent(
        name="testninja",
        model=build_model(),
        # A function, not text: ADK fills {placeholders} in text instructions from session
        # state, and the instructions mention {{name}} values literally.
        instruction=fixed(INSTRUCTION),
        tools=[*browser_tools(state), *reporting_tools(state)],
    )


def fixed(text: str):
    """An instruction ADK uses as it is (no state placeholders)."""
    def provide(_ctx) -> str:
        return text
    return provide


def browser_tools(state: RunState) -> list:
    """The tools that drive the browser and call APIs; shared by the tester and the explorer."""
    async def _run(*args: str, shown: list[str] | None = None) -> str:
        state.actions.append({"at": state.offset(), "command": list(shown or args),
                              **({"screen": state.screen} if state.screen else {})})
        words = describe(list(shown or args), state.names)
        try:
            out = await state.browser.browser(*args, log_as=shown)
        except SandboxCommandError as err:
            out = f"ERROR: {err.output[-800:] or err}"
        if state.pagelog is not None and not out.startswith("ERROR"):
            state.pagelog.on_action(list(args), state.current_position())
        if words:
            state.step("action", words, ok=False if out.startswith("ERROR") else None)
        if args and args[0] not in ("snapshot", "get"):
            log.info("<- %s: %s", args[0], " ".join(out.split())[:200])
        return out

    async def snapshot() -> str:
        """Return the current page as an accessibility tree of interactive elements with
        references such as @e3, plus the page title and URL."""
        tree = await _run("snapshot", "-i", "-u")
        state.names = element_names(tree)
        url = await _run("get", "url")
        if state.pagelog is not None and not tree.startswith("ERROR"):
            state.pagelog.on_snapshot(url, tree, position=state.current_position(),
                                      screen=state.screen)
        note = ""
        if state.on_page is not None and not tree.startswith("ERROR"):
            try:
                note = await state.on_page(url, tree) or ""
            except Exception as err:  # the map is a help; the tester goes on
                log.warning("page hook failed: %s", err)
        return f"URL: {url}\n{tree}" + (f"\n\n{note}" if note else "")

    async def click(ref: str) -> str:
        """Click an element. `ref` is a reference from the latest snapshot, e.g. "@e3"."""
        return await _run("click", ref)

    async def fill(ref: str, text: str) -> str:
        """Clear a text field and type `text` into it. `ref` comes from the latest snapshot.
        {{name}} inserts a value saved with save_value or remember_value."""
        if "{{" in text:
            from .apitools import VALUE
            text = VALUE.sub(lambda m: str(state.api.values.get(m.group(1), m.group(0))), text)
        return await _run("fill", ref, text)

    async def press(key: str) -> str:
        """Press a keyboard key on the focused element, e.g. "Enter", "Tab", "Escape"."""
        return await _run("press", key)

    async def double_click(ref: str) -> str:
        """Double-click an element, e.g. to edit an item in place. `ref` from the latest snapshot."""
        return await _run("dblclick", ref)

    async def hover(ref: str) -> str:
        """Move the mouse over an element to reveal hover states, tooltips or menus."""
        return await _run("hover", ref)

    async def drag(source_ref: str, target_ref: str) -> str:
        """Drag one element onto another with a human-like mouse movement (for sortable
        lists, kanban boards, drop zones, sliders)."""
        return await _run("drag", source_ref, target_ref, "--human")

    async def scroll(direction: str = "down", pixels: int = 400, container: str = "") -> str:
        """Scroll the page, or a scrollable container given as a CSS selector.
        direction: "up", "down", "left" or "right"."""
        args = ["scroll", direction, str(pixels)]
        return await _run(*(args + ["--selector", container] if container else args))

    async def select_option(ref: str, value: str) -> str:
        """Choose an option in a dropdown (<select>) by its value or visible label."""
        return await _run("select", ref, value)

    async def open_url(url: str) -> str:
        """Navigate the browser to `url` (only for pages of the app under test)."""
        target = urlparse(url if "://" in url else f"https://{url}").hostname
        preview_host = urlparse(state.preview_url or "").hostname
        if (state.password_hosts is not None and target != preview_host
                and not host_allowed(target, state.password_hosts)):
            return (f"ERROR: {target} is not the app under test, so TestNinja does not open it. "
                    "Stay on the app's own pages; follow links by clicking them.")
        return await _run("open", url)

    async def history(action: str) -> str:
        """Use the browser itself the way people do: action "back" or "forward" (the browser's
        history buttons) or "reload" (refresh the page, for example in the middle of a form)."""
        if action not in ("back", "forward", "reload"):
            return 'ERROR: action must be "back", "forward" or "reload"'
        return await _run(action)

    async def read_text(selector: str) -> str:
        """Return the visible text of an element. `selector` is a reference such as "@e5"
        or a CSS selector such as ".todo-count"."""
        return await _run("get", "text", selector)

    async def computed_style(selector: str, properties: str) -> str:
        """Read computed CSS of the first element matching a CSS selector or containing a text.
        selector: CSS selector such as ".tasks li.done .title", or text:"Buy milk" to find the
        element whose text matches. properties: comma-separated, e.g.
        "text-decoration-line,color,display,visibility,opacity"."""
        import json as _json
        props = [p.strip() for p in properties.split(",") if p.strip()][:8]
        if selector.startswith("text:"):
            needle = selector[5:].strip().strip('"')
            find = ("[...document.querySelectorAll('body *')].reverse().find(e => "
                    f"e.children.length === 0 && e.textContent.trim() === {_json.dumps(needle)})")
        else:
            find = f"document.querySelector({_json.dumps(selector)})"
        script = (f"(() => {{ const e = {find}; if (!e) return 'no element matches'; "
                  f"const s = getComputedStyle(e); return JSON.stringify(Object.fromEntries("
                  f"{_json.dumps(props)}.map(p => [p, s.getPropertyValue(p)]))); }})()")
        return await _run("eval", script)

    async def type_password(ref: str) -> str:
        """Type the saved test account's password into a password field. You never see the
        password; just pass the field's reference from the latest snapshot."""
        if not state.password:
            return "ERROR: this run has no saved password; report could_not_verify if sign-in is needed."
        # The address check and the typing happen back to back, holding the browser: the model
        # often asks for "fill email, type password, click Sign in" in one turn, and the click
        # must not land between the check and the password.
        async with state.browser.lock:
            if state.password_hosts is not None:
                try:
                    page = (await state.browser.browser_locked("get", "url")).strip() \
                        .splitlines()[-1]
                except (SandboxCommandError, IndexError):
                    page = ""
                host = urlparse(page).hostname
                if not host_allowed(host, state.password_hosts):
                    return (f"ERROR: TestNinja does not type the test password on "
                            f"{host or 'this page'}: it is not one of the team's addresses. "
                            "Record could_not_verify for the criteria that need sign-in, with the "
                            f"blocker \"sign-in page {host} is not a trusted address\", and say "
                            f"that a Jira admin can add {host} under Previews in TestNinja "
                            "settings.")
            if state.password_tries >= MAX_PASSWORD_TRIES:
                return (f"ERROR: the password was typed {MAX_PASSWORD_TRIES} times without getting "
                        "anywhere, so the app is not accepting this test account. Stop trying to "
                        "sign in: record could_not_verify for "
                        "every criterion that needs sign-in, with the blocker \"sign-in rejects "
                        "the test account\", and test the rest.")
            state.password_tries += 1
            state.actions.append({"at": state.offset(), "command": ["fill", ref, "***"]})
            try:
                await state.browser.browser_locked("fill", ref, state.password,
                                                   log_as=["fill", ref, "***"])
                if state.pagelog is not None:
                    state.pagelog.on_action(["fill", ref, "***"], state.current_position())
                state.step("action", "Type the test account's password into "
                           + state.names.get(ref, "the password field"))
                return "Password typed."
            except SandboxCommandError:
                return ("ERROR: could not type into that field; take a snapshot and pick the "
                        "password input.")

    from .apitools import api_tools

    async def access_for(url: str) -> dict:
        return await state.access_for(url) if state.access_for else {}

    async def shell(cmd: str, shown: str) -> str:
        return await state.browser.sh(cmd, timeout=60, check=False, log_as=shown)

    apis = api_tools(state, sandbox=state.browser, run_shell=shell, api_hosts=state.api_hosts,
                     password_hosts=state.password_hosts, access_for=access_for,
                     secrets=state.secrets, browser=state.browser)
    return [snapshot, click, double_click, fill, press, hover, drag, scroll, select_option, history,
            open_url, read_text, computed_style, type_password, *apis]


SCREENS = {
    "desktop": "desktop (1440 x 900 window)",
    "firefox": "desktop Firefox (1440 x 900 window)",
    "edge": "desktop Microsoft Edge (1440 x 900 window)",
    "tablet": "tablet (iPad size, 820 x 1180)",
    "phone": "phone (iPhone size, 393 x 852; navigation may sit behind a menu button)",
}
def guidance_parts(g: dict | None) -> list[str]:
    """What the team wrote in Confluence, for the tester to read before starting."""
    if not g:
        return []
    out = []
    if g.get("guide"):
        out.append(f"The team's testing guide (Confluence page \"{g['guide']['title']}\"). "
                   "Follow it unless the criteria or the reviewer say otherwise:\n"
                   + g["guide"]["text"])
    if g.get("notes"):
        out.append("Testing notes from earlier runs and the team, on this feature's test "
                   "report page. Use them to get to the feature faster:\n" + g["notes"])
    if g.get("known"):
        out.append("Known issues the team has listed. Still test the criteria; when a failure "
                   "matches one of these, record it as failed and start `observed` with "
                   "\"Known issue:\":\n" + g["known"])
    for spec in g.get("specs") or []:
        out.append(f"Linked spec page \"{spec['title']}\" (for context on what the feature "
                   "should do; the acceptance criteria decide pass or fail):\n" + spec["text"])
    if out:
        out.append("If you learn something practical that these notes do not say, leave it "
                   "with `note_for_next_time`.")
    else:
        out.append("If you learn something practical about reaching or testing this feature, "
                   "leave it with `note_for_next_time` for the next tester.")
    return out


SMALL_SCREEN = (
    "Judge each criterion as someone on this screen would experience it. If the layout gets in "
    "the way of a step (a control off screen, covered by something else, or too small to use), "
    "record that criterion as failed and say what you saw; do not investigate why. Record each "
    "result as soon as you have it.")


def task_message(preview_url: str, criteria: list[str], *, steering: str | None = None,
                 out_of_scope: list[str] | None = None, retry_notes: list[str] | None = None,
                 viewport: str = "desktop", account: dict | None = None,
                 ticket_summary: str | None = None, ticket_context: str | None = None,
                 guidance: dict | None = None, api_hosts: list[str] | None = None,
                 values: dict | None = None) -> str:
    numbered = "\n".join(f"{i}. {c}" for i, c in enumerate(criteria, 1))
    parts = [f"Preview app: {preview_url}", f"Screen: {SCREENS.get(viewport, viewport)}"
             + (f"\n{SMALL_SCREEN}" if viewport in ("phone", "tablet") else "")]
    if api_hosts:
        parts.append("API calls (api_request) may go to: " + ", ".join(api_hosts[:12]))
    if values:
        parts.append("Values saved earlier in this run, usable as {{name}}: "
                     + ", ".join(f"{k} = {str(v)[:60]}" for k, v in list(values.items())[:12]))
    if ticket_summary or ticket_context:
        parts.append("Ticket: " + (ticket_summary or "")
                     + (f"\nContext from the ticket description:\n{ticket_context}"
                        if ticket_context else ""))
    if account:
        login = [f"Test account \"{account['label']}\": username `{account['username']}`."]
        if account.get("hasPassword"):
            login.append("For the password field call `type_password` with the field's reference; "
                         "you never see the password.")
        if account.get("loginUrl"):
            login.append(f"Sign-in page: {account['loginUrl']}")
        if account.get("notes"):
            login.append(f"Notes from the team: {account['notes']}")
        login.append("If the app asks you to sign in, sign in with this account first. If sign-in "
                     "fails, mark the criteria that need it could_not_verify and name the "
                     "sign-in problem.")
        parts.append("\n".join(login))
    else:
        parts.append("No test account was given for this run. If the app asks you to sign in, do "
                     "not guess or look up credentials, and create an account only if a criterion "
                     "asks for that: mark the criteria that need it "
                     "could_not_verify with the blocker \"needs a signed-in test account\". "
                     "TestNinja then asks the team for one.")
    parts += guidance_parts(guidance)
    parts.append(f"Acceptance criteria:\n{numbered}")
    if out_of_scope:
        parts.append("Out of scope (do not test):\n" + "\n".join(f"- {o}" for o in out_of_scope))
    if steering:
        parts.append(f"Extra instructions from the reviewer:\n{steering}")
    if retry_notes:
        parts.append("This is a second attempt. The first attempt reported:\n"
                     + "\n".join(retry_notes)
                     + "\nStart from a clean state, retest carefully, and report what you see now.")
    parts.append("Test every criterion and record a result for each.")
    return "\n\n".join(parts)
