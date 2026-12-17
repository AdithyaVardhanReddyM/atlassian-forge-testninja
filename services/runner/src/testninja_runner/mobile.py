"""The phone part of a run: test the criteria in the app build on one device per platform.

Each platform (Android, iPhone) gets its own Limrun device with the build installed, its own
agent pass and its own screen recording; the platforms run at the same time. Results report as
they are judged, with offsets into that device's own recording. When both platforms ran, a
side-by-side video of the two recordings is made for the results view and the report page.
"""

from __future__ import annotations

import asyncio
import logging
import re
import tempfile
import time
from pathlib import Path

from .agent import CriterionResult
from .apitools import secret_values
from .clips import make_clips
from .device_agent import DeviceRunState, build_device_agent, device_task_message
from .devices import (
    LABEL,
    Device,
    DeviceError,
    DeviceSandbox,
    Limrun,
    open_app,
    open_device_sandbox,
    start_devices,
    stop_devices,
)
from .sandbox import SandboxCommandError

log = logging.getLogger("testninja.mobile")

# Lines in app logs that mean the app crashed or hit a fatal error.
CRASH = re.compile(r"FATAL EXCEPTION|has crashed|Fatal error|EXC_BAD_ACCESS|EXC_CRASH|"
                   r"SIGABRT|SIGSEGV|Terminating app due to uncaught exception|"
                   r"java\.lang\.\w+(Exception|Error)\b|ANR in ", re.IGNORECASE)
ERROR = re.compile(r"\b(E/|ERROR|Error:|\[error\])", re.IGNORECASE)
BACKDROP = "0xF4F4F2"   # behind the phones in the side-by-side video


