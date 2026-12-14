"""Check: recording with a visible cursor, plus hover, drag and scroll (no model calls).

uv run python spikes/cursor_gestures.py
"""

import asyncio
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from testninja_runner.sandbox import open_browser_sandbox

BASE = "https://the-internet.herokuapp.com"


async def main() -> None:
    t0 = time.monotonic()
    b = await open_browser_sandbox(run_id="cursorcheck")
    try:
        await b.browser("set", "viewport", "1280", "800")
        await b.browser("open", f"{BASE}/hovers")
        await b.start_recording("/tmp/gestures.webm")
        await b.browser("hover", ".figure:nth-of-type(1) img")
        print("hover caption visible:", await b.browser("is", "visible", ".figure:nth-of-type(1) .figcaption"))
        await b.browser("wait", "800")
        await b.browser("hover", ".figure:nth-of-type(2) img")
        await b.browser("wait", "800")

        await b.browser("open", f"{BASE}/drag_and_drop")
        await b.browser("wait", "500")
        await b.browser("drag", "#column-a", "#column-b", "--human")
        print("after drag, column A header:", await b.browser("get", "text", "#column-a header"))
        await b.browser("wait", "800")

        await b.browser("open", f"{BASE}/large")
        await b.browser("scroll", "down", "1200")
        await b.browser("wait", "500")
        await b.browser("scroll", "right", "600")
        await b.browser("wait", "800")
        print(await b.stop_recording())
        print(await b.sh("ls -la /tmp | grep -i -E 'gestures|contact|png' || true"))
        out = ROOT / "recordings"
        out.mkdir(exist_ok=True)
        await b.download("/tmp/gestures.webm", str(out / "spike-gestures.webm"))
        await b.download("/tmp/gestures.contact-sheet.png", str(out / "spike-gestures-contact-sheet.png"))
        print(f"done in {time.monotonic() - t0:.1f}s")
    finally:
        await b.delete()


if __name__ == "__main__":
    asyncio.run(main())
