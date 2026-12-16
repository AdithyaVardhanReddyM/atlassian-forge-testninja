"""Risk check: our own sample app (demo/mobile-app) on a Limrun iPhone, tested by the phone agent.

uv run --package testninja-runner python spikes/mobile_app_e2e.py <path to NinjaTasks.app>
Zips the simulator app, uploads it to Limrun's asset storage, then runs the runner's phone part on
three criteria that need a swipe, a pull to refresh and a long press. Evidence goes to
recordings/mobile-app-e2e/.
"""

import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from testninja_runner.mobile import test_apps  # noqa: E402

OUT = ROOT / "recordings" / "mobile-app-e2e"


class FakeBackend:
    run_id = f"e2e{int(time.time()) % 100000}"
    cancelled = False

    async def event(self, **payload):
        print("EVENT", json.dumps(payload)[:500], flush=True)


class LocalEvidence:
    async def upload(self, local: str, name: str, content_type: str) -> str:
        shutil.copy(local, OUT / name)
        return f"recordings/mobile-app-e2e/{name}"


def upload_to_limrun(app: Path) -> str:
    """Zip the .app and put it in Limrun's asset storage; returns the asset name."""
    import os
    zipped = Path(tempfile.mkdtemp()) / f"{app.stem}.app.zip"
    subprocess.run(["ditto", "-c", "-k", "--keepParent", str(app), str(zipped)], check=True)
    key = os.environ["LIM_API_KEY"]
    name = f"testninja-e2e/{zipped.name}"
    with httpx.Client(base_url="https://api.limrun.com", timeout=300,
                      headers={"Authorization": f"Bearer {key}"}) as http:
        r = http.put("/v1/assets", json={"name": name})
        r.raise_for_status()
        asset = r.json()
        with zipped.open("rb") as f:
            up = httpx.put(asset["signedUploadUrl"], content=f.read(), timeout=600)
        up.raise_for_status()
    print(f"uploaded {zipped.stat().st_size // 1024} KB as {name}")
    return name


async def main(app_path: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    asset = upload_to_limrun(Path(app_path))
    inputs = {"apps": {"ios": {"assetName": asset, "appId": "com.ninjatasks.mobile",
                               "name": "Ninja Tasks", "version": "1.0.0"}},
              "devices": {}, "ticketSummary": "Tasks: swipe to delete, refresh, long-press menu"}
    criteria = [
        {"position": 1, "screen": "ios", "text": "Swiping a task to the left shows **Delete**, "
         "and tapping it removes the task from the list."},
        {"position": 2, "screen": "ios", "text": "Pulling the list down refreshes it and shows "
         "\"Updated just now\"."},
        {"position": 3, "screen": "ios", "text": "Long-pressing a task opens a menu with **Edit** "
         "and **Duplicate**; Duplicate adds a copy named \"<task> (copy)\"."},
    ]
    import os
    if os.environ.get("ONLY"):          # ONLY=3 tests just criterion 3
        criteria = [c for c in criteria if str(c["position"]) in os.environ["ONLY"].split(",")]
    usage = {"modelCalls": 0, "tokensIn": 0, "tokensOut": 0, "costUsd": 0.0}
    t0 = time.monotonic()
    ev = await test_apps(FakeBackend(), inputs, criteria, usage, LocalEvidence(), None, t0)
    print("EVIDENCE", json.dumps({k: v for k, v in ev.items() if k != "actions"})[:1500])
    print("USAGE", usage, f"TOTAL {time.monotonic() - t0:.0f}s")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