async def test_apps(backend, inputs: dict, criteria: list[dict], usage: dict, evidence,
                    password: str | None, t0: float, *, steps=None,
                    web_url: str | None = None) -> dict:
    """Test the criteria whose screen is android or ios (the app build), or safari (the
    preview website in Safari on an iPhone, given as web_url); returns the phone evidence."""
    from .live import phone_frames
    from .main import RUN_DEADLINE_S, run_agent_pass, within

    apps: dict = dict(inputs.get("apps") or {})
    if web_url:
        apps["safari"] = {"webUrl": web_url, "name": "Safari"}
    by_platform: dict[str, list[dict]] = {}
    for c in criteria:
        by_platform.setdefault(c["screen"], []).append(c)

    async def blocked(platform: str, reason: str) -> None:
        for c in by_platform.get(platform, []):
            await backend.event(type="result", position=c["position"], status="could_not_verify",
                                expected=c["text"], observed=reason, blocker=reason, attempts=1)

    for platform in list(by_platform):
        app = apps.get(platform) or {}
        if not (app.get("downloadUrl") or app.get("assetName") or app.get("webUrl")):
            await blocked(platform, f"No {LABEL.get(platform, platform)} build to test")
            by_platform.pop(platform)
    if not by_platform:
        return {}

    try:
        limrun = Limrun()
    except DeviceError as err:
        for platform in by_platform:
            await blocked(platform, str(err))
        return {}
    sandbox: DeviceSandbox = await open_device_sandbox(run_id=backend.run_id[:8])
    workdir = Path(tempfile.mkdtemp(prefix="testninja-app-"))
    devices: dict[str, Device] = {}
    try:
        devices, problems = await start_devices(
            sandbox, limrun, {p: apps[p] for p in by_platform}, inputs.get("devices") or {},
            backend.run_id[:8])
        for platform, reason in problems.items():
            await blocked(platform, reason)

        common = {"steering": inputs.get("steering"), "out_of_scope": inputs.get("outOfScope"),
                  "account": inputs.get("account"), "ticket_summary": inputs.get("ticketSummary"),
                  "ticket_context": inputs.get("ticketContext"),
                  "guidance": inputs.get("guidance"), "api_hosts": inputs.get("apiHosts")}
        try:
            headers = await backend.access_headers()
        except Exception:  # noqa: BLE001  (only used to mask values)
            headers = {}
        secrets = secret_values(headers, password)

        async def one(dev: Device) -> dict:
            items = by_platform[dev.slot]
            app = apps[dev.slot]
            texts = [c["text"] for c in items]
            positions = [c["position"] for c in items]
            recording = f"/tmp/rec-{dev.slot}.mp4"
            captures: list[dict] = []
            actions: list[dict] = []
            not_tested: list[dict] = []
            next_notes: list[str] = []
            results: list[CriterionResult] = []

            first_screen = await open_app(sandbox, dev)
            if dev.app_id and "ERROR" in first_screen[:200]:
                reason = (f"The app did not open on the {dev.label}: "
                          f"{first_screen.split(chr(10))[0][:200]}")
                await blocked(dev.slot, reason)
                return {"notTested": [], "actions": [], "nextNotes": []}
            await sandbox.ad(dev, "logs", "start", check=False, timeout=60)
            await sandbox.ad(dev, "record", "start", recording, timeout=90)
            started = time.monotonic()
            stop_frames = asyncio.Event()
            frames = asyncio.create_task(phone_frames(sandbox, dev, backend, dev.slot,
                                                      stop_frames))
            if steps:
                steps.add("screen", f"Testing on {dev.label}", screen=dev.slot, at=0.0)

            async def report(result: CriterionResult) -> None:
                path = None
                try:
                    remote = f"/tmp/{dev.slot}-criterion-{result.position}.png"
                    await sandbox.ad(dev, "screenshot", remote, timeout=60)
                    local = workdir / Path(remote).name
                    await sandbox.download(remote, str(local))
                    path = await evidence.upload(str(local), f"criterion-{result.position}.png",
                                                 "image/png")
                    # The screen's elements at the same moment, to compare it with the other
                    # platform's (platforms.py).
                    try:
                        from PIL import Image

                        from .elements import parse_phone, scaled
                        raw = await sandbox.ad(dev, "snapshot", "--json", timeout=60,
                                               check=False)
                        w, h = Image.open(local).size
                        captures.append({"criterion": result.criterion,
                                         "position": result.position, "screen": dev.slot,
                                         "label": dev.label, "png": str(local),
                                         "snap": scaled(parse_phone(raw), w, h),
                                         "imagePath": path, "width": w, "height": h})
                    except Exception as err:  # noqa: BLE001
                        log.info("elements of %s: %s", dev.slot, err)
                except Exception as err:  # a missing screenshot must not lose the result
                    log.warning("screenshot failed: %s", err)
                blocker = (result.blocker or result.observed) \
                    if result.status == "could_not_verify" else None
                await backend.event(type="result", position=result.position,
                                    status=result.status, expected=result.expected,
                                    observed=result.observed, blocker=blocker,
                                    attempts=result.attempt, startedAt=result.started_at,
                                    judgedAt=result.at_seconds, screenshotPath=path,
                                    steps=result.steps, api=result.api)

            def state_for(crit: list[str], pos: list[int], attempt: int, judged: float):
                return DeviceRunState(criteria=crit, positions=pos, attempt=attempt,
                                      recording_started=started, last_judged_at=judged,
                                      actions=actions, not_tested=not_tested,
                                      next_notes=next_notes, on_result=report,
                                      sandbox=sandbox, device=dev, password=password,
                                      steps=steps, screen=dev.slot,
                                      api_hosts=inputs.get("apiHosts"),
                                      password_hosts=inputs.get("passwordHosts"),
                                      access_for=backend.access_for, secrets=secrets)

            remaining = RUN_DEADLINE_S - (time.monotonic() - t0)
            state = state_for(texts, positions, 1, 0.0)
            completed = await within(run_agent_pass(
                state, device_task_message(dev, app, texts, **common),
                14 * len(texts) + 8, usage, build=build_device_agent), remaining - 60, usage)
            results += state.results

            # Retry once what failed, from a fresh launch, and what the pass did not reach.
            first = {r.position: r for r in state.results}
            retry = [(p, c) for p, c in zip(positions, texts)
                     if (p not in first and completed)
                     or (p in first and first[p].status == "failed")]
            remaining = RUN_DEADLINE_S - (time.monotonic() - t0)
            if retry and not backend.cancelled and not usage.get("limitHit") and remaining > 150:
                if dev.web_url:
                    await sandbox.ad(dev, "open", dev.web_url, check=False, timeout=180)
                elif dev.app_id:
                    await sandbox.ad(dev, "open", dev.app_id, "--relaunch", check=False,
                                     timeout=180)
                notes = [f"- \"{first[p].criterion}\": {first[p].status}; saw: "
                         f"{first[p].observed}" for p, _ in retry if p in first]
                state2 = state_for([c for _, c in retry], [p for p, _ in retry], 2,
                                   state.offset())
                await within(run_agent_pass(
                    state2, device_task_message(dev, app, state2.criteria, retry_notes=notes,
                                                **common),
                    14 * len(retry) + 10, usage, build=build_device_agent),
                    remaining - 90, usage)
                results += state2.results

            out: dict = {"notTested": not_tested, "actions": actions, "nextNotes": next_notes,
                         "results": results, "captures": captures}
            stop_frames.set()
            await asyncio.gather(frames, return_exceptions=True)
            try:
                await sandbox.ad(dev, "record", "stop", timeout=180)
                seconds = await _seconds(sandbox, recording)
                local = workdir / f"{dev.slot}.mp4"
                await sandbox.download(recording, str(local))
                path = await evidence.upload(str(local), f"recording-{dev.slot}.mp4",
                                             "video/mp4")
                out["recording"] = {"screen": dev.slot, "path": path, "seconds": seconds,
                                    "device": dev.label, "remote": recording}
            except Exception as err:
                log.warning("%s recording failed: %s", dev.slot, err)
            out["problems"] = await _app_problems(sandbox, dev)
            return out

        parts = await asyncio.gather(*(one(d) for d in devices.values()),
                                     return_exceptions=True)
        ev: dict = {"notTested": [], "actions": [], "nextNotes": [], "deviceRecordings": [],
                    "appProblems": [], "clips": {}, "_captures": []}
        for dev, part in zip(devices.values(), parts):
            if isinstance(part, BaseException):
                log.error("%s part failed: %r", dev.slot, part)
                await blocked_pending(backend, by_platform[dev.slot],
                                      f"The {dev.label} run stopped: {type(part).__name__}")
                continue
            ev["notTested"] += part["notTested"]
            ev["actions"] += part["actions"]
            ev["nextNotes"] += part["nextNotes"]
            ev["appProblems"] += part.get("problems") or []
            ev["_captures"] += part.get("captures") or []
            rec = part.get("recording")
            if rec:
                ev["deviceRecordings"].append({k: v for k, v in rec.items() if k != "remote"})
                try:
                    ev["clips"].update(await make_clips(
                        sandbox, part["results"], evidence.upload, workdir, rec["seconds"],
                        recording=rec["remote"]))
                except Exception as err:
                    log.warning("clips failed: %s", err)
        recs = [p["recording"] for p in parts
                if not isinstance(p, BaseException) and p.get("recording")]
        if len(recs) >= 2:
            try:
                ev["sideBySidePath"] = await _side_by_side(sandbox, recs, evidence, workdir)
            except Exception as err:
                log.warning("side-by-side video failed: %s", err)
        ev["devices"] = {d.slot: d.label for d in devices.values()}
        return ev
    finally:
        await stop_devices(limrun, devices)
        await limrun.close()
        try:
            await sandbox.delete()
        except Exception as err:
            log.warning("device sandbox delete failed: %s", err)


