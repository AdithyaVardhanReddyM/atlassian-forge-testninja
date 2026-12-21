"""Runner entry point: one process tests one run, then exits.

Started as a Cloud Run Job execution (or a local subprocess) with three environment values:
TESTNINJA_RUN_ID, TESTNINJA_RUN_TOKEN and TESTNINJA_BACKEND_URL. It asks the backend for the
run's inputs, tests every criterion in a Daytona browser, uploads the evidence to Cloud
Storage, and reports each result as soon as it is judged so the ticket updates live.

The runner has no database access; everything goes through the backend's /runner routes.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[4] / ".env")

from google.adk.agents.run_config import RunConfig  # noqa: E402
from google.adk.runners import InMemoryRunner  # noqa: E402
from google.genai import types  # noqa: E402

from .access import wait_until_ready  # noqa: E402
from .agent import CriterionResult, RunState, build_agent, task_message  # noqa: E402
from .apitools import secret_values  # noqa: E402
from .capture import after_criterion, masker, start_network, stop_network, summarise_failures  # noqa: E402
from .clips import make_clips  # noqa: E402
from .coverage import PageLog  # noqa: E402
from .live import StepLog, frames_to_video, record_frames, start_relay  # noqa: E402
from .sandbox import ENGINES, BrowserSandbox, SandboxCommandError, open_browser_sandbox  # noqa: E402

APP_SCREENS = ("android", "ios")
# Web screens on other browsers: each browser runs in its own sandbox, at the same time as the
# others. Safari runs on a cloud iPhone (mobile.py), as the real Safari.
ENGINE_OF = {"firefox": "firefox", "edge": "edge"}
SAFARI = "safari"

log = logging.getLogger("testninja.runner")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BUCKET = os.environ.get("TESTNINJA_EVIDENCE_BUCKET", "testninja-evidence-testninjs")
VIEWPORTS = {"desktop": (1440, 900), "tablet": (820, 1180), "phone": (393, 852)}
# Phones and tablets get the device's size and user agent (see use_screen).
DEVICES = {"phone": "iPhone 16", "tablet": "iPad"}
VIDEO_SIZE = VIEWPORTS["desktop"]   # the joined recording's frame
LETTERBOX = "0xD8D8D4"              # around a phone or tablet in the joined recording
# Price per million tokens on the configured model (OpenRouter list price), for cost limits.
from .agent import model_id, model_prices  # noqa: E402

PRICE_IN, PRICE_OUT = model_prices()
MAX_COST_USD = float(os.environ.get("TESTNINJA_MAX_COST_USD", "1.50"))
RUN_DEADLINE_S = float(os.environ.get("TESTNINJA_RUN_DEADLINE_S", str(20 * 60)))


class Backend:
    def __init__(self, base: str, run_id: str, token: str):
        self.base, self.run_id = base.rstrip("/"), run_id
        self.http = httpx.AsyncClient(timeout=30, headers={"Authorization": f"Bearer {token}"})
        self.cancelled = False
        self._access: dict = {}

    async def inputs(self) -> dict:
        r = await self.http.get(f"{self.base}/runner/runs/{self.run_id}")
        r.raise_for_status()
        return r.json()

    async def site_model(self) -> dict | None:
        """The team's own model as LiteLLM options, or None for TestNinja's (also when the
        backend is older and has no such route)."""
        r = await self.http.get(f"{self.base}/runner/runs/{self.run_id}/model")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        own = r.json()
        if not own.get("model"):
            return None
        return {"model": own["model"], "api_key": own["apiKey"],
                **({"api_base": own["apiBase"]} if own.get("apiBase") else {})}

    async def password(self) -> str | None:
        r = await self.http.get(f"{self.base}/runner/runs/{self.run_id}/secret")
        return r.json().get("password") if r.status_code == 200 else None

    async def access_headers(self) -> dict:
        """Headers that get past the preview's protection; {} when none are saved (or the
        backend is older and has no such route)."""
        try:
            r = await self.http.get(f"{self.base}/runner/runs/{self.run_id}/access")
            return (r.json().get("headers") or {}) if r.status_code == 200 else {}
        except (httpx.HTTPError, ValueError) as err:
            log.warning("could not read preview access: %s", err)
            return {}

    async def access_for(self, url: str) -> dict:
        """Saved access headers for an API address of the team's app ({} when none)."""
        host = (url.split("://", 1)[-1].split("/", 1)[0]).lower()
        if host in self._access:
            return self._access[host]
        try:
            r = await self.http.get(f"{self.base}/runner/runs/{self.run_id}/access",
                                    params={"url": url})
            headers = (r.json().get("headers") or {}) if r.status_code == 200 else {}
        except (httpx.HTTPError, ValueError):
            headers = {}
        self._access[host] = headers
        return headers

    async def compare(self) -> dict:
        """The address pages are compared with (the pull request's target branch, or the team's
        staging address) and its access headers; {} when there is none."""
        try:
            r = await self.http.get(f"{self.base}/runner/runs/{self.run_id}/compare", timeout=90)
            return r.json() if r.status_code == 200 else {}
        except (httpx.HTTPError, ValueError) as err:
            log.warning("could not read the compared address: %s", err)
            return {}

    async def frame(self, screen: str, jpeg: bytes) -> None:
        """The newest picture of a phone's screen, for the live view."""
        try:
            await self.http.post(f"{self.base}/runner/runs/{self.run_id}/frame/{screen}",
                                 content=jpeg, headers={"Content-Type": "image/jpeg"})
        except httpx.HTTPError as err:
            log.debug("frame not sent: %s", err)

    async def event(self, **payload) -> None:
        for attempt in range(3):
            try:
                r = await self.http.post(f"{self.base}/runner/runs/{self.run_id}/events",
                                         json=payload)
                r.raise_for_status()
                if r.json().get("cancelled"):
                    self.cancelled = True
                return
            except httpx.HTTPError as err:
                log.warning("event %s failed (attempt %d): %s", payload.get("type"), attempt, err)
                await asyncio.sleep(2 * (attempt + 1))


