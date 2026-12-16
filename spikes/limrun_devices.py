"""Risk check: can TestNinja run and drive cloud Android emulators and iOS simulators on Limrun?

Run from the repo root (needs LIM_API_KEY in .env):

    uv run --with limrun_api --with mcp python spikes/limrun_devices.py discover
    uv run --with limrun_api --with mcp python spikes/limrun_devices.py drive
    uv run --with limrun_api --with mcp python spikes/limrun_devices.py cleanup

discover  starts (or reuses) one Android emulator and one iOS simulator, prints boot times and
          watch links, and saves each device's MCP tool list to recordings/limrun/.
drive     reuses them, opens the sample app in each device's browser over MCP, taps, records,
          and saves screenshots and videos to recordings/limrun/.
cleanup   deletes every instance this spike made.

The agent path being tested: the Python SDK creates and deletes instances, and everything that
touches the screen goes through the instance's own MCP server (status.mcpUrl, bearer = status.token),
which is what an ADK agent would use through an MCP toolset.
"""

from __future__ import annotations

import asyncio
import base64
import json
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import httpx2
from dotenv import load_dotenv
from limrun_api import Limrun
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

OUT = ROOT / "recordings" / "limrun"
LABELS = {"app": "testninja", "spike": "limrun-devices"}
TARGET = "https://ninja-tasks.vercel.app"
SPEC = {"inactivity_timeout": "10m", "hard_timeout": "30m"}


def log(msg: str, t0: float | None = None) -> None:
    prefix = f"[{time.monotonic() - t0:6.1f}s] " if t0 is not None else ""
    print(prefix + msg, flush=True)


def start(client: Limrun, platform: str) -> Any:
    """Create, or reuse, one instance for the platform and return it once it is ready."""
    t0 = time.monotonic()
    api = client.android_instances if platform == "android" else client.ios_instances
    inst = api.create(
        wait=True,
        reuse_if_exists=True,
        metadata={"labels": {**LABELS, "platform": platform}, "display_name": f"testninja-{platform}"},
        spec=SPEC,
    )
    raw = inst.to_dict()
    status = raw.get("status", {})
    log(f"{platform}: {status.get('state')} in {raw.get('spec', {}).get('region')} "
        f"id={raw['metadata']['id']}", t0)
    if status.get("signedStreamUrl"):
        log(f"{platform}: watch link (opens without sign-in): {status['signedStreamUrl'][:90]}...")
    return inst


def mcp_target(inst: Any) -> tuple[str, dict[str, str]]:
    raw = inst.to_dict()["status"]
    return raw["mcpUrl"], {"Authorization": f"Bearer {raw['token']}"}


@asynccontextmanager
async def open_mcp(url: str, headers: dict[str, str]):
    """Streamable HTTP MCP connection to one instance, authenticated with its instance token."""
    timeout = httpx2.Timeout(60, read=300)
    async with httpx2.AsyncClient(headers=headers, timeout=timeout) as http:
        async with streamable_http_client(url, http_client=http) as streams:
            yield streams[0], streams[1]


def save_images(result: Any, stem: str) -> list[str]:
    """Save every image block of an MCP tool result; return the text blocks."""
    texts, n = [], 0
    for block in result.content:
        if block.type == "image":
            n += 1
            ext = "png" if "png" in (getattr(block, "mime_type", None) or getattr(block, "mimeType", "")) else "jpg"
            path = OUT / f"{stem}{'' if n == 1 else f'-{n}'}.{ext}"
            path.write_bytes(base64.b64decode(block.data))
            print(f"    saved {path.relative_to(ROOT)} ({path.stat().st_size // 1024} KB)")
        elif block.type == "text":
            texts.append(block.text)
    return texts


async def call(session: ClientSession, tool: str, args: dict, stem: str | None = None) -> list[str]:
    t0 = time.monotonic()
    res = await session.call_tool(tool, args)
    texts = save_images(res, stem) if stem else [b.text for b in res.content if b.type == "text"]
    joined = " | ".join(texts)
    flag = "ERROR " if getattr(res, "is_error", None) or getattr(res, "isError", None) else ""
    log(f"  {flag}{tool} {json.dumps(args)[:140]} -> {joined[:300]}", t0)
    return texts


