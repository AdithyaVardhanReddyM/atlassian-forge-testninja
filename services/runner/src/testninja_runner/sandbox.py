"""Daytona sandboxes that host the browser for one test run.

Each run gets a fresh sandbox booted from a prebuilt image that already has
Chromium, agent-browser and ffmpeg. The agent drives the browser by running
agent-browser commands inside the sandbox, so no browser port is ever exposed.
"""

from __future__ import annotations

import asyncio
import shlex
import time
from dataclasses import dataclass, field

from daytona import AsyncDaytona
from daytona.v2.types import LifecyclePolicyOptions

BROWSER_IMAGE = "testninja-browser-v2"
AGENT_BROWSER_VERSION = "0.45.0"

# Run on a plain Debian sandbox to produce BROWSER_IMAGE (spikes/build_browser_image.py).
# v2 adds Firefox (agent-browser --engine firefox) and Microsoft Edge (a Chromium build that
# agent-browser launches through --executable-path) for runs on other browsers.
INSTALL_COMMANDS = (
    ("set -o pipefail; apt-get update -qq && DEBIAN_FRONTEND=noninteractive "
     "apt-get install -y -qq nodejs npm ffmpeg fonts-noto-color-emoji curl firefox-esr "
     ">/dev/null && firefox-esr --version"),
    (f"set -o pipefail; npm install -g agent-browser@{AGENT_BROWSER_VERSION} 2>&1 | tail -2 "
     "&& agent-browser --version"),
    "set -o pipefail; agent-browser install --with-deps 2>&1 | tail -2",
    ("set -o pipefail; cd /tmp && curl -fsSL -o edge.deb "
     "'https://go.microsoft.com/fwlink?linkid=2149051&brand=M102' && "
     "DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ./edge.deb >/dev/null && "
     "rm -f edge.deb && microsoft-edge --version"),
    # Keep the image small enough to capture: package caches, and Chrome builds older than the
    # one agent-browser just installed.
    ("set -o pipefail; apt-get clean && rm -rf /var/lib/apt/lists/* /root/.npm /tmp/* && "
     "cd /root/.agent-browser/browsers && ls -d chrome-* | sort -V | head -n -1 | "
     "xargs -r rm -rf; du -sh /root/.agent-browser /opt /usr 2>/dev/null | tail -3"),
)

# How agent-browser starts each browser a team can test on.
ENGINES = {
    "chrome": {},
    "edge": {"AGENT_BROWSER_EXECUTABLE_PATH": "/usr/bin/microsoft-edge"},
    "firefox": {"AGENT_BROWSER_ENGINE": "firefox"},
}

# A run that is forgotten or crashes deletes itself.
RUN_LIFECYCLE = LifecyclePolicyOptions(
    timeout_seconds=45 * 60, on_timeout="delete",
    idle_expiry_seconds=10 * 60, on_idle_timeout="delete",
)


class SandboxCommandError(RuntimeError):
    def __init__(self, command: str, exit_code: int | None, output: str):
        super().__init__(f"exit {exit_code}: {command}\n{output[-2000:]}")
        self.command, self.exit_code, self.output = command, exit_code, output


@dataclass
class BrowserSandbox:
    """One sandbox with a browser session, plus a log of every command run."""

    sandbox: object
    log: list[dict] = field(default_factory=list)
    # The model may ask for several actions in one turn, and ADK runs those tool calls
    # concurrently. A browser is one user: actions must happen one after another, in order.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # Environment for agent-browser (the browser's launch flags, colour scheme): it applies when
    # the browser starts, on the first command.
    env: dict = field(default_factory=dict)
    # The place's proxy (exits.py), for the sandbox's own requests (curl) beside the browser's.
    proxy: str | None = None

    async def sh(self, command: str, timeout: float = 120, check: bool = True,
                 log_as: str | None = None) -> str:
        """Run a shell command. `log_as` replaces the command in logs and errors (secrets)."""
        started = time.monotonic()
        res = await self.sandbox.exec(command, timeout=timeout, execution_timeout=timeout)
        output = (res.output or "").strip()
        code = getattr(res, "exit_code", None)
        shown = log_as or command
        self.log.append({"command": shown, "exit_code": code,
                         "seconds": round(time.monotonic() - started, 2)})
        if check and code not in (0, None):
            raise SandboxCommandError(shown, code, output)
        return output

    async def browser(self, *args: str, timeout: float = 120, check: bool = True,
                      log_as: list[str] | None = None) -> str:
        """Run one agent-browser command, e.g. await browser("click", "@e3")."""
        async with self.lock:
            return await self.browser_locked(*args, timeout=timeout, check=check, log_as=log_as)

    async def browser_locked(self, *args: str, timeout: float = 120, check: bool = True,
                             log_as: list[str] | None = None) -> str:
        """Like browser(), for a caller that already holds the lock: several commands that
        must run together, with no other action between them."""
        prefix = "".join(f"{k}={shlex.quote(v)} " for k, v in self.env.items())
        quoted = lambda parts: prefix + "agent-browser " + " ".join(shlex.quote(a) for a in parts)  # noqa: E731
        return await self.sh(quoted(args), timeout=timeout, check=check,
                             log_as=quoted(log_as) if log_as else None)

    async def browser_many(self, commands: list[list[str]], separator: str = "@@TN@@",
                           timeout: float = 120) -> list[str]:
        """Several agent-browser commands in one round trip to the sandbox, holding the browser
        so no action lands between them. Returns each command's output."""
        prefix = "".join(f"{k}={shlex.quote(v)} " for k, v in self.env.items())
        line = f"; echo; echo {shlex.quote(separator)}; ".join(
            prefix + "agent-browser " + " ".join(shlex.quote(a) for a in c) + " 2>&1"
            for c in commands)
        async with self.lock:
            out = await self.sh(line, timeout=timeout, check=False)
        parts = [p.strip() for p in out.split(separator)]
        return parts + [""] * (len(commands) - len(parts))

    async def start_recording(self, path: str = "/tmp/run.webm") -> None:
        """Record the active page with a visible animated cursor, plus a contact sheet
        (timestamped PNG of each distinct visual change) next to the video."""
        await self.browser("record", "start", path, "--cursor", "--contact-sheet")

    async def stop_recording(self) -> str:
        return await self.browser("record", "stop")

    async def download(self, remote_path: str, local_path: str) -> None:
        await self.sandbox.fs.download_file(remote_path, local_path)

    async def delete(self) -> None:
        await self.sandbox.delete()


async def open_browser_sandbox(client: AsyncDaytona | None = None, *,
                               run_id: str = "adhoc") -> BrowserSandbox:
    client = client or AsyncDaytona()
    sbx = await client.v2.create(
        BROWSER_IMAGE,
        name=f"testninja-run-{run_id}-{int(time.time())}",
        labels={"app": "testninja", "run": run_id},
        lifecycle_policy=RUN_LIFECYCLE,
    )
    return BrowserSandbox(sbx)
