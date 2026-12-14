"""The TestNinja test agent: an ADK agent that tests acceptance criteria in a real browser.

The browser lives in a Daytona sandbox (see sandbox.py). Each tool runs one
agent-browser command there. The agent records one result per criterion; the
time of each result is kept relative to the start of the recording, so the video
can be chaptered by criterion.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm

from .sandbox import BrowserSandbox, SandboxCommandError

RESULT_STATUSES = ("passed", "failed", "could_not_verify")

INSTRUCTION = """\
You are TestNinja, a careful QA engineer. You test a pull request's preview app in a real
browser against the ticket's acceptance criteria, then report one result per criterion.

How to work:
- The browser is already open on the preview app. Call `snapshot` to see the page as an
  accessibility tree; elements have references like @e3 that `click` and `fill` accept.
- Take a fresh snapshot after every action that changes the page; references can change.
- Test each criterion by doing what a user would do, and observe the outcome yourself.
  Never assume a behaviour works because the code or the criterion says it should.
- Work through the criteria in order. As soon as you finish testing one, call
  `record_result` for it before starting the next (the recording is split per criterion).
- For every criterion call `record_result` exactly once with:
  passed: you performed the steps and saw the expected outcome.
  failed: you performed the steps and saw a different outcome; say what you saw.
  could_not_verify: you could not reach or perform the steps (login wall, missing data,
  broken page, ambiguous criterion); say what blocked you.
- Evidence must quote what you observed on the page (texts, counts, states), not intentions.
- Act like a real user: hover over menus and tooltips, drag items where the UI is
  drag-and-drop, scroll to reach content, double-click to edit in place.
- Be efficient: no more than about eight browser actions per criterion.
- When every criterion has a result, reply with a one-line summary and stop.
"""


def build_model():
    """Gemini through OpenRouter (default) or Vertex AI, chosen by environment."""
    name = os.environ.get("TESTNINJA_MODEL", "gemini-4-hydrogen")
    provider = os.environ.get("TESTNINJA_MODEL_PROVIDER", "openrouter")
    if provider == "openrouter":
        return LiteLlm(model=f"openrouter/google/{name}")
    if provider == "vertex":
        os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
        return name
    raise ValueError(f"Unknown TESTNINJA_MODEL_PROVIDER: {provider}")


@dataclass
class CriterionResult:
    criterion: str
    status: str
    observed: str
    at_seconds: float  # offset into the recording


@dataclass
class RunState:
    browser: BrowserSandbox
    criteria: list[str]
    recording_started: float = field(default_factory=time.monotonic)
    results: list[CriterionResult] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)

    def offset(self) -> float:
        return round(time.monotonic() - self.recording_started, 1)


def build_agent(state: RunState) -> LlmAgent:
    async def _run(*args: str) -> str:
        state.actions.append({"at": state.offset(), "command": list(args)})
        try:
            return await state.browser.browser(*args)
        except SandboxCommandError as err:
            return f"ERROR: {err.output[-800:] or err}"

    async def snapshot() -> str:
        """Return the current page as an accessibility tree of interactive elements with
        references such as @e3, plus the page title and URL."""
        tree = await _run("snapshot", "-i")
        return f"URL: {await _run('get', 'url')}\n{tree}"

    async def click(ref: str) -> str:
        """Click an element. `ref` is a reference from the latest snapshot, e.g. "@e3"."""
        return await _run("click", ref)

    async def fill(ref: str, text: str) -> str:
        """Clear a text field and type `text` into it. `ref` comes from the latest snapshot."""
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
        return await _run("open", url)

    async def read_text(selector: str) -> str:
        """Return the visible text of an element. `selector` is a reference such as "@e5"
        or a CSS selector such as ".todo-count"."""
        return await _run("get", "text", selector)

    async def record_result(criterion_number: int, status: str, observed: str) -> str:
        """Record the result for one acceptance criterion.

        criterion_number: 1-based number of the criterion in the list you were given.
        status: one of "passed", "failed", "could_not_verify".
        observed: what you actually saw on the page that supports the status.
        """
        if status not in RESULT_STATUSES:
            return f"ERROR: status must be one of {RESULT_STATUSES}"
        if not 1 <= criterion_number <= len(state.criteria):
            return f"ERROR: criterion_number must be 1..{len(state.criteria)}"
        state.results.append(CriterionResult(
            state.criteria[criterion_number - 1], status, observed, state.offset()))
        await _run("screenshot", f"/tmp/criterion-{criterion_number}.png")
        return f"Recorded criterion {criterion_number} as {status}."

    return LlmAgent(
        name="testninja",
        model=build_model(),
        instruction=INSTRUCTION,
        tools=[snapshot, click, double_click, fill, press, hover, drag, scroll, select_option,
               open_url, read_text, record_result],
    )


def task_message(preview_url: str, criteria: list[str]) -> str:
    numbered = "\n".join(f"{i}. {c}" for i, c in enumerate(criteria, 1))
    return (f"Preview app: {preview_url}\n\nAcceptance criteria:\n{numbered}\n\n"
            "Test every criterion and record a result for each.")