class Evidence:
    """Uploads files to the evidence bucket under the run's prefix."""

    def __init__(self, prefix: str):
        from google.cloud import storage
        self.prefix = prefix
        self.bucket = storage.Client().bucket(BUCKET)

    async def upload(self, local: str, name: str, content_type: str) -> str:
        path = f"{self.prefix}/{name}"
        blob = self.bucket.blob(path)
        await asyncio.to_thread(blob.upload_from_filename, local, content_type=content_type)
        return path


async def run_agent_pass(state: RunState, message: str, max_calls: int, usage: dict,
                         build=build_agent) -> None:
    """One agent pass over some criteria. `build` makes the agent for the state: the browser
    agent, or the phone agent (device_agent.build_device_agent)."""
    runner = InMemoryRunner(agent=build(state), app_name="testninja")
    session = await runner.session_service.create_session(app_name="testninja", user_id="runner")
    async for event in runner.run_async(
            user_id="runner", session_id=session.id,
            new_message=types.Content(role="user", parts=[types.Part(text=message)]),
            run_config=RunConfig(max_llm_calls=max_calls)):
        if event.usage_metadata:
            usage["modelCalls"] += 1
            usage["tokensIn"] += event.usage_metadata.prompt_token_count or 0
            usage["tokensOut"] += (event.usage_metadata.candidates_token_count or 0) + \
                (event.usage_metadata.thoughts_token_count or 0)
            usage["costUsd"] = round(usage["tokensIn"] / 1e6 * PRICE_IN
                                     + usage["tokensOut"] / 1e6 * PRICE_OUT, 4)
            cap = usage.get("capUsd", MAX_COST_USD)
            if usage["costUsd"] > cap:
                usage["limitHit"] = f"spending limit of ${cap:.2f} reached"
                return
        for part in (event.content.parts if event.content else []):
            if part.function_call:
                log.info("-> %s(%s)", part.function_call.name,
                         json.dumps(dict(part.function_call.args or {}))[:160])
            elif part.text and not part.thought:
                log.info("says: %s", part.text[:300])
                if hasattr(state, "step"):
                    state.step("say", part.text.strip()[:400])


async def use_screen(browser: BrowserSandbox, screen: str) -> None:
    """Size the browser for a screen. Phones and tablets take the device's user agent and size,
    at pixel ratio 1: agent-browser's recording loses clicks at any higher ratio, which also
    turns off the device's touch emulation. The next navigation applies it all."""
    w, h = VIEWPORTS.get(screen, VIEWPORTS["desktop"])
    device = DEVICES.get(screen)
    if device:
        try:
            await browser.browser("set", "device", device)
        except SandboxCommandError as err:
            log.warning("device %s not available (%s); sizing the window only", device, err)
    await browser.browser("set", "viewport", str(w), str(h), "1", check=False)


