"""Check: desktop, tablet and phone in one run, each recorded on its own, joined into one video
(no model calls). Uses the runner's own helpers.

uv run python spikes/screen_sizes.py
"""

import asyncio
import json
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from testninja_runner.main import join_recordings, use_screen, video_seconds  # noqa: E402
from testninja_runner.sandbox import open_browser_sandbox  # noqa: E402

URL = "https://ninja-tasks.vercel.app"
PROBE = ("JSON.stringify([innerWidth, innerHeight, devicePixelRatio, "
         "matchMedia('(pointer: coarse)').matches, navigator.maxTouchPoints])")


async def main() -> None:
    t0 = time.monotonic()
    b = await open_browser_sandbox(run_id="screencheck")
    out = ROOT / "recordings" / "screen-sizes"
    out.mkdir(parents=True, exist_ok=True)
    parts, total = [], 0.0
    try:
        for k, screen in enumerate(("desktop", "tablet", "phone")):
            await use_screen(b, screen)
            await b.browser("open", URL, timeout=60)
            print(screen, "page sees", await b.browser("eval", PROBE))
            part = f"/tmp/screen-{k}.webm"
            await b.start_recording(part)
            await b.browser("wait", "1500")
            await b.browser("scroll", "down", "300", check=False)
            await b.browser("wait", "1000")
            await b.stop_recording()
            secs = await video_seconds(b, part)
            total += secs or 0
            print(screen, "part", secs, "s")
            parts.append(part)
        await join_recordings(b, parts, "/tmp/run.webm")
        probe = await b.sh("ffprobe -v error -show_entries stream=width,height:format=duration "
                           "-of json /tmp/run.webm")
        print("joined", json.loads(probe), "expected about", round(total, 1), "s")
        await b.download("/tmp/run.webm", str(out / "joined.webm"))
    finally:
        await b.delete()
        print(f"{time.monotonic() - t0:.0f}s")


if __name__ == "__main__":
    asyncio.run(main())
