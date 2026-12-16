"""Cloud phones for app runs: Limrun devices, driven with agent-device from a Daytona sandbox.

A run that tests a mobile app gets one Limrun device per platform (an Android emulator, an iOS
simulator). The runner creates them over Limrun's REST API with the app build installed at boot,
so the device is ready with the app open. The runner keeps the Limrun API key; the sandbox only
receives each device's own address and token, which work for that device alone and only while it
runs.

agent-device (Callstack, MIT) does the driving inside the sandbox, as agent-browser does for web
runs: compact accessibility snapshots with @e references, taps, typing, swipes, pinches, long
presses, alerts, back, and a screen recording per device. One agent-device daemon serves both
phones; each phone is its own session.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shlex
import time
from dataclasses import dataclass, field

import httpx
from daytona import AsyncDaytona

from .sandbox import RUN_LIFECYCLE, BrowserSandbox, SandboxCommandError

log = logging.getLogger("testninja.devices")

LIMRUN_API = os.environ.get("LIMRUN_API_URL", "https://api.limrun.com").rstrip("/")
DEVICE_IMAGE = "testninja-devices-v1"
AGENT_DEVICE_VERSION = "0.22.4"

# Run on a plain Debian sandbox to produce DEVICE_IMAGE (spikes/build_device_image.py).
# agent-device needs Node 22.12 or newer, which Debian's own package is not.
INSTALL_COMMANDS = (
    ("set -o pipefail; apt-get update -qq && DEBIAN_FRONTEND=noninteractive "
     "apt-get install -y -qq curl ca-certificates xz-utils ffmpeg adb zip unzip >/dev/null"),
    ("set -o pipefail; curl -fsSL https://nodejs.org/dist/v22.21.1/node-v22.21.1-linux-x64.tar.xz"
     " | tar -xJ -C /usr/local --strip-components=1 && node --version"),
    (f"set -o pipefail; npm install -g agent-device@{AGENT_DEVICE_VERSION} 2>&1 | tail -2 "
     "&& agent-device --version"),
    (f"set -o pipefail; agent-device plugins add @agent-device/limrun@{AGENT_DEVICE_VERSION} "
     "2>&1 | tail -2"),
)

# What each platform is called, and the device models a team can pick (Limrun's names).
PLATFORMS = ("android", "ios")
LABEL = {"android": "Android", "ios": "iPhone", "safari": "Safari on iPhone"}
# A run's phone slots: the app on each platform, and Safari (a website on an iPhone, no build).
SLOT_PLATFORM = {"android": "android", "ios": "ios", "safari": "ios"}
MODELS = {
    "android": {"phone": "Android phone", "tablet": "Android tablet",
                "foldable": "Android foldable"},
    "ios": {"iphone": "iPhone 16 Pro", "iphone-se": "iPhone SE", "iphone-17e": "iPhone 17e",
            "iphone-16-pro-max": "iPhone 16 Pro Max", "ipad": "iPad",
            "ipad-pro-13": "iPad Pro 13-inch"},
}
DEFAULT_DEVICE = {"android": {"model": "phone", "os": "15"},
                  "ios": {"model": "iphone", "os": "26"}}


class DeviceError(RuntimeError):
    """A device could not be started; the message is for the person reading the results."""


def device_label(platform: str, device: dict | None, slot: str | None = None) -> str:
    d = {**DEFAULT_DEVICE[platform], **(device or {})}
    name = MODELS[platform].get(d.get("model"), LABEL[platform])
    os_name = "Android" if platform == "android" else ("iPadOS" if "ipad" in d["model"] else "iOS")
    label = f"{name}, {os_name} {d['os']}" if d.get("os") else name
    return f"Safari on {label}" if slot == "safari" else label


@dataclass
class Device:
    """One running Limrun device and the agent-device session that drives it."""

    platform: str
    instance_id: str
    api_url: str
    token: str
    adb_url: str | None
    app_id: str | None
    label: str
    session: str
    # Shell environment that lets agent-device in the sandbox reach this device.
    env: dict = field(default_factory=dict)
    # The run's slot: "android", "ios", or "safari" (an iPhone testing a website in Safari).
    slot: str = ""
    web_url: str | None = None

    def __post_init__(self):
        self.slot = self.slot or self.platform


class Limrun:
    """The few Limrun REST calls a run needs. The API key never leaves the runner."""

    def __init__(self, api_key: str | None = None):
        key = api_key or os.environ.get("LIM_API_KEY") or os.environ.get("LIMRUN_API_KEY")
        if not key:
            raise DeviceError("Mobile testing is not set up on this TestNinja server "
                              "(no device cloud key).")
        self.http = httpx.AsyncClient(base_url=LIMRUN_API, timeout=180,
                                      headers={"Authorization": f"Bearer {key}"})

    async def create(self, platform: str, *, app_url: str | None, device: dict | None,
                     run_id: str, asset_name: str | None = None) -> dict:
        d = {**DEFAULT_DEVICE[platform], **(device or {})}
        spec: dict = {"inactivityTimeout": "10m", "hardTimeout": "45m", "jurisdiction": "us",
                      "model": d["model"]}
        if d.get("os"):
            spec["clues"] = [{"kind": "OSVersion", "osVersion": str(d["os"])}]
        asset = None
        if asset_name:             # a build already in Limrun's own storage
            asset = {"kind": "App", "source": "AssetName", "assetName": asset_name}
        elif app_url and app_url.startswith("https://"):
            asset = {"kind": "App", "source": "URL", "url": app_url}
        if asset:
            if platform == "ios":
                asset["launchMode"] = "ForegroundIfRunning"
            spec["initialAssets"] = [asset]
        body = {"metadata": {"displayName": f"testninja-{run_id}-{platform}",
                             "labels": {"app": "testninja", "run": run_id}},
                "spec": spec}
        path = "/v1/android_instances" if platform == "android" else "/v1/ios_instances"
        r = await self.http.post(path, params={"wait": "true"}, json=body)
        if r.status_code >= 400:
            raise DeviceError(f"The {LABEL[platform]} device could not start: "
                              f"{_limrun_error(r)}")
        inst = r.json()
        status = inst.get("status") or {}
        if status.get("state") != "ready" or not status.get("apiUrl"):
            raise DeviceError(f"The {LABEL[platform]} device did not become ready: "
                              f"{status.get('errorMessage') or status.get('state')}")
        return inst

    async def delete(self, platform: str, instance_id: str) -> None:
        path = "/v1/android_instances" if platform == "android" else "/v1/ios_instances"
        try:
            await self.http.delete(f"{path}/{instance_id}")
        except httpx.HTTPError as err:
            log.warning("could not delete %s: %s", instance_id, err)

    async def close(self) -> None:
        await self.http.aclose()


def _limrun_error(r: httpx.Response) -> str:
    try:
        body = r.json()
        return str(body.get("message") or body.get("error") or body)[:300]
    except ValueError:
        return f"HTTP {r.status_code} {r.text[:200]}"


@dataclass
class DeviceSandbox(BrowserSandbox):
    """The Daytona sandbox where agent-device runs, with every device's environment."""

    devices: dict = field(default_factory=dict)

    def device_env(self) -> str:
        env = {"AGENT_DEVICE_STATE_DIR": "/root/.agent-device", "LIMRUN_KEEP_ALIVE": "1"}
        for dev in self.devices.values():
            env.update(dev.env)
        return "".join(f"{k}={shlex.quote(v)} " for k, v in sorted(env.items()))

    async def ad(self, device: Device, *args: str, timeout: float = 120, check: bool = True,
                 log_as: list[str] | None = None) -> str:
        """One agent-device command on one device, e.g. ad(dev, "press", "@e3")."""
        quoted = lambda parts: (self.device_env() + "agent-device "
                                + " ".join(shlex.quote(a) for a in parts)
                                + f" --session {device.session}")
        return await self.sh(quoted(args), timeout=timeout, check=check,
                             log_as=("agent-device " + " ".join(log_as) + f" --session "
                                     f"{device.session}") if log_as else None)


