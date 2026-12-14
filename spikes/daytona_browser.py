"""Risk check: can a Daytona sandbox host Chromium + agent-browser and record a run?

Run from the repo root:  uv run python spikes/daytona_browser.py
Creates one sandbox, installs agent-browser, drives a public demo app,
records the run, downloads the video to recordings/, then deletes the sandbox.
"""

from __future__ import annotations

import json
import shlex
import time
from pathlib import Path

from daytona import Daytona
from daytona.v2.types import LifecyclePolicyOptions
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

TARGET = "https://demo.playwright.dev/todomvc/"
REMOTE_VIDEO = "/tmp/testninja-run.webm"


def timed(label: str, t0: float) -> float:
    now = time.monotonic()
    print(f"[{now - t0:6.1f}s] {label}")
    return now


def sh(sbx, cmd: str, timeout: float = 600) -> str:
    res = sbx.exec(cmd, timeout=timeout, execution_timeout=timeout)
    out = (res.output or "").strip()
    code = getattr(res, "exit_code", None)
    print(f"  $ {cmd[:110]}\n    exit={code} | {out[-600:]!s}")
    if code not in (0, None):
        raise RuntimeError(f"command failed ({code}): {cmd}")
    return out


def ab(sbx, *args: str, timeout: float = 120) -> str:
    return sh(sbx, "agent-browser " + " ".join(shlex.quote(a) for a in args), timeout)


def main() -> None:
    t0 = time.monotonic()
    client = Daytona().v2
    sbx = client.create(
        name=f"testninja-spike-{int(time.time())}",
        labels={"app": "testninja", "purpose": "spike"},
        lifecycle_policy=LifecyclePolicyOptions(
            timeout_seconds=1800, on_timeout="delete",
            idle_expiry_seconds=600, on_idle_timeout="delete",
        ),
    )
    timed(f"sandbox {sbx.id} started (image={sbx.image}, cpu={sbx.cpu}, mem={sbx.memory})", t0)
    try:
        sh(sbx, "uname -m; cat /etc/os-release | head -2; id; "
                "command -v node npm chromium chromium-browser google-chrome || true; node -v || true")
        timed("probed image", t0)

        sh(sbx, "set -o pipefail; command -v node || (apt-get update -qq && "
                "DEBIAN_FRONTEND=noninteractive apt-get install -y -qq nodejs npm ffmpeg >/dev/null "
                "&& node -v)", 900)
        timed("node installed", t0)
        sh(sbx, "set -o pipefail; npm install -g agent-browser 2>&1 | tail -3 "
                "&& agent-browser --version", 900)
        sh(sbx, "set -o pipefail; agent-browser install --with-deps 2>&1 | tail -5", 900)
        timed("agent-browser + Chromium installed", t0)

        ab(sbx, "open", TARGET)
        timed("page opened", t0)
        ab(sbx, "record", "start", REMOTE_VIDEO)
        snap1 = ab(sbx, "snapshot", "-i")
        ab(sbx, "find", "placeholder", "What needs to be done?", "fill", "Write TestNinja spike")
        ab(sbx, "press", "Enter")
        ab(sbx, "find", "placeholder", "What needs to be done?", "fill", "Record the run")
        ab(sbx, "press", "Enter")
        snap2 = ab(sbx, "snapshot", "-i")
        count = ab(sbx, "get", "count", ".todo-list li")
        ab(sbx, "wait", "1000")
        ab(sbx, "record", "stop")
        timed("scripted steps done, recording stopped", t0)

        sh(sbx, f"ls -la {REMOTE_VIDEO}")
        out_dir = ROOT / "recordings"
        out_dir.mkdir(exist_ok=True)
        local = out_dir / "spike-daytona.webm"
        sbx.fs.download_file(REMOTE_VIDEO, str(local))
        timed(f"downloaded {local} ({local.stat().st_size // 1024} KiB)", t0)

        print("\nRESULT", json.dumps({
            "todo_count": count.splitlines()[-1] if count else None,
            "snapshot_before_chars": len(snap1),
            "snapshot_after_chars": len(snap2),
            "seconds_total": round(time.monotonic() - t0, 1),
        }, indent=1))
        print("\nSnapshot after adding todos:\n" + snap2[:1500])
    finally:
        sbx.delete()
        timed("sandbox deleted", t0)
        client.close() if hasattr(client, "close") else None


if __name__ == "__main__":
    main()
