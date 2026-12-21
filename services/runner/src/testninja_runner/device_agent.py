"""The TestNinja phone tester: an ADK agent that tests acceptance criteria in a mobile app.

The app runs on a Limrun device (devices.py); each tool runs one agent-device command on it.
agent-device reads the screen as an accessibility snapshot with references (@e3) and returns
what changed after each action (--settle), so the model works from compact text, as the browser
agent does with agent-browser. Results go through the same reporting tools as web runs.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from google.adk.agents import LlmAgent

from .agent import Checklist, build_model, fixed, guidance_parts, reporting_tools
from .devices import Device, DeviceSandbox
from .sandbox import SandboxCommandError

log = logging.getLogger("testninja.device_agent")
MAX_OUTPUT = 7000
_REF = re.compile(r"^@e\d+(-s\d+)?$")

INSTRUCTION = """\
You are TestNinja, a careful QA engineer. You test a mobile app build on a cloud device
({device}) against a work item's acceptance criteria, then report one result per criterion.

How to work:
- The app is already open. Call `look` to read the screen: an accessibility tree where each
  element has a reference like @e3 that `tap`, `type_into`, `long_press` and `drag` accept.
  You can also target an element by its label, e.g. label="Add task".
- Actions return what changed on the screen. References from an older screen stop working once
  the screen changes; call `look` again when you need a reference the last answer did not show.
  Use a reference exactly as printed, including any suffix (@e8-s384843).
- The accessibility tree is what the app tells assistive tools, not always everything on screen.
  When something you expect is missing from it (a menu, a custom-drawn control, an image, a
  colour), call `look_at_screen` with a precise question, and `tap_what_you_see` to tap a visible
  control the tree does not list. Judge a criterion by what a person sees; when a control is
  visible but missing from the tree, also say so in `observed` (it is an accessibility problem).
- Test each criterion by doing what a person would do with their fingers, and observe the
  outcome yourself. Never assume a behaviour works because the criterion says it should.
- Use the gesture the app expects: `swipe` on list rows for actions like delete or archive,
  `long_press` for context menus, `drag` to reorder, `pinch` to zoom, `scroll` with "refresh"
  for pull to refresh, `go_back` for the back gesture or button.
- System dialogs (permissions, notifications, "allow paste") sit over the app and block taps:
  read them with `look`, then answer with `system_alert` the way a first-time user would
  ("accept" unless the criterion is about refusing).
- When the keyboard covers what you need, call `hide_keyboard`; on iPhone, `press_enter` usually
  closes it.
- If the app closes or crashes, report the criterion as failed, say the app closed, then call
  `restart_app` before the next criterion.
- Work through the criteria in order. As soon as you finish testing one, call `record_result`
  for it before starting the next (the recording is split per criterion).
- For every criterion call `record_result` exactly once with:
  passed: you performed the steps and saw the expected outcome.
  failed: you performed the steps and saw a different outcome; say what you saw.
  could_not_verify: you could not reach or perform the steps (sign-in wall, missing data, a
  screen that never loads, feature switched off, ambiguous criterion); name the blocker and
  how a person could remove it.
- `expected` is what the criterion says should happen, in concrete terms for this app.
  `observed` must quote what you saw on screen (texts, counts, states), not intentions.
- Write `expected` and `observed` as short Markdown for a reviewer who reads the ticket, not
  the code: quote exact screen text in double quotes ("2 tasks left"), bold the control you
  used (**Add task**), and use a short "- " list when you observed several separate facts.
- Read the ticket context. When it says a feature is behind a feature flag (or not released
  yet) and the feature is missing, report could_not_verify with the blocker
  "feature flag <name> is off", not failed.
- The accessibility tree shows texts, labels, values and states (selected, checked,
  disabled). Colours and exact layout are not in it; when a criterion is only about a colour or
  a pixel detail you cannot read, say so in could_not_verify.
- If you notice something relevant that you deliberately did not exercise (a purchase, a
  destructive account action, a real payment), call `note_not_tested` once for it.
- Be efficient: no more than about ten device actions per criterion.
- People watch the run live. When you start a criterion, and when you notice something that
  matters, say so in one short plain sentence. Don't narrate every tap.

