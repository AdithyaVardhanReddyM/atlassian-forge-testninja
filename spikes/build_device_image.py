"""Build the Daytona image that every phone run's sandbox boots from.

uv run --package testninja-runner python spikes/build_device_image.py
Installs Node 22, agent-device with its Limrun plugin, adb and ffmpeg in a plain sandbox,
captures it as DEVICE_IMAGE, then checks a fresh sandbox booted from that image.
Rerun only when INSTALL_COMMANDS change (bump DEVICE_IMAGE's version first).
"""

import asyncio
import time
from pathlib import Path

from daytona import AsyncDaytona
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from testninja_runner.devices import (  # noqa: E402
    DEVICE_IMAGE,
    INSTALL_COMMANDS,
    open_device_sandbox,
)
from testninja_runner.sandbox import BrowserSandbox  # noqa: E402


async def main() -> None:
    t0 = time.monotonic()
    client = AsyncDaytona()
    base = BrowserSandbox(await client.v2.create(
        name=f"testninja-device-image-build-{int(time.time())}",
        labels={"app": "testninja", "purpose": "image-build"}))
    try:
        for cmd in INSTALL_COMMANDS:
            print((await base.sh(cmd, timeout=900))[-300:], flush=True)
        image = await base.sandbox.capture_image(name=DEVICE_IMAGE)
        print(f"[{time.monotonic() - t0:5.1f}s] captured image {image.id} ({image.name})")
    finally:
        await base.delete()

    t1 = time.monotonic()
    run = await open_device_sandbox("imagecheck", client)
    try:
        print(f"[{time.monotonic() - t1:5.1f}s] run sandbox up from {DEVICE_IMAGE}")
        print(await run.sh("node --version && agent-device --version && adb version | head -1 "
                           "&& ls /root/.agent-device/plugins"))
    finally:
        await run.delete()


if __name__ == "__main__":
    asyncio.run(main())
