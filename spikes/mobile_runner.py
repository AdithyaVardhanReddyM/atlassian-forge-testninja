"""Risk check: the runner's phone part, end to end, without the backend.

uv run --package testninja-runner python spikes/mobile_runner.py
Starts an Android emulator with a public demo app (Appium's API Demos) and an iPhone simulator on
its Settings app, has the phone agent test two criteria on each, records both, and saves the
evidence (results, screenshots, videos, side-by-side) to recordings/mobile-runner/.
"""

import asyncio
import json
import shutil
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from testninja_runner.mobile import test_apps  # noqa: E402

OUT = ROOT / "recordings" / "mobile-runner"
API_DEMOS = "https://github.com/appium/android-apidemos/releases/download/v6.0.18/ApiDemos-debug.apk"


class FakeBackend:
    run_id = f"spike{int(time.time()) % 100000}"
    cancelled = False

    async def event(self, **payload):
        print("EVENT", json.dumps(payload)[:400], flush=True)


class LocalEvidence:
    async def upload(self, local: str, name: str, content_type: str) -> str:
        dest = OUT / name
        shutil.copy(local, dest)
        return str(dest.relative_to(ROOT))


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    inputs = {
        "apps": {"android": {"downloadUrl": API_DEMOS, "appId": "io.appium.android.apis",
                             "name": "API Demos", "version": "6.0.18"},
                 "ios": {"downloadUrl": "none", "appId": "com.apple.Preferences",
                         "name": "Settings"}},
        "devices": {},
        "ticketSummary": "Smoke test of the phone tester",
    }
    criteria = [
        {"position": 1, "screen": "android", "text": "Views > Drag and Drop lets you drag one "
         "of the dots onto another dot, and the screen then reports the drop."},
        {"position": 2, "screen": "android", "text": "Views > Expandable Lists > Custom Adapter: "
         "tapping \"People Names\" expands it to show names, and long-pressing a name opens a "
         "menu with \"Sample action\"."},
        {"position": 3, "screen": "ios", "text": "Settings has a General section, and opening it "
         "shows an About entry."},
        {"position": 4, "screen": "ios", "text": "Going back from General returns to the main "
         "Settings list."},
    ]
    t0 = time.monotonic()
    usage = {"modelCalls": 0, "tokensIn": 0, "tokensOut": 0, "costUsd": 0.0}
    ev = await test_apps(FakeBackend(), inputs, criteria, usage, LocalEvidence(), None, t0)
    print("EVIDENCE", json.dumps({k: v for k, v in ev.items() if k != "actions"}, indent=1)[:3000])
    print("ACTIONS", len(ev.get("actions", [])), "USAGE", usage,
          f"TOTAL {time.monotonic() - t0:.0f}s")


if __name__ == "__main__":
    asyncio.run(main())