APIs and data behind the screen:
- For a criterion about an API, or to confirm what the app stored or sent (that an order was
  saved, a total), call the API with `api_request` and judge it with `check_response`: status,
  headers and values in the JSON body. Checks are evaluated exactly and shown to reviewers.
- Keep values between steps with `save_value` (from a response) or `remember_value` (from the
  screen), then use {{name}} in later API calls, checks and typed text.
- A criterion with a failed check cannot be recorded as passed: record it as failed and quote
  the check, or re-check if the check itself was wrong.
- Never put tokens or passwords in requests yourself: saved access headers are added
  automatically, and {{password}} stands for the test account password.
- When every criterion has a result, reply with a one-line summary and stop.
"""


@dataclass
class DeviceRunState(Checklist):
    sandbox: DeviceSandbox | None = None
    device: Device | None = None
    password: str | None = None
    # API testing, as for the browser tester (agent.RunState): where calls may go, the
    # addresses the password may be sent to, saved access headers, values never to show.
    api_hosts: list[str] | None = None
    password_hosts: list[str] | None = None
    access_for: Callable[[str], Awaitable[dict]] | None = None
    secrets: list[str] = field(default_factory=list)


def _target(target: str) -> str:
    """A reference (@e3), a selector (label="Add"), or "x y" coordinates, as agent-device
    takes them."""
    t = (target or "").strip()
    if not t:
        raise ValueError("give an element reference such as @e3")
    return t


def element_box(text: str) -> tuple[float, float, float, float] | None:
    """(x, y, width, height) of an element from `get attrs --json`, whatever the key names."""
    import json
    try:
        data = json.loads(text[text.index("{"):]) if "{" in text else {}
    except ValueError:
        return None
    found: list = []

    def walk(node):
        if isinstance(node, dict):
            keys = {k.lower(): v for k, v in node.items()}
            if all(k in keys for k in ("x", "y")) and any(k in keys for k in ("width", "w")):
                found.append((keys["x"], keys["y"], keys.get("width", keys.get("w")),
                              keys.get("height", keys.get("h"))))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(data)
    for x, y, w, h in found:
        try:
            return float(x), float(y), float(w), float(h or 0)
        except (TypeError, ValueError):
            continue
    return None


async def see(png: bytes, question: str) -> str:
    """Ask the configured model about a screenshot (one call, no tools)."""
    import base64

    import litellm

    from .agent import litellm_model
    from .fallback import acompletion
    model, extra = litellm_model()
    image = "data:image/png;base64," + base64.b64encode(png).decode()
    try:
        res = await acompletion(litellm, model, extra, max_tokens=1200, messages=[{
            "role": "user", "content": [{"type": "text", "text": question},
                                        {"type": "image_url", "image_url": {"url": image}}]}])
        return (res.choices[0].message.content or "").strip() or "No answer."
    except Exception as err:  # noqa: BLE001  (looking is a help; the run goes on)
        log.warning("vision call failed: %s", err)
        return f"ERROR: could not look at the screen ({type(err).__name__})."


def device_words(cmd: list[str]) -> str | None:
    """A phone command in words for the live step log; None for reading the screen."""
    if not cmd or cmd[0] in ("snapshot", "screenshot", "get", "logs", "record", "wait"):
        return None
    verb, args = cmd[0], [a for a in cmd[1:] if a != "--settle"]
    target = (args[0] if args else "").replace('label="', "“").rstrip('"')
    target = target + "”" if target.startswith("“") else target
    words = {"press": f"Tap {target}", "fill": f"Type “{args[1][:60]}” into {target}"
             if len(args) > 1 and args[1] != "***" else f"Type into {target}",
             "type": f"Type “{(args[0] if args else '')[:60]}”", "keyboard": f"Keyboard {target}",
             "swipe": f"Swipe {' '.join(args)}", "scroll": f"Scroll {' '.join(args)}",
             "longpress": f"Long-press {target}", "back": "Go back", "open": f"Open {target}",
             "alert": f"System alert: {target}", "orientation": f"Rotate to {target}"}
    return words.get(verb, " ".join([verb, *args])[:100])


def _clip(out: str) -> str:
    out = out.strip()
    return out if len(out) <= MAX_OUTPUT else out[:MAX_OUTPUT] + "\n… (cut; call look again)"


def build_device_agent(state: DeviceRunState) -> LlmAgent:
    sbx, dev = state.sandbox, state.device

    async def _run(*args: str, settle: bool = False, timeout: float = 90,
                   log_as: list[str] | None = None) -> str:
        cmd = list(args) + (["--settle"] if settle else [])
        state.actions.append({"at": state.offset(), "screen": dev.slot,
                              "command": log_as or cmd})
        try:
            out = await sbx.ad(dev, *cmd, timeout=timeout, log_as=log_as)
        except SandboxCommandError as err:
            out = f"ERROR: {err.output[-1500:] or err}"
        words = device_words(log_as or list(args))
        if words:
            state.step("action", words, ok=False if out.startswith("ERROR") else None)
        if args and args[0] not in ("snapshot",):
            log.info("<- %s %s: %s", dev.platform, args[0], " ".join(out.split())[:200])
        return _clip(out)

    async def _target_args(target: str) -> list[str]:
        t = _target(target)
        parts = t.split()
        if len(parts) == 2 and all(p.replace(".", "", 1).isdigit() for p in parts):
            return parts                     # coordinates
        return [t]

    async def look(everything: bool = False) -> str:
        """Read the screen as an accessibility tree. By default only the elements you can act
        on; everything=True also lists static texts and labels (use it to verify what the
        screen says)."""
        return await _run("snapshot", *([] if everything else ["-i"]), timeout=60)

    async def tap(target: str) -> str:
        """Tap an element: a reference from the latest screen (@e3), a selector such as
        label="Add task", or "x y" screen coordinates."""
        return await _run("press", *await _target_args(target), settle=True)

    def _values(text: str) -> str:
        """{{name}} -> a value saved earlier in the run (save_value / remember_value)."""
        from .apitools import VALUE
        return VALUE.sub(lambda m: str(state.api.values.get(m.group(1), m.group(0))), text or "")

    async def type_into(target: str, text: str) -> str:
        """Clear a text field and type `text` into it. `target` is the field's reference.
        {{name}} types a value saved earlier."""
        return await _run("fill", _target(target), _values(text), settle=True)

    async def type_text(text: str) -> str:
        """Type `text` into the field that already has focus, without clearing it. {{name}}
        types a value saved earlier."""
        return await _run("type", _values(text))

    async def press_enter() -> str:
        """Press the keyboard's Enter / Return / Go key (submits a search or a form)."""
        return await _run("keyboard", "enter")

    async def hide_keyboard() -> str:
        """Close the on-screen keyboard. On iPhone this often is not possible directly: use
        `press_enter` (Return / Done) instead."""
        return await _run("keyboard", "dismiss")

    async def _screenshot() -> tuple[bytes, int, int] | str:
        """The screen as PNG bytes and its size in the units taps use."""
        import tempfile
        remote = f"/tmp/look-{dev.platform}.png"
        out = await _run("screenshot", remote, timeout=60)
        if out.startswith("ERROR"):
            return out
        local = tempfile.mktemp(suffix=".png")
        await sbx.download(remote, local)
        data = open(local, "rb").read()   # noqa: SIM115
        width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        m = re.search(r"\((\d+)x(\d+) @", out)       # agent-device prints the tap-unit size
        if m:
            width, height = int(m.group(1)), int(m.group(2))
        return data, width, height

    async def look_at_screen(question: str) -> str:
        """Look at a screenshot of the device and answer a question about what is visible,
        e.g. "Is a menu with Edit and Duplicate open?" or "What colour is the Save button?".
        Use it when the accessibility tree does not show what you need to judge."""
        shot = await _screenshot()
        if isinstance(shot, str):
            return shot
        return await see(shot[0], f"Answer about this {dev.label} screenshot, briefly and "
                                  f"only from what is visible: {question}")

    async def tap_what_you_see(description: str) -> str:
        """Tap a control you can see on screen but that `look` does not list, described in
        words, e.g. "the Duplicate item in the menu at the bottom"."""
        shot = await _screenshot()
        if isinstance(shot, str):
            return shot
        data, width, height = shot
        answer = await see(data, (
            f"Find this on the screenshot: {description}. Reply with JSON only: "
            '{"found": true, "x": <0..1 from the left>, "y": <0..1 from the top>} for its '
            'centre, or {"found": false, "why": "..."}.'))
        m = re.search(r"\{.*\}", answer, re.S)
        try:
            import json
            spot = json.loads(m.group(0)) if m else {}
        except ValueError:
            spot = {}
        if not spot.get("found"):
            return f"Not found on screen: {spot.get('why') or answer[:200]}"
        x, y = round(float(spot["x"]) * width), round(float(spot["y"]) * height)
        return await _run("press", str(x), str(y), settle=True)

    async def scroll(direction: str = "down", until: str = "") -> str:
        """Scroll the screen. direction: "up", "down", "left", "right", "top", "bottom", or
        "refresh" for pull to refresh. until: optionally keep scrolling until an element
        matching this selector (label="Settings") is on screen."""
        args = ["scroll", direction] + (["--until", until] if until else [])
        return await _run(*args, settle=True)

    async def swipe(target: str, direction: str) -> str:
        """Swipe across an element, e.g. a list row to reveal delete or archive. target: the
        element's reference or selector. direction: "left", "right", "up" or "down"."""
        box = element_box(await _run("get", "attrs", _target(target), "--json"))
        if not box:
            return f"ERROR: could not find where {target} is on screen; call look first."
        x, y, w, h = box
        cx, cy = x + w / 2, y + h / 2
        dx = {"left": -0.4 * w, "right": 0.4 * w}.get(direction, 0)
        dy = {"up": -0.4 * h, "down": 0.4 * h}.get(direction, 0)
        if not dx and not dy:
            return "ERROR: direction must be left, right, up or down"
        return await _run("swipe", str(round(cx - dx / 2)), str(round(cy - dy / 2)),
                          str(round(cx + dx)), str(round(cy + dy)), settle=False)

    async def long_press(target: str, milliseconds: int = 1000) -> str:
        """Press and hold an element (context menus, edit modes). `target` as for tap."""
        return await _run("longpress", *await _target_args(target), str(int(milliseconds)),
                          settle=True)

    async def drag(source: str, destination: str) -> str:
        """Hold an element and drag it onto another, e.g. to reorder a list. Both are
        references or selectors from the latest screen."""
        return await _run("gesture", "drag", _target(source), _target(destination))

    async def pinch(scale: float, target: str = "") -> str:
        """Pinch to zoom: scale above 1 zooms in (2.0 doubles), below 1 zooms out (0.5).
        target: optionally the element to pinch on (a map, an image); else the screen centre."""
        return await _run("gesture", "pinch", str(scale),
                          *([_target(target)] if target else []))

    async def go_back() -> str:
        """Go back one screen (the Android back button, or the iOS back button or edge swipe)."""
        return await _run("back", settle=True)

    async def system_alert(action: str = "accept", button: str = "") -> str:
        """Answer a system dialog over the app (permissions, notifications). action: "get" to
        read it, "accept" or "dismiss". button: optionally the exact label of the button to
        press instead, e.g. "Allow Once"."""
        if button:
            return await _run("press", f'label="{button}"', settle=True)
        return await _run("alert", action if action in ("get", "accept", "dismiss") else "get")

    async def open_link(url: str) -> str:
        """Open a deep link or universal link in the app under test, e.g. myapp://orders/42.
        When testing a website in Safari, open a page of that site."""
        if dev.web_url:
            from urllib.parse import urlparse
            if urlparse(url).hostname != urlparse(dev.web_url).hostname:
                return "ERROR: stay on the website under test; follow links by tapping them."
            return await _run("open", url, timeout=120)
        if dev.app_id:
            return await _run("open", dev.app_id, url, timeout=120)
        return await _run("open", url, timeout=120)

    async def rotate(orientation: str) -> str:
        """Rotate the device: "portrait", "landscape-left" or "landscape-right"."""
        return await _run("orientation", orientation)

    async def restart_app() -> str:
        """Close and reopen the app under test (after a crash, or to start from a clean
        launch). The app's saved data stays."""
        if dev.web_url:
            return await _run("open", dev.web_url, timeout=180)
        if not dev.app_id:
            return "ERROR: this run does not know the app's id."
        return await _run("open", dev.app_id, "--relaunch", timeout=180)

    async def wait_for_text(text: str, seconds: int = 10) -> str:
        """Wait until `text` appears on screen (for loading screens and slow networks)."""
        return await _run("wait", "text", text, str(int(seconds) * 1000),
                          timeout=int(seconds) + 30)

    async def type_password(target: str) -> str:
        """Type the saved test account's password into a password field. You never see the
        password; pass the field's reference from the latest screen."""
        if not state.password:
            return ("ERROR: this run has no saved password; report could_not_verify if "
                    "sign-in is needed.")
        try:
            await sbx.ad(dev, "fill", _target(target), state.password,
                         log_as=["fill", target, "***"])
            state.actions.append({"at": state.offset(), "screen": dev.slot,
                                  "command": ["fill", target, "***"]})
            state.step("action", "Type the test account's password")
            return "Password typed."
        except SandboxCommandError:
            return "ERROR: could not type into that field; call look and pick the password field."

    from .apitools import api_tools

    async def access_for(url: str) -> dict:
        return await state.access_for(url) if state.access_for else {}

    async def shell(cmd: str, shown: str) -> str:
        return await sbx.sh(cmd, timeout=60, check=False, log_as=shown)

    apis = api_tools(state, sandbox=sbx, run_shell=shell, api_hosts=state.api_hosts,
                     password_hosts=state.password_hosts, access_for=access_for,
                     secrets=state.secrets)
    return LlmAgent(
        name="testninja_device",
        model=build_model(),
        # A function, not text: ADK would read {{name}} in the text as a state variable.
        instruction=fixed(INSTRUCTION.replace("{device}", dev.label)),
        tools=[look, look_at_screen, tap, tap_what_you_see, type_into, type_text, press_enter,
               hide_keyboard, scroll, swipe,
               long_press, drag, pinch, go_back, system_alert, open_link, rotate, restart_app,
               wait_for_text, type_password, *apis, *reporting_tools(state)],
    )