async def video_seconds(browser: BrowserSandbox, path: str) -> float | None:
    out = await browser.sh(f"ffprobe -v error -show_entries format=duration -of csv=p=0 {path}",
                           check=False)
    try:
        return float(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


async def join_recordings(browser: BrowserSandbox, parts: list[str], out: str) -> None:
    """One video from the recordings of each screen: every part fitted into the desktop
    frame (a phone stands upright in the middle), in the order they were tested."""
    if len(parts) == 1:
        await browser.sh(f"mv {parts[0]} {out}")
        return
    w, h = VIDEO_SIZE
    inputs = " ".join(f"-i {p}" for p in parts)
    fit = ";".join(
        f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={LETTERBOX},setsar=1,fps=25[v{i}]"
        for i in range(len(parts)))
    joined = "".join(f"[v{i}]" for i in range(len(parts)))
    await browser.sh(
        f"ffmpeg -v error -y {inputs} -filter_complex "
        f"\"{fit};{joined}concat=n={len(parts)}:v=1:a=0[out]\" -map \"[out]\" "
        f"-c:v libvpx -b:v 1500k -deadline realtime -cpu-used 8 {out}", timeout=600)


async def within(coro, seconds: float, usage: dict) -> bool:
    """Run one agent pass, stopping it at the run's time limit. The run then still stops its
    recording and uploads the evidence gathered so far. Returns False when the pass used up
    its model calls."""
    try:
        await asyncio.wait_for(coro, timeout=max(seconds, 10))
    except TimeoutError:
        usage["limitHit"] = "run time limit reached"
    except Exception as err:
        # ADK raises when a pass uses up its model calls. That ends this pass only: what it
        # did not reach is reported as not reached, and the next screen still runs.
        if type(err).__name__ != "LlmCallsLimitExceededError":
            raise
        log.info("step limit reached: %s", err)
        return False
    return True


def screen_groups(criteria: list[dict], default: str) -> list[tuple[str, list[dict]]]:
    """Criteria grouped by screen, in the order the backend listed them."""
    groups: dict[str, list[dict]] = {}
    for c in criteria:
        groups.setdefault(c.get("screen") or default, []).append(c)
    return list(groups.items())


async def test_run(backend: Backend) -> None:
    inputs = await backend.inputs()
    if inputs["state"] not in ("queued", "running"):
        log.info("run is %s; nothing to do", inputs["state"])
        return
    global PRICE_IN, PRICE_OUT
    from .agent import use_site_model
    use_site_model(await backend.site_model())
    PRICE_IN, PRICE_OUT = model_prices()
    if inputs.get("purpose") == "explore":
        from .explore import explore_run
        await explore_run(backend, inputs)
        return
    if inputs.get("purpose") == "map":
        from .mapper import map_run
        await map_run(backend, inputs)
        return
    if inputs.get("purpose") == "design":
        await design_run(backend, inputs)
        return
    if inputs.get("purpose") == "ai":
        from .aichat import ai_run
        await ai_run(backend, inputs)
        return
    viewport = inputs.get("viewport") or "desktop"
    screen_of = lambda c: c.get("screen") or viewport  # noqa: E731
    # One browser per engine and place: Chrome from Germany is its own sandbox, beside Chrome
    # from Japan (exits.py).
    by_engine: dict[tuple[str, str | None], list[dict]] = {}
    app, safari = [], []
    for c in inputs["criteria"]:
        sc = screen_of(c)
        if sc in APP_SCREENS:
            app.append(c)
        elif sc == SAFARI:
            safari.append(c)
        else:
            by_engine.setdefault((ENGINE_OF.get(sc, "chrome"), c.get("place")), []).append(c)
    places = {p["id"]: p for p in inputs.get("places") or []}
    # The main recording is Chrome's from the run's first place (or its only Chrome).
    chrome_places = [pl for eng, pl in by_engine if eng == "chrome"]
    main_place = next((p for p in [*places, None] if p in chrome_places), None) \
        if chrome_places else None
    account = inputs.get("account")
    password = await backend.password() if account and account.get("hasPassword") else None
    evidence = Evidence(inputs["evidencePrefix"])
    # The spending limit is per screen and place: a run on six browsers, or from two
    # countries, may spend what six or two single runs would.
    tested = {(screen_of(c), c.get("place")) for c in inputs["criteria"]}
    usage = {"modelCalls": 0, "tokensIn": 0, "tokensOut": 0, "costUsd": 0.0,
             "browserActions": 0, "capUsd": MAX_COST_USD * max(1, len(tested))}
    model = model_id()
    await backend.event(type="started", model=model)
    t0 = time.monotonic()
    steps = StepLog(backend)
    steps.start()

    # Every browser and every phone runs at the same time, each in its own sandbox.
    jobs = [test_web(backend, inputs, items, usage, evidence, password, t0, engine=engine,
                     steps=steps, place=places.get(pl) if pl else None,
                     main=engine == "chrome" and pl == main_place)
            for (engine, pl), items in by_engine.items()]
    if app:
        from .mobile import test_apps
        jobs.append(test_apps(backend, inputs, app, usage, evidence, password, t0, steps=steps))
    if safari:
        from .mobile import test_apps
        jobs.append(test_apps(backend, inputs, safari, usage, evidence, password, t0,
                              steps=steps, web_url=inputs.get("previewUrl")))
    try:
        parts = await asyncio.gather(*jobs, return_exceptions=True)
    finally:
        await steps.close()
    lists = ("notTested", "actions", "nextNotes", "network", "console", "vitals",
             "browserRecordings", "deviceRecordings", "appProblems", "pages", "coverage",
             "_captures", "designs", "places", "reviews")
    ev: dict = {k: [] for k in lists}
    for part in parts:
        if isinstance(part, BaseException):
            log.error("part of the run failed: %r", part)
            ev.setdefault("agentNotes", f"Part of the run stopped: {type(part).__name__}: "
                                        f"{str(part)[:300]}")
            continue
        for key, value in part.items():
            if key in lists:
                ev[key] += value or []
            elif isinstance(value, dict) and isinstance(ev.get(key), dict):
                ev[key].update(value)                 # clips, device labels
            elif value is not None:
                ev.setdefault(key, value)
    ev["actions"] = sorted(ev["actions"], key=lambda a: a.get("at", 0))[-400:]
    ev["nextNotes"] = ev["nextNotes"][:3]
    ev["network"] = ev["network"][-1200:]
    ev["console"] = ev["console"][-400:]
    ev["failedRequests"], ev["consoleErrors"] = summarise_failures(ev["network"], ev["console"])
    # The screens each check was judged on: pictures for the app map, and the same check on two
    # platforms compared side by side.
    captures = ev.pop("_captures", [])
    ev["captures"] = [{k: c.get(k) for k in ("url", "screen", "imagePath", "width", "height",
                                             "title", "elements", "place")}
                      for c in captures if c.get("url") and c.get("imagePath")]
    if inputs.get("platformChecks") and captures and not backend.cancelled:
        from .platforms import compare_pairs
        try:
            ev["platforms"] = await compare_pairs(captures, usage)
        except Exception as err:  # the results stand without the comparison
            log.warning("platform comparison failed: %s", err)
    for key in ("designs", "places", "reviews"):
        if not ev[key]:
            ev.pop(key)
    if usage.get("limitHit"):
        ev["agentNotes"] = f"Stopped early: {usage['limitHit']}."
    usage["browserActions"] = len(ev["actions"])
    if all(isinstance(p, BaseException) for p in parts) and parts:
        raise parts[0]
    await backend.event(type="finished", usage=usage, evidence=ev)
    log.info("finished in %.0fs, cost $%.3f", time.monotonic() - t0, usage["costUsd"])


def network_segments(rows: list[dict], segments: list[dict]) -> list[dict]:
    """Place each request on the run's video timeline (`at`) and on the criterion whose window
    it fell in (`position`). `segments` are the screens tested in this browser, each with the
    wall-clock time its recording started and where it begins in the joined video."""
    out = []
    for r in rows:
        t = r.get("t") or 0
        seg = None
        for s in segments:
            if t and t >= s["epoch"] - 2000:
                seg = s
        at = round((t - seg["epoch"]) / 1000 + seg["base"], 1) if seg and t else None
        pos = None
        if at is not None and seg:
            for start, end, p in seg["windows"]:
                if start - 0.5 <= at <= end + 0.5:
                    pos = p
                    break
        out.append({**r, "at": at, "position": pos,
                    "screen": seg["screen"] if seg else (segments[0]["screen"] if segments
                                                          else None)})
    return out


async def test_web(backend: Backend, inputs: dict, criteria: list[dict], usage: dict,
                   evidence: Evidence, password: str | None, t0: float, *,
                   engine: str = "chrome", steps: StepLog | None = None,
                   place: dict | None = None, main: bool | None = None) -> dict:
    """Test the criteria on web screens in one browser (Chrome, Edge or Firefox) in its own
    Daytona sandbox; returns the evidence. The main Chrome's recording is the run's main
    recording; the other browsers each add one to `browserRecordings`. With `place`, the
    browser reaches the app from that country (exits.py) and takes its language and time zone;
    everything it logs is marked with the place (screen "desktop@de")."""
    main = (engine == "chrome") if main is None else main
    pid = (place or {}).get("id")
    slot = (lambda sc: f"{sc}@{pid}") if pid else (lambda sc: sc)  # noqa: E731
    preview, viewport = inputs["previewUrl"], inputs.get("viewport") or "desktop"
    groups = screen_groups(criteria, viewport)
    account = inputs.get("account")
    headers = await backend.access_headers()
    password_hosts = inputs.get("passwordHosts")
    api_hosts = inputs.get("apiHosts")
    secrets = secret_values(headers, password)
    mask = masker(secrets)
    browser: BrowserSandbox = await open_browser_sandbox(
        run_id=f"{backend.run_id[:8]}-{engine}" + (f"-{pid.replace(':', '')[:10]}" if pid else ""))
    browser.env.update(ENGINES.get(engine, {}))
    browser.env["AGENT_BROWSER_STREAM_PORT"] = "9223"
    workdir = Path(tempfile.mkdtemp(prefix="testninja-"))
    frames_dir = "/tmp/frames" if engine == "firefox" else None
    # A preset's language and colour scheme: Chromium starts with the language (navigator
    # language and Accept-Language), and the page is asked for dark or light colours. A place
    # brings its own language when the preset sets none.
    locale, scheme = inputs.get("locale") or (place or {}).get("locale"), inputs.get("colorScheme")
    reached = None
    if place:
        from .exits import use_place
        if steps:
            steps.add("place", f"Reaching the app from {place.get('label') or place['name']}",
                      screen=slot(groups[0][0]))
        reached = await use_place(browser, place, engine)
        if not reached.get("ok"):
            for c in criteria:
                await backend.event(type="result", position=c["position"],
                                    status="could_not_verify", expected=c["text"],
                                    observed=reached["problem"], blocker=reached["problem"],
                                    attempts=1)
            try:
                await browser.delete()
            except Exception as err:  # noqa: BLE001
                log.warning("sandbox delete failed: %s", err)
            return {"places": [{**reached, "label": place.get("label")}]}
        if steps:
            seen = reached.get("seen") or {}
            steps.add("place", f"Websites see this browser in {seen.get('country') or '?'}"
                      f" (Cloudflare {seen.get('colo') or '?'}), time zone "
                      f"{place.get('timezone') or 'unchanged'}", screen=slot(groups[0][0]))
    if locale:
        if engine != "firefox":          # Firefox takes no launch flags from agent-browser
            browser.env["AGENT_BROWSER_ARGS"] = f"--lang={locale}\n--accept-lang={locale}"
        headers = {**headers, "Accept-Language": f"{locale},{locale.split('-')[0]};q=0.9"}
    if scheme in ("dark", "light"):
        browser.env["AGENT_BROWSER_COLOR_SCHEME"] = scheme

    async def open_preview() -> None:
        # Access headers go to the preview's own address only, for the whole run.
        args = ["open", preview] + (["--headers", json.dumps(headers)] if headers else [])
        await browser.browser(*args, timeout=60, log_as=["open", preview] + (
            ["--headers", "<access>"] if headers else []))

    try:
        await use_screen(browser, groups[0][0])
        if scheme in ("dark", "light"):
            await browser.browser("set", "media", scheme, check=False)
        # Wait until the preview answers (a fresh deploy can take a minute), and stop with a
        # plain reason when a login wall or an IP allowlist is in the way.
        blocker = await wait_until_ready(browser, preview, headers)
        har = False
        if not blocker:
            har = await start_network(browser, engine)
            try:
                await open_preview()
            except SandboxCommandError as err:
                blocker = (f"The preview address did not load ({err.output[-200:].strip()}). "
                           "Check that the preview is deployed and reachable from the internet.")
        if blocker:
            for c in criteria:
                await backend.event(type="result", position=c["position"],
                                    status="could_not_verify", expected=c["text"],
                                    observed=blocker, blocker=blocker, attempts=1)
            return {}
        live = await start_relay(browser, record_dir=frames_dir)
        if live:
            await backend.event(type="live", screen=slot(engine), url=live)

        console: list[dict] = []
        vitals: list[dict] = []
        current_screen = {"name": groups[0][0]}
        # The pages of the app the tester was on, per screen, for the visual and accessibility
        # checks after the criteria (pages.py).
        visited: dict[str, list[str]] = {}

        async def report(result: CriterionResult) -> None:
            shot = f"/tmp/criterion-{result.position}-{result.attempt}.png"
            path = None
            local = None
            try:
                await browser.browser("screenshot", shot)
                local = workdir / Path(shot).name
                await browser.download(shot, str(local))
                path = await evidence.upload(str(local), f"criterion-{result.position}.png",
                                             "image/png")
            except Exception as err:  # a missing screenshot must not lose the result
                log.warning("screenshot failed: %s", err)
            if path and local:
                await keep_capture(browser, captures, result, local, path,
                                   current_screen["name"], engine, place=place)
            blocker = (result.blocker or result.observed) \
                if result.status == "could_not_verify" else None
            await backend.event(type="result", position=result.position, status=result.status,
                                expected=result.expected, observed=result.observed,
                                blocker=blocker, attempts=result.attempt,
                                startedAt=result.started_at, judgedAt=result.at_seconds,
                                screenshotPath=path, steps=result.steps, api=result.api)
            messages, vital, page_url = await after_criterion(
                browser, engine=engine, position=result.position, at=result.at_seconds,
                screen=slot(current_screen["name"]), mask=mask)
            if page_url:
                visited.setdefault(current_screen["name"], []).append(page_url)
            console.extend(messages)
            if vital:
                vitals.append(vital)

        # One recording per screen, joined at the end. Offsets are kept on the joined video's
        # timeline: each screen's clock starts where the previous recordings end.
        results: list[CriterionResult] = []
        actions: list[dict] = []
        not_tested: list[dict] = []
        parts: list[str] = []
        segments: list[dict] = []
        video_at = 0.0
        steering = inputs.get("steering")
        if place:
            where = place.get("label") or place["name"]
            steering = "\n".join(x for x in (
                f"You are testing from {where}: the app sees a visitor from {place['name']}, the "
                f"browser's language is {locale or 'unchanged'} and its time zone "
                f"{place.get('timezone') or 'unchanged'}. Expect what a visitor there gets "
                "(language, currency, formats, what is offered there); a criterion that names "
                "another country's prices or wording may not hold here, so judge it as written "
                "and say what this place shows.", steering) if x)
        common = {"steering": steering, "out_of_scope": inputs.get("outOfScope"),
                  "account": account, "ticket_summary": inputs.get("ticketSummary"),
                  "ticket_context": inputs.get("ticketContext"),
                  "guidance": inputs.get("guidance"), "api_hosts": api_hosts}
        next_notes: list[str] = []
        values: dict = {}
        # One page log for every screen and attempt in this browser: the coverage map's input.
        pagelog = PageLog()
        # The screen each check was judged on (picture and elements), for the map and for
        # comparing browsers.
        captures: list[dict] = []

        def tester(crit: list[str], pos: list[int], *, screen: str, attempt: int,
                   started: float, judged: float) -> RunState:
            st = RunState(browser=browser, criteria=crit, positions=pos, attempt=attempt,
                          password=password, password_hosts=password_hosts,
                          preview_url=preview, recording_started=started,
                          last_judged_at=judged, actions=actions, not_tested=not_tested,
                          on_result=report, next_notes=next_notes, steps=steps,
                          screen=screen, api_hosts=api_hosts, access_for=backend.access_for,
                          secrets=secrets, pagelog=pagelog)
            st.api.values = values           # saved values carry across screens and retries
            return st

        for k, (screen, items) in enumerate(groups):
            remaining = RUN_DEADLINE_S - (time.monotonic() - t0)
            if backend.cancelled or usage.get("limitHit") or remaining < 90:
                break
            current_screen["name"] = screen
            criteria = [c["text"] for c in items]
            positions = [c["position"] for c in items]
            if k > 0:
                await use_screen(browser, screen)
                if scheme in ("dark", "light"):
                    await browser.browser("set", "media", scheme, check=False)
                await open_preview()
            part = f"/tmp/screen-{k}.webm"
            if frames_dir:
                await record_frames(browser, frames_dir, True)
            else:
                await browser.start_recording(part)
            epoch = time.time() * 1000
            state = tester(criteria, positions, screen=screen, attempt=1,
                           started=time.monotonic() - video_at, judged=video_at)
            if steps:
                steps.add("screen", f"Testing on {SCREEN_WORDS.get(screen, screen)}"
                          + (f" from {place['name']}" if place else ""),
                          screen=slot(screen), at=video_at)
            completed = await within(run_agent_pass(state, task_message(
                preview, criteria, viewport=screen, **common), max(16 * len(criteria) + 10, 45), usage),
                remaining - 30, usage)
            results += state.results

            # Retry once what failed, from a fresh page, and what the pass did not reach when
            # it ended on its own. A pass that used up its model calls was stuck: repeating
            # what it never reached would only spend the same again.
            first = {r.position: r for r in state.results}
            # A chained test is not retried alone from a fresh page: it needs its first test's
            # state, so it is either judged in the pass or reported not tested below.
            chained = {c["position"]: c.get("after") for c in items if c.get("after")}
            retry = [(p, c) for p, c in zip(positions, criteria)
                     if p not in chained and ((p not in first and completed)
                                              or (p in first and first[p].status == "failed"))]
            remaining = RUN_DEADLINE_S - (time.monotonic() - t0)
            if inputs.get("purpose") == "login_check":
                retry = [(p, c) for p, c in retry if p in first]  # retry a failed sign-in once
            state2 = None
            if retry and not backend.cancelled and not usage.get("limitHit") and remaining > 120:
                await browser.browser("open", preview, timeout=60, check=False)
                notes = [f"- \"{first[p].criterion}\": {first[p].status}; saw: "
                         f"{first[p].observed}" for p, _ in retry if p in first]
                state2 = tester([c for _, c in retry], [p for p, _ in retry], screen=screen,
                                attempt=2, started=state.recording_started,
                                judged=state.offset())
                if steps:
                    steps.add("screen", "Second attempt at what failed, from a fresh page",
                              screen=slot(screen), at=state.offset())
                await within(run_agent_pass(state2, task_message(
                    preview, state2.criteria, retry_notes=notes, viewport=screen,
                    values=values, **common),
                    12 * len(retry) + 10, usage), remaining - 60, usage)
                results += state2.results

            # A chained test whose first test did not pass was not really tested.
            final = {r.position: r.status for r in state.results}
            if state2:
                final.update({r.position: r.status for r in state2.results})
            for c in items:
                before = chained.get(c["position"])
                if before and final.get(before) != "passed":
                    final[c["position"]] = "not_tested"
                    await backend.event(type="result", position=c["position"],
                                        status="not_tested", expected=c["text"],
                                        observed="Not tested: it starts where another test "
                                                 "ends, and that test did not pass.",
                                        attempts=1)
            if frames_dir:
                await record_frames(browser, frames_dir, False)
                seconds = await frames_to_video(browser, frames_dir, part)
                if seconds is None:
                    parts_ok = False
                else:
                    parts_ok = True
            else:
                await browser.stop_recording()
                parts_ok = True
            if parts_ok:
                parts.append(part)
            length = (await video_seconds(browser, part) if parts_ok else None) \
                or (state.offset() - video_at)
            mine = state.results + (state2.results if state2 else [])
            segments.append({"epoch": epoch, "base": video_at, "screen": slot(screen),
                             "windows": [(r.started_at, r.at_seconds, r.position)
                                         for r in mine]})
            video_at += length

        rows = await stop_network(browser, f"net-{engine}", har, secrets)
        network = network_segments(rows, segments)
        ev: dict = {"notTested": not_tested, "actions": actions[-400:],
                    "nextNotes": next_notes[:3], "network": network, "console": console,
                    "vitals": vitals, "_captures": captures,
                    "coverage": [{**p, "browser": engine} for p in pagelog.export()]}
        if reached:
            ev["places"] = [{**reached, "label": place.get("label")}]
        checks = inputs.get("pageChecks") or {}
        if main and (checks.get("visual") or checks.get("a11y")) \
                and not backend.cancelled and not usage.get("limitHit"):
            try:
                ev["pages"] = await page_checks(
                    browser, backend, inputs, groups, visited, checks, evidence, workdir,
                    password, password_hosts, api_hosts, secrets, mask, usage, steps, t0)
            except Exception as err:  # the criteria's results stand without these checks
                log.warning("page checks failed: %s", err)
        # Designs from Figma against the screens this run reached (design.py).
        designs = inputs.get("designs") or []
        if main and designs and not backend.cancelled and not usage.get("limitHit"):
            from .coverage import screen_path
            from .design import check_designs
            reached = {}
            texts = {}
            for u, page in pagelog.pages.items():
                sp = screen_path(u)
                if sp and sp not in reached:
                    reached[sp] = u
                    texts[sp] = " ".join([page.get("heading") or ""]
                                         + [c.get("name") or "" for c in page["controls"].values()])
            last = next((v[-1] for v in visited.values() if v), None)
            try:
                ev["designs"] = await check_designs(
                    browser, designs, reached, workdir=workdir, upload=evidence.upload,
                    usage=usage, steps=steps, fallback_url=last, page_texts=texts,
                    deadline=t0 + RUN_DEADLINE_S - 45)
            except Exception as err:  # the criteria's results stand without these checks
                log.warning("design checks failed: %s", err)
        # UI review (the main Chrome) and localization (every browser in another language or
        # place) of the pages the tester visited (review.py).
        ui_review = bool(main and checks.get("ui"))
        l10n_mode = checks.get("l10n") or "off"
        l10n = l10n_mode == "always" or (l10n_mode == "auto" and bool(place or locale))
        remaining = RUN_DEADLINE_S - (time.monotonic() - t0)
        if (ui_review or l10n) and remaining > 150 and not backend.cancelled \
                and not usage.get("limitHit"):
            from .pages import visited_pages
            from .review import review_pages
            pages = [(screen, u) for screen, _ in groups
                     for u in visited_pages(visited.get(screen, []), preview)[:4]]
            try:
                ev["reviews"] = await review_pages(
                    browser, pages=pages[:6], preview=preview, headers=headers, ui=ui_review,
                    l10n=l10n, locale=locale, place=place, workdir=workdir,
                    upload=evidence.upload, usage=usage, steps=steps, slot=slot,
                    deadline=t0 + RUN_DEADLINE_S, use_screen=use_screen,
                    screen_words=lambda sc: SCREEN_WORDS.get(sc, sc))
            except Exception as err:  # the criteria's results stand without the review
                log.warning("page review failed: %s", err)
        tag = f"{engine}-{pid.replace(':', '')}" if pid else engine
        out_video = f"/tmp/run-{tag}.webm"
        recorded = None
        try:
            if parts:
                await join_recordings(browser, parts, out_video)
                await browser.download(out_video, str(workdir / f"run-{tag}.webm"))
                name = "recording.webm" if main else f"recording-{tag}.webm"
                recorded = await evidence.upload(str(workdir / f"run-{tag}.webm"), name,
                                                 "video/webm")
        except Exception as err:
            log.warning("recording upload failed: %s", err)
        if recorded and main:
            ev["recordingPath"], ev["recordingSeconds"] = recorded, round(video_at, 1)
        elif recorded:
            ev["browserRecordings"] = [{"screen": engine, "path": recorded, "place": pid,
                                        "seconds": round(video_at, 1),
                                        "device": BROWSER_NAMES.get(engine, engine)
                                        + (f" from {place['name']}" if place else "")}]
        if recorded:
            try:
                ev["clips"] = await make_clips(browser, results, evidence.upload, workdir,
                                               video_at, recording=out_video)
            except Exception as err:
                log.warning("clips failed: %s", err)
        if main:
            sheet = (await browser.sh(
                "ls /tmp/*contact*.png /tmp/screen-0*.png 2>/dev/null | head -1",
                check=False)).strip()
            if sheet:
                try:
                    await browser.download(sheet, str(workdir / "contact-sheet.png"))
                    ev["contactSheetPath"] = await evidence.upload(
                        str(workdir / "contact-sheet.png"), "contact-sheet.png", "image/png")
                except Exception as err:
                    log.warning("contact sheet upload failed: %s", err)
        return ev
    finally:
        try:
            await browser.delete()
        except Exception as err:
            log.warning("sandbox delete failed: %s", err)


async def page_checks(browser: BrowserSandbox, backend: Backend, inputs: dict, groups: list,
                      visited: dict[str, list[str]], checks: dict, evidence: Evidence,
                      workdir: Path, password: str | None, password_hosts: list[str] | None,
                      api_hosts: list[str] | None, secrets: list[str], mask, usage: dict,
                      steps: StepLog | None, t0: float) -> list[dict]:
    """Visual changes and accessibility of the pages the tester visited, on each Chrome screen
    size it tested (pages.py). Runs after the recording and the network log have stopped."""
    from .pages import check_pages, origin, visited_pages
    preview = inputs["previewUrl"]
    compare = await backend.compare() if checks.get("visual") or checks.get("compare") else {}
    if compare.get("url") and compare.get("headers"):
        # The compared address may sit behind the same kind of protection as the preview.
        await browser.browser("open", compare["url"], "--headers", json.dumps(compare["headers"]),
                              timeout=60, check=False,
                              log_as=["open", compare["url"], "--headers", "<access>"])
    hosts = list(password_hosts or [])
    if compare.get("url"):
        host = origin(compare["url"]).split("://", 1)[-1]
        if password_hosts is not None and host not in hosts:
            hosts.append(host)
    ticket = "\n".join(x for x in (inputs.get("ticketSummary"), inputs.get("ticketContext"),
                                   "Acceptance criteria:\n" + "\n".join(
                                       f"- {c['text']}" for c in inputs["criteria"])) if x)

    def state_factory(base: str, goal: str) -> RunState:
        return RunState(browser=browser, criteria=[goal], positions=[0], password=password,
                        password_hosts=hosts if password_hosts is not None else None,
                        preview_url=base, actions=[], not_tested=[], next_notes=[],
                        steps=None, screen="desktop", api_hosts=api_hosts,
                        access_for=backend.access_for, secrets=secrets)

    pages: list[dict] = []
    session: dict = {}
    deadline = t0 + RUN_DEADLINE_S - 60
    for screen, _ in groups:
        if screen not in VIEWPORTS or time.monotonic() > deadline:
            continue
        urls = visited_pages(visited.get(screen, []), preview)
        if not urls:
            continue
        await use_screen(browser, screen)
        if inputs.get("colorScheme") in ("dark", "light"):
            await browser.browser("set", "media", inputs["colorScheme"], check=False)
        pages += await check_pages(
            browser, screen=screen, urls=urls, preview=preview, compare=compare,
            tags=checks.get("tags") if checks.get("a11y") else None,
            visual=bool(checks.get("visual")), workdir=workdir, upload=evidence.upload,
            prefix=inputs["evidencePrefix"], ticket=ticket, usage=usage,
            account=inputs.get("account") if password else None,
            state_factory=state_factory, mask=mask, steps=steps, deadline=deadline,
            session=session)
    return pages


async def keep_capture(browser: BrowserSandbox, captures: list[dict], result: CriterionResult,
                       local: Path, path: str, screen: str, engine: str,
                       place: dict | None = None) -> None:
    """The page a check was judged on: its elements and address, with the screenshot already
    taken (a browser at pixel ratio 1, so the elements' boxes are the screenshot's pixels)."""
    from PIL import Image

    from .elements import DOM_JS, compact, parse_dom
    try:
        outs = await browser.browser_many([["eval", "--json", DOM_JS], ["get", "url"],
                                           ["get", "title"]], separator="@@TNCAP@@", timeout=60)
        dom = parse_dom(outs[0])
        url = next((x.strip() for x in reversed(outs[1].splitlines())
                    if x.strip().startswith("http")), None)
        width, height = Image.open(local).size
        # Firefox and Edge are their own screens; Chrome's are its sizes (desktop, phone...).
        name = screen if engine == "chrome" else engine
        captures.append({"criterion": result.criterion, "position": result.position,
                         "screen": name, "png": str(local), "snap": dom, "imagePath": path,
                         "width": width, "height": height, "url": url,
                         "title": (outs[2].strip().splitlines() or [""])[-1][:200],
                         "elements": compact(dom), "place": (place or {}).get("id"),
                         "placeLabel": (place or {}).get("label")})
    except Exception as err:  # the result stands without it
        log.info("capture of criterion %s: %s", result.position, err)


async def design_run(backend: Backend, inputs: dict) -> None:
    """A screen checked against its Figma design, on its own (Check now on the app map)."""
    from .design import check_designs
    from .pages import SIGN_IN_ASKED, sign_in_there
    preview = inputs["previewUrl"]
    usage = {"modelCalls": 0, "tokensIn": 0, "tokensOut": 0, "costUsd": 0.0, "browserActions": 0}
    await backend.event(type="started", model=model_id())
    designs = inputs.get("designs") or []
    if not designs:
        await backend.event(type="finished", usage=usage, evidence={
            "agentNotes": "No design to check: connect Figma and link a frame to the screen."})
        return
    account = inputs.get("account")
    password = await backend.password() if account and account.get("hasPassword") else None
    headers = await backend.access_headers()
    secrets = secret_values(headers, password)
    evidence = Evidence(inputs["evidencePrefix"])
    steps = StepLog(backend)
    steps.start()
    browser = await open_browser_sandbox(run_id=f"{backend.run_id[:8]}-design")
    browser.env["AGENT_BROWSER_STREAM_PORT"] = "9223"
    workdir = Path(tempfile.mkdtemp(prefix="testninja-design-"))
    ev: dict = {}
    try:
        await use_screen(browser, "desktop")
        blocker = await wait_until_ready(browser, preview, headers)
        if blocker:
            ev["agentNotes"] = blocker
        else:
            args = ["open", preview] + (["--headers", json.dumps(headers)] if headers else [])
            await browser.browser(*args, timeout=60, log_as=["open", preview, "<access>"])
            asks = await browser.browser("eval", SIGN_IN_ASKED, check=False)
            if password and asks.strip().splitlines()[-1:] not in ([], ["0"]):
                def state_factory(base: str, goal: str) -> RunState:
                    return RunState(browser=browser, criteria=[goal], positions=[0],
                                    password=password,
                                    password_hosts=inputs.get("passwordHosts"),
                                    preview_url=base, actions=[], not_tested=[],
                                    next_notes=[], steps=None, screen="desktop",
                                    access_for=backend.access_for, secrets=secrets)
                await sign_in_there(state_factory, preview, account, usage)
            pages = {d["path"]: preview for d in designs if d.get("path")}
            ev["designs"] = await check_designs(browser, designs, pages, workdir=workdir,
                                                upload=evidence.upload, usage=usage, steps=steps,
                                                fallback_url=preview)
            ev["agentNotes"] = (f"Compared {len(ev['designs'])} design"
                                f"{'s' if len(ev['designs']) != 1 else ''} with the built screen.")
    finally:
        await steps.close()
        try:
            await browser.delete()
        except Exception as err:
            log.warning("sandbox delete failed: %s", err)
    await backend.event(type="finished", usage=usage, evidence=ev)


SCREEN_WORDS = {"desktop": "a desktop screen", "tablet": "a tablet screen",
                "phone": "a phone screen", "firefox": "Firefox", "edge": "Microsoft Edge"}
BROWSER_NAMES = {"firefox": "Firefox", "edge": "Microsoft Edge", "chrome": "Chrome"}


async def main() -> None:
    backend = Backend(os.environ["TESTNINJA_BACKEND_URL"], os.environ["TESTNINJA_RUN_ID"],
                      os.environ["TESTNINJA_RUN_TOKEN"])
    try:
        await test_run(backend)
    except asyncio.TimeoutError:
        await backend.event(type="finished", usage={}, evidence={
            "agentNotes": "Stopped at the run time limit."})
    except Exception as err:
        log.exception("run failed")
        await backend.event(type="error", error=plain_error(err)[:1000])
        raise


def plain_error(err: Exception) -> str:
    """What the run's page says when the runner stops: the runner's own errors are written for
    people (a device or an exit point that did not start), anything else gets one plain sentence
    and the error's kind for whoever reads TestNinja's logs."""
    from .devices import DeviceError
    from .exits import ExitError
    if isinstance(err, (DeviceError, ExitError)):
        return str(err)
    if isinstance(err, asyncio.TimeoutError):
        return "A step took longer than TestNinja waits for. Re-run it."
    name = type(err).__name__
    if "Sandbox" in name or "Daytona" in name:
        return ("The browser TestNinja tests in stopped working. Re-run it; if it keeps "
                f"happening, TestNinja's logs have the details ({name}).")
    from .agent import SITE_MODEL
    if SITE_MODEL and any(k in name for k in ("Authentication", "PermissionDenied", "NotFound",
                                              "RateLimit", "BadRequest")):
        return ("Your AI provider refused TestNinja's request "
                f"({name}). Check the key and model in TestNinja settings, AI model.")
    if any(k in name for k in ("HTTP", "Connect", "Timeout", "Network")):
        return ("TestNinja lost its connection to the browser or the model halfway. Re-run it "
                f"({name}).")
    return (f"The test runner stopped unexpectedly ({name}). Re-run it; if it keeps happening, "
            "TestNinja's logs have the details.")


if __name__ == "__main__":
    asyncio.run(main())