async def blocked_pending(backend, items: list[dict], reason: str) -> None:
    """Criteria of a platform whose part crashed: those not judged yet say why."""
    for c in items:
        await backend.event(type="result", position=c["position"], status="could_not_verify",
                            expected=c["text"], observed=reason, blocker=reason, attempts=1,
                            onlyIfPending=True)


async def _seconds(sandbox: DeviceSandbox, path: str) -> float | None:
    out = await sandbox.sh(f"ffprobe -v error -show_entries format=duration -of csv=p=0 {path}",
                           check=False)
    try:
        return round(float(out.strip().splitlines()[-1]), 1)
    except (ValueError, IndexError):
        return None


async def _app_problems(sandbox: DeviceSandbox, dev: Device) -> list[dict]:
    """Crashes and errors the app logged during the run (at most 20, newest last)."""
    try:
        where = await sandbox.ad(dev, "logs", "path", timeout=60, check=False)
        path = next((w for w in where.split() if w.startswith("/")), None)
        if not path:
            return []
        logs = await sandbox.sh(f"tail -n 1500 {path}", timeout=60, check=False)
    except SandboxCommandError:
        return []
    out: list[dict] = []
    seen: set[str] = set()
    for line in logs.splitlines():
        text = line.strip()
        if text.startswith(("Error (", "Next:", "Usage:")):     # agent-device's own messages
            continue
        kind = "crash" if CRASH.search(text) else ("error" if ERROR.search(text) else None)
        if not kind or len(text) < 8:
            continue
        key = re.sub(r"\d+", "#", text)[:160]
        if key in seen:
            continue
        seen.add(key)
        out.append({"screen": dev.slot, "kind": kind, "text": text[:500]})
    crashes = [p for p in out if p["kind"] == "crash"]
    return (crashes + [p for p in out if p["kind"] == "error"])[:20]


async def _side_by_side(sandbox: DeviceSandbox, recs: list[dict], evidence, workdir) -> str:
    """Both phones next to each other in one video, the same height, Android first."""
    recs = sorted(recs, key=lambda r: 0 if r["screen"] == "android" else 1)
    height = 1280
    inputs = " ".join(f"-i {r['remote']}" for r in recs)
    fit = ";".join(f"[{i}:v]scale=-2:{height},setsar=1,fps=25,"
                   f"pad=iw+80:ih+80:40:40:color={BACKDROP}[v{i}]" for i in range(len(recs)))
    joined = "".join(f"[v{i}]" for i in range(len(recs)))
    out = "/tmp/side-by-side.mp4"
    await sandbox.sh(
        f"ffmpeg -v error -y {inputs} -filter_complex \"{fit};{joined}hstack=inputs={len(recs)}"
        f",format=yuv420p[out]\" -map \"[out]\" -c:v libx264 -preset veryfast -crf 26 "
        f"-movflags +faststart {out}", timeout=600)
    local = workdir / "side-by-side.mp4"
    await sandbox.download(out, str(local))
    return await evidence.upload(str(local), "side-by-side.mp4", "video/mp4")
