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
from .clips import make_clips  # noqa: E402
from .sandbox import BrowserSandbox, SandboxCommandError, open_browser_sandbox  # noqa: E402

log = logging.getLogger("testninja.runner")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BUCKET = os.environ.get("TESTNINJA_EVIDENCE_BUCKET", "testninja-evidence-testninjs")
VIEWPORTS = {"desktop": (1440, 900), "tablet": (820, 1180), "phone": (390, 844)}
# Price per million tokens on the configured model (OpenRouter list price), for cost limits.
PRICE_IN = float(os.environ.get("TESTNINJA_PRICE_IN", "1.50"))
PRICE_OUT = float(os.environ.get("TESTNINJA_PRICE_OUT", "7.50"))
MAX_COST_USD = float(os.environ.get("TESTNINJA_MAX_COST_USD", "1.50"))
RUN_DEADLINE_S = float(os.environ.get("TESTNINJA_RUN_DEADLINE_S", str(20 * 60)))
NETWORK_LINE = re.compile(r"^\[[^\]]+\]\s+(\w+)\s+(\S+)\s+\((\w+)\)\s*(\S+)?\s*$")
IGNORED_REQUESTS = re.compile(r"/favicon\.ico($|\?)|google-analytics|googletagmanager|"
                              r"/_vercel/insights|sentry\.io", re.I)


class Backend:
    def __init__(self, base: str, run_id: str, token: str):
        self.base, self.run_id = base.rstrip("/"), run_id
        self.http = httpx.AsyncClient(timeout=30, headers={"Authorization": f"Bearer {token}"})
        self.cancelled = False

    async def inputs(self) -> dict:
        r = await self.http.get(f"{self.base}/runner/runs/{self.run_id}")
        r.raise_for_status()
        return r.json()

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


async def run_agent_pass(state: RunState, message: str, max_calls: int, usage: dict) -> None:
    runner = InMemoryRunner(agent=build_agent(state), app_name="testninja")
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
            if usage["costUsd"] > MAX_COST_USD:
                usage["limitHit"] = f"spending limit of ${MAX_COST_USD:.2f} reached"
                return
        for part in (event.content.parts if event.content else []):
            if part.function_call:
                log.info("-> %s(%s)", part.function_call.name,
                         json.dumps(dict(part.function_call.args or {}))[:160])
            elif part.text and not part.thought:
                log.info("says: %s", part.text[:300])