def device_task_message(device: Device, app: dict, criteria: list[str], *,
                        steering: str | None = None, out_of_scope: list[str] | None = None,
                        retry_notes: list[str] | None = None, account: dict | None = None,
                        ticket_summary: str | None = None, ticket_context: str | None = None,
                        guidance: dict | None = None, api_hosts: list[str] | None = None) -> str:
    numbered = "\n".join(f"{i}. {c}" for i, c in enumerate(criteria, 1))
    name = app.get("name") or app.get("appId") or "the app"
    version = f" {app['version']}" if app.get("version") else ""
    if app.get("webUrl"):
        parts = [f"Website under test: {app['webUrl']}, open in Safari (the real iPhone "
                 "browser). This run checks that the site works in Safari: the page is the "
                 "app; Safari's own address bar and toolbar are not under test. Use `open_link` "
                 "to go to another page of the same site.",
                 f"Device: {device.label}"]
    else:
        parts = [f"App under test: {name}{version} ({app.get('appId') or 'id unknown'})",
                 f"Device: {device.label}"]
    if ticket_summary or ticket_context:
        parts.append("Ticket: " + (ticket_summary or "")
                     + (f"\nContext from the ticket description:\n{ticket_context}"
                        if ticket_context else ""))
    if account:
        login = [f"Test account \"{account['label']}\": username `{account['username']}`."]
        if account.get("hasPassword"):
            login.append("For the password field call `type_password` with the field's "
                         "reference; you never see the password.")
        if account.get("notes"):
            login.append(f"Notes from the team: {account['notes']}")
        login.append("If the app asks you to sign in, sign in with this account first. If "
                     "sign-in fails, mark the criteria that need it could_not_verify and name "
                     "the sign-in problem.")
        parts.append("\n".join(login))
    parts += guidance_parts(guidance)
    if api_hosts:
        parts.append("API calls (api_request) may go to: " + ", ".join(api_hosts[:12]))
    parts.append(f"Acceptance criteria:\n{numbered}")
    if out_of_scope:
        parts.append("Out of scope (do not test):\n" + "\n".join(f"- {o}" for o in out_of_scope))
    if steering:
        parts.append(f"Extra instructions from the reviewer:\n{steering}")
    if retry_notes:
        parts.append("This is a second attempt. The first attempt reported:\n"
                     + "\n".join(retry_notes)
                     + "\nThe app was restarted. Retest carefully and report what you see now.")
    parts.append("Test every criterion and record a result for each.")
    return "\n\n".join(parts)
