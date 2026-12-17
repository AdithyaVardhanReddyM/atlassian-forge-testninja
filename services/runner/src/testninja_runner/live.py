"""Watching a run as it happens, and the step-by-step log people read during and after it.

Live screen: agent-browser streams the page it drives over a WebSocket inside the sandbox. The
relay (relay.js) turns that into a view-only feed on a port Daytona can expose through a signed
link; the runner sends the link to the backend, which hands it only to people allowed to see the
run. Phones have no stream: a screenshot every few seconds goes to the backend instead.

Steps: every browser or phone action, what the tester says while it works, API calls and checks,
and each result, in plain words ("Click button “Save task”"). They are sent to the backend in
small batches, so the Jira panel and the live page show them within a second or two, and they
stay with the run as its log.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import re
import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path

from .sandbox import BrowserSandbox

log = logging.getLogger("testninja.live")

RELAY_SOURCE = Path(__file__).with_name("relay.js")
STREAM_PORT = 9223
RELAY_PORT = 9224
LINK_SECONDS = 50 * 60          # the signed link outlives the longest run


async def start_relay(sandbox: BrowserSandbox, *, stream_port: int = STREAM_PORT,
                      relay_port: int = RELAY_PORT, record_dir: str | None = None) -> str | None:
    """Start the relay in the sandbox and return a signed https link to it, or None when the
    live view cannot be offered (the run goes on without it)."""
    try:
        await sandbox.sandbox.fs.upload_file(str(RELAY_SOURCE), "/tmp/relay.js")
        if record_dir:
            await sandbox.sh(f"mkdir -p {record_dir}", check=False)
        # Node 20 has the WebSocket client behind a flag; newer versions ignore the flag.
        flag = ("$(node -e 'process.exit(+process.versions.node.split(\".\")[0] < 22 ? 0 : 1)' "
                "&& echo --experimental-websocket)")
        args = " ".join(shlex.quote(str(a)) for a in (stream_port, relay_port, record_dir or "")
                        if a != "")
        await sandbox.sh(f"nohup setsid node {flag} /tmp/relay.js {args} "
                         f">/tmp/relay-{relay_port}.log 2>&1 & sleep 0.5; echo ok", check=False)
        link = await sandbox.sandbox.ports.signed_preview_link(
            relay_port, expires_in_seconds=LINK_SECONDS)
        return link.url.rstrip("/")
    except Exception as err:  # the live view is a convenience; never fail a run over it
        log.warning("live view not available: %s", err)
        return None


async def record_frames(sandbox: BrowserSandbox, record_dir: str, on: bool) -> None:
    """Start or stop writing the relay's frames to disk (the Firefox recording)."""
    await sandbox.sh(f"touch {record_dir}/on" if on else f"rm -f {record_dir}/on", check=False)