async def open_device_sandbox(run_id: str, client: AsyncDaytona | None = None) -> DeviceSandbox:
    client = client or AsyncDaytona()
    sbx = await client.v2.create(
        DEVICE_IMAGE,
        name=f"testninja-devices-{run_id}-{int(time.time())}",
        labels={"app": "testninja", "run": run_id, "kind": "devices"},
        lifecycle_policy=RUN_LIFECYCLE,
    )
    return DeviceSandbox(sbx)


async def start_devices(sandbox: DeviceSandbox, limrun: Limrun, apps: dict, devices: dict,
                        run_id: str) -> tuple[dict[str, Device], dict[str, str]]:
    """Start one device per platform in `apps` ({platform: {downloadUrl, appId, ...}}), in
    parallel, connect agent-device to each, and open the app. Returns (devices, problems):
    a platform that could not start is in problems with the reason, not in devices."""
    started: dict[str, Device] = {}
    problems: dict[str, str] = {}

    async def one(slot: str) -> None:
        app = apps[slot]
        platform = SLOT_PLATFORM[slot]
        device = devices.get(slot) or devices.get(platform)
        t0 = time.monotonic()
        try:
            inst = await limrun.create(platform, app_url=app.get("downloadUrl"),
                                       device=device, run_id=f"{run_id}-{slot}",
                                       asset_name=app.get("assetName"))
        except (DeviceError, httpx.HTTPError) as err:
            problems[slot] = str(err)
            return
        st, meta = inst["status"], inst["metadata"]
        env = ({"LIM_ANDROID_INSTANCE_URL": st["apiUrl"], "LIM_ANDROID_INSTANCE_TOKEN": st["token"],
                "LIM_ANDROID_INSTANCE_ADB_URL": st.get("adbWebSocketUrl") or ""}
               if platform == "android" else
               {"LIM_IOS_INSTANCE_URL": st["apiUrl"], "LIM_IOS_INSTANCE_TOKEN": st["token"]})
        started[slot] = Device(
            platform=platform, instance_id=meta["id"], api_url=st["apiUrl"], token=st["token"],
            adb_url=st.get("adbWebSocketUrl"), app_id=app.get("appId"),
            label=device_label(platform, device, slot), session=slot, env=env, slot=slot,
            web_url=app.get("webUrl"))
        log.info("%s ready in %.1fs (%s)", slot, time.monotonic() - t0, meta["id"])

    await asyncio.gather(*(one(p) for p in apps if p in SLOT_PLATFORM))
    sandbox.devices = started
    # The daemon starts with every device's environment; each command repeats it.
    for slot, dev in list(started.items()):
        try:
            await sandbox.ad(dev, "connect", "limrun", "--platform", dev.platform, timeout=120)
        except SandboxCommandError as err:
            problems[slot] = (f"TestNinja could not connect to the {LABEL[slot]} "
                              f"device: {err.output[-300:].strip()}")
            started.pop(slot)
            await limrun.delete(dev.platform, dev.instance_id)
    return started, problems


async def open_app(sandbox: DeviceSandbox, dev: Device) -> str:
    """Bring the app under test to the front (or the website, in Safari); returns the first
    snapshot."""
    if dev.web_url:
        return await sandbox.ad(dev, "open", dev.web_url, timeout=240)
    if not dev.app_id:
        return await sandbox.ad(dev, "snapshot", "-i", timeout=90, check=False)
    return await sandbox.ad(dev, "open", dev.app_id, "--relaunch", timeout=240)


async def stop_devices(limrun: Limrun, devices: dict[str, Device]) -> None:
    await asyncio.gather(*(limrun.delete(d.platform, d.instance_id) for d in devices.values()),
                         return_exceptions=True)
