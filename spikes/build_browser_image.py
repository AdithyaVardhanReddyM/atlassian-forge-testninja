"""Build the Daytona image that every test run boots from.

uv run python spikes/build_browser_image.py
Installs Chromium, agent-browser and ffmpeg in a plain sandbox, captures it as
BROWSER_IMAGE, then times a fresh run sandbox booted from that image.
Rerun only when INSTALL_COMMANDS change (bump BROWSER_IMAGE's version first).
"""

import asyncio
import time
from pathlib import Path

from daytona import AsyncDaytona
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from testninja_runner.sandbox import (
    BROWSER_IMAGE,
    INSTALL_COMMANDS,
    BrowserSandbox,
    open_browser_sandbox,
)


async def main() -> None:
    t0 = time.monotonic()
    client = AsyncDaytona()
    base = BrowserSandbox(await client.v2.create(
        name=f"testninja-image-build-{int(time.time())}",
        labels={"app": "testninja", "purpose": "image-build"}))
    try:
        for cmd in INSTALL_COMMANDS:
            print((await base.sh(cmd, timeout=900))[-300:])
        await asyncio.sleep(5)          # let the last writes settle before the snapshot
        image = await base.sandbox.capture_image(name=BROWSER_IMAGE)
        print(f"[{time.monotonic() - t0:5.1f}s] capture accepted {image.id} ({image.name})")
        image = await client.v2.images.get(image.id, wait="ready", timeout=1800)
        print(f"[{time.monotonic() - t0:5.1f}s] image {image.status}: {image.error or ''}")
    finally:
        await base.delete()

    t1 = time.monotonic()
    run = await open_browser_sandbox(client, run_id="imagecheck")
    try:
        print(f"[{time.monotonic() - t1:5.1f}s] run sandbox up from {BROWSER_IMAGE}")
        print(await run.browser("open", "https://demo.playwright.dev/todomvc/"))
        print(f"[{time.monotonic() - t1:5.1f}s] page open in fresh run sandbox")
    finally:
        await run.delete()


if __name__ == "__main__":
    asyncio.run(main())