async def frames_to_video(sandbox: BrowserSandbox, record_dir: str, out: str) -> float | None:
    """Join the frames the relay wrote into a WebM, each shown until the next one arrived.
    Returns the video's length in seconds, or None when there were no frames."""
    script = (
        "const fs=require('fs');const d=process.argv[1];"
        "const f=fs.readdirSync(d).filter(n=>n.endsWith('.jpg')).map(n=>+n.slice(0,-4))"
        ".sort((a,b)=>a-b);if(!f.length)process.exit(3);let o='';"
        "f.forEach((t,i)=>{const n=i+1<f.length?f[i+1]:t+1500;"
        "o+=`file '${d}/${t}.jpg'\\nduration ${Math.max(0.04,(n-t)/1000).toFixed(3)}\\n`});"
        "o+=`file '${d}/${f[f.length-1]}.jpg'\\n`;fs.writeFileSync(d+'/list.txt',o);"
        "console.log((f[f.length-1]-f[0])/1000+1.5)")
    out_s = await sandbox.sh(f"node -e {shlex.quote(script)} {record_dir}", check=False)
    try:
        seconds = float(out_s.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    await sandbox.sh(
        f"ffmpeg -v error -y -f concat -safe 0 -i {record_dir}/list.txt "
        "-vf \"scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=25\" -c:v libvpx -b:v 1500k "
        f"-deadline realtime -cpu-used 8 {out}", timeout=600)
    return round(seconds, 1)


# ---------------------------------------------------------------- steps

# "- textbox "Email" [ref=e3]", "- heading "Tasks" [level=1, ref=e2]", "- textbox [ref=e4]"
REF_LINE = re.compile(r'^\s*-\s*([A-Za-z][\w-]*)(?:\s+"((?:[^"\\]|\\.)*)")?[^\n]*?\bref=(e\d+)', re.M)
VERBS = {"click": "Click", "dblclick": "Double-click", "hover": "Hover over",
         "fill": "Type", "select": "Choose", "drag": "Drag"}


def element_names(tree: str) -> dict[str, str]:
    """@e3 -> 'button “Save task”', from an agent-browser accessibility snapshot."""
    out = {}
    for role, name, ref in REF_LINE.findall(tree or ""):
        name = name.replace('\\"', '"').strip()
        out[f"@{ref}"] = f"{role} “{name[:60]}”" if name else role
    return out


def describe(command: list[str], names: dict[str, str]) -> str | None:
    """A browser command in words, or None for commands that only read the page."""
    if not command:
        return None
    verb, args = command[0], command[1:]

    def name(ref: str) -> str:
        # The agent writes refs as "@e59" or plain "e59".
        key = f"@{ref}" if re.fullmatch(r"e\d+", ref) else ref
        return names.get(key, "the element" if key.startswith("@") else ref)

    if verb in ("snapshot", "get", "console", "errors", "network", "vitals", "screenshot",
                "record", "set", "stream", "eval"):
        return None
    if verb == "open" and args:
        return f"Open {args[0]}"
    if verb == "fill" and len(args) >= 2:
        text = "the password" if args[1] == "***" else f"“{args[1][:80]}”"
        return f"Type {text} into {name(args[0])}"
    if verb == "press" and args:
        return f"Press {args[0]}"
    if verb == "scroll" and args:
        return f"Scroll {args[0]}"
    if verb == "select" and len(args) >= 2:
        return f"Choose “{args[1]}” in {name(args[0])}"
    if verb == "drag" and len(args) >= 2:
        return f"Drag {name(args[0])} onto {name(args[1])}"
    if verb in VERBS and args:
        return f"{VERBS[verb]} {name(args[0])}"
    return " ".join([verb, *args])[:120]


@dataclass
class StepLog:
    """Steps waiting to be sent to the backend. One per run; every part of the run (each
    browser, each phone) adds to it with its own screen name."""

    backend: object
    pending: list[dict] = field(default_factory=list)
    started: float = field(default_factory=time.monotonic)
    _task: asyncio.Task | None = None
    _closed: bool = False

    def add(self, kind: str, text: str, *, screen: str | None = None,
            position: int | None = None, at: float | None = None, url: str | None = None,
            ok: bool | None = None, detail: dict | None = None) -> None:
        # Plain words: the live views show steps as text, not Markdown.
        text = " ".join(str(text or "").replace("**", "").replace("`", "").split())
        if not text:
            return
        self.pending.append({"ts": int(time.time() * 1000), "at": at, "screen": screen,
                             "position": position, "kind": kind, "text": text[:400],
                             "url": url, "ok": ok, "detail": detail})

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        while not self._closed:
            await asyncio.sleep(1.0)
            await self.flush()

    async def flush(self) -> None:
        if not self.pending:
            return
        batch, self.pending = self.pending[:200], self.pending[200:]
        try:
            await self.backend.event(type="steps", log=batch)
        except Exception as err:  # steps are for watching; a lost batch is not worth failing
            log.warning("steps not sent: %s", err)

    async def close(self) -> None:
        self._closed = True
        if self._task:
            self._task.cancel()
        await self.flush()


async def phone_frames(sandbox, device, backend, screen: str, stop: asyncio.Event,
                       every: float = 2.5) -> None:
    """A small screenshot of a phone every few seconds, for the live view."""
    remote = f"/tmp/live-{screen}.png"
    small = f"/tmp/live-{screen}.jpg"
    while not stop.is_set():
        try:
            await sandbox.ad(device, "screenshot", remote, timeout=30, check=False)
            out = await sandbox.sh(
                f"ffmpeg -v error -y -i {remote} -vf scale=420:-2 -q:v 7 {small} && "
                f"base64 -w0 {small}", timeout=30, check=False)
            data = out.strip().splitlines()[-1] if out.strip() else ""
            if len(data) > 1000:
                await backend.frame(screen, base64.b64decode(data))
        except Exception as err:
            log.debug("phone frame: %s", err)
        try:
            await asyncio.wait_for(stop.wait(), timeout=every)
        except TimeoutError:
            pass