def parse_failed_requests(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        m = NETWORK_LINE.match(line.strip())
        if not m:
            continue
        method, url, kind, status = m.groups()
        if IGNORED_REQUESTS.search(url):
            continue
        if status is None or not status.isdigit() or int(status) >= 400:
            out.append({"method": method, "url": url[:500], "type": kind,
                        "status": status or "no response"})
    return out[:50]


def parse_console_errors(console: str, errors: str) -> list[dict]:
    out = [{"kind": "console.error", "text": line[len("[error] "):][:500]}
           for line in console.splitlines() if line.startswith("[error]")]
    out += [{"kind": "uncaught", "text": line.strip()[:500]}
            for line in errors.splitlines() if line.strip()]
    seen, unique = set(), []
    for e in out:
        if e["text"] not in seen:
            seen.add(e["text"])
            unique.append(e)
    return unique[:50]


async def test_run(backend: Backend) -> None:
    inputs = await backend.inputs()
    if inputs["state"] not in ("queued", "running"):
        log.info("run is %s; nothing to do", inputs["state"])
        return
    criteria = [c["text"] for c in inputs["criteria"]]
    positions = [c["position"] for c in inputs["criteria"]]
    preview, viewport = inputs["previewUrl"], inputs.get("viewport") or "desktop"
    account = inputs.get("account")
    password = await backend.password() if account and account.get("hasPassword") else None
    headers = await backend.access_headers()
    password_hosts = inputs.get("passwordHosts")
    evidence = Evidence(inputs["evidencePrefix"])
    usage = {"modelCalls": 0, "tokensIn": 0, "tokensOut": 0, "costUsd": 0.0,
             "browserActions": 0}
    model = os.environ.get("TESTNINJA_MODEL", "gemini-4-hydrogen")
    await backend.event(type="started", model=model)

    t0 = time.monotonic()
    browser: BrowserSandbox = await open_browser_sandbox(run_id=backend.run_id[:8])
    workdir = Path(tempfile.mkdtemp(prefix="testninja-"))
    try:
        w, h = VIEWPORTS.get(viewport, VIEWPORTS["desktop"])
        await browser.browser("set", "viewport", str(w), str(h), check=False)
        # Wait until the preview answers (a fresh deploy can take a minute), and stop with a
        # plain reason when a login wall or an IP allowlist is in the way.
        blocker = await wait_until_ready(browser, preview, headers)
        if not blocker:
            try:
                # Access headers go to the preview's own address only, for the whole run.
                args = ["open", preview] + (["--headers", json.dumps(headers)] if headers else [])
                await browser.browser(*args, timeout=60, log_as=["open", preview] + (
                    ["--headers", "<access>"] if headers else []))
            except SandboxCommandError as err:
                blocker = (f"The preview address did not load ({err.output[-200:].strip()}). "
                           "Check that the preview is deployed and reachable from the internet.")
        if blocker:
            for pos, text in zip(positions, criteria):
                await backend.event(type="result", position=pos, status="could_not_verify",
                                    expected=text, observed=blocker, blocker=blocker, attempts=1)
            await backend.event(type="finished", usage=usage, evidence={})
            return
        await browser.start_recording("/tmp/run.webm")
        state = RunState(browser=browser, criteria=criteria, positions=positions,
                         password=password, password_hosts=password_hosts,
                         preview_url=preview)

        async def report(result: CriterionResult) -> None:
            shot = f"/tmp/criterion-{result.position}-{result.attempt}.png"
            path = None
            try:
                await browser.browser("screenshot", shot)
                local = workdir / Path(shot).name
                await browser.download(shot, str(local))
                path = await evidence.upload(str(local), f"criterion-{result.position}.png",
                                             "image/png")
            except Exception as err:  # a missing screenshot must not lose the result
                log.warning("screenshot failed: %s", err)
            blocker = (result.blocker or result.observed) \
                if result.status == "could_not_verify" else None
            await backend.event(type="result", position=result.position, status=result.status,
                                expected=result.expected, observed=result.observed,
                                blocker=blocker, attempts=result.attempt,
                                startedAt=result.started_at, judgedAt=result.at_seconds,
                                screenshotPath=path)

        state.on_result = report
        max_calls = 12 * len(criteria) + 8
        await asyncio.wait_for(run_agent_pass(state, task_message(
            preview, criteria, steering=inputs.get("steering"),
            out_of_scope=inputs.get("outOfScope"), viewport=viewport, account=account,
            ticket_summary=inputs.get("ticketSummary"),
            ticket_context=inputs.get("ticketContext")),
            max_calls, usage), timeout=RUN_DEADLINE_S)

        # Retry once whatever failed or was never reached, from a fresh page, before reporting.
        first = {r.position: r for r in state.results}
        retry = [(p, c) for p, c in zip(positions, criteria)
                 if p not in first or first[p].status == "failed"]
        remaining = RUN_DEADLINE_S - (time.monotonic() - t0)
        if inputs.get("purpose") == "login_check":
            retry = [(p, c) for p, c in retry if p in first]  # retry a failed sign-in once
        if retry and not backend.cancelled and not usage.get("limitHit") and remaining > 120:
            await browser.browser("open", preview, timeout=60, check=False)
            notes = [f"- \"{first[p].criterion}\": {first[p].status}; saw: {first[p].observed}"
                     for p, _ in retry if p in first]
            state2 = RunState(browser=browser, criteria=[c for _, c in retry],
                              positions=[p for p, _ in retry], attempt=2,
                              recording_started=state.recording_started,
                              last_judged_at=state.offset(), actions=state.actions,
                              not_tested=state.not_tested, on_result=report,
                              password=password, password_hosts=password_hosts,
                              preview_url=preview)
            await asyncio.wait_for(run_agent_pass(state2, task_message(
                preview, state2.criteria, steering=inputs.get("steering"),
                out_of_scope=inputs.get("outOfScope"), retry_notes=notes, viewport=viewport,
                account=account, ticket_summary=inputs.get("ticketSummary"),
                ticket_context=inputs.get("ticketContext")),
                12 * len(retry) + 6, usage), timeout=remaining - 60)

        await browser.stop_recording()
        recording_seconds = state.offset()
        console = await browser.browser("console", check=False)
        errors = await browser.browser("errors", check=False)
        network = await browser.browser("network", "requests", check=False)

        ev: dict = {"recordingSeconds": recording_seconds,
                    "consoleErrors": parse_console_errors(console, errors),
                    "failedRequests": parse_failed_requests(network),
                    "notTested": state.not_tested, "actions": state.actions[-400:]}
        try:
            await browser.download("/tmp/run.webm", str(workdir / "run.webm"))
            ev["recordingPath"] = await evidence.upload(str(workdir / "run.webm"),
                                                        "recording.webm", "video/webm")
        except Exception as err:
            log.warning("recording upload failed: %s", err)
        if ev.get("recordingPath"):
            ev["clips"] = await make_clips(browser, state.results, evidence.upload, workdir,
                                           recording_seconds)
        sheet = (await browser.sh("ls /tmp/*contact*.png /tmp/run*.png 2>/dev/null | head -1",
                                  check=False)).strip()
        if sheet:
            try:
                await browser.download(sheet, str(workdir / "contact-sheet.png"))
                ev["contactSheetPath"] = await evidence.upload(
                    str(workdir / "contact-sheet.png"), "contact-sheet.png", "image/png")
            except Exception as err:
                log.warning("contact sheet upload failed: %s", err)
        if usage.get("limitHit"):
            ev["agentNotes"] = f"Stopped early: {usage['limitHit']}."
        usage["browserActions"] = len(state.actions)
        await backend.event(type="finished", usage=usage, evidence=ev)
        log.info("finished in %.0fs, cost $%.3f", time.monotonic() - t0, usage["costUsd"])
    finally:
        try:
            await browser.delete()
        except Exception as err:
            log.warning("sandbox delete failed: %s", err)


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
        await backend.event(type="error", error=f"{type(err).__name__}: {err}"[:1000])
        raise


if __name__ == "__main__":
    asyncio.run(main())