async def discover_tools(inst: Any, platform: str) -> None:
    url, headers = mcp_target(inst)
    async with open_mcp(url, headers) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            dump = [{"name": t.name, "description": t.description, "inputSchema": getattr(t, "input_schema", None) or getattr(t, "inputSchema", None)}
                    for t in tools]
            path = OUT / f"{platform}-mcp-tools.json"
            path.write_text(json.dumps(dump, indent=2))
            log(f"{platform}: {len(tools)} MCP tools: {', '.join(t.name for t in tools)} "
                f"(schemas in {path.relative_to(ROOT)})")
            await call(session, f"{platform}-screenshot-and-element-tree", {}, f"{platform}-home")


async def drive_device(inst: Any, platform: str) -> None:
    """Open the sample app, look at it, tap something, and record the whole run."""
    url, headers = mcp_target(inst)
    use = f"{platform}-use"
    look = f"{platform}-screenshot-and-element-tree"
    t0 = time.monotonic()
    async with open_mcp(url, headers) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            rec = await call(session, use, {"actions": [{"kind": "startRecording", "quality": 5}]})
            await call(session, f"{platform}-open-url", {"url": TARGET})
            await call(session, use, {"actions": [{"kind": "wait", "duration": 5000}]})
            tree = await call(session, look, {}, f"{platform}-app")
            (OUT / f"{platform}-app-tree.txt").write_text("\n".join(tree))
            scroll = (
                {"kind": "scrollScreen", "direction": "down", "amount": 400}
                if platform == "android"
                else {"kind": "scroll", "scrollDirection": "down", "scrollAmount": 400}
            )
            await call(session, use, {"actions": [scroll, {"kind": "wait", "duration": 1500}]})
            await call(session, look, {}, f"{platform}-scrolled")
            stop = await call(session, use, {"actions": [{"kind": "stopRecording"}]})
            log(f"{platform}: drive finished", t0)
            await fetch_recording(inst, platform, rec + stop)


async def fetch_recording(inst: Any, platform: str, texts: list[str]) -> None:
    """Download the video if the stop result names a URL."""
    token = inst.to_dict()["status"]["token"]
    for text in texts:
        for word in text.replace('"', " ").replace(",", " ").split():
            if word.startswith("http") and ("record" in word or word.endswith(".mp4")):
                r = httpx.get(word, headers={"Authorization": f"Bearer {token}"}, timeout=120,
                              follow_redirects=True)
                path = OUT / f"{platform}-run.mp4"
                if r.status_code == 200:
                    path.write_bytes(r.content)
                    log(f"{platform}: video saved to {path.relative_to(ROOT)} "
                        f"({len(r.content) // 1024} KB)")
                else:
                    log(f"{platform}: video download {r.status_code}: {r.text[:200]}")
                return
    log(f"{platform}: no recording URL in the tool results; see the texts above")


def cleanup(client: Limrun) -> None:
    for platform, api in (("android", client.android_instances), ("ios", client.ios_instances)):
        for inst in api.list(label_selector="spike=limrun-devices", state="ready"):
            api.delete(inst.metadata.id)
            log(f"{platform}: deleted {inst.metadata.id}")


async def main(mode: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    client = Limrun()
    if mode == "cleanup":
        cleanup(client)
        return
    if mode == "act":  # act <platform> <tool-suffix> '<json args>' [screenshot-stem]
        platform, suffix, args = sys.argv[2], sys.argv[3], json.loads(sys.argv[4])
        inst = start(client, platform)
        url, headers = mcp_target(inst)
        async with open_mcp(url, headers) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                stem = sys.argv[5] if len(sys.argv) > 5 else None
                texts = await call(session, f"{platform}-{suffix}", args, stem)
                if stem:
                    (OUT / f"{stem}-tree.txt").write_text("\n".join(texts))
        return
    t0 = time.monotonic()
    android, ios = await asyncio.gather(
        asyncio.to_thread(start, client, "android"), asyncio.to_thread(start, client, "ios")
    )
    log("both devices ready", t0)
    for inst, platform in ((android, "android"), (ios, "ios")):
        try:
            if mode == "discover":
                await discover_tools(inst, platform)
            else:
                await drive_device(inst, platform)
        except Exception as exc:  # keep going so the other platform still runs
            log(f"{platform}: FAILED {type(exc).__name__}: {exc}")
            for sub in getattr(exc, "exceptions", []):
                log(f"    cause: {type(sub).__name__}: {sub!r}"[:800])
                for sub2 in getattr(sub, "exceptions", []):
                    log(f"      cause: {type(sub2).__name__}: {sub2!r}"[:800])


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "discover"))
