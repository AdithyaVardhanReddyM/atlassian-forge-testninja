"""Places: a run's browser reaching the app from another country.

The browser always runs in a Daytona sandbox in the United States. For a run from another
place its traffic leaves the internet from that country, through one of two kinds of exit:

- TestNinja's own exit points: a small Compute Engine machine in that country's Google Cloud
  region, one per place, created on first use, started when a run needs it, and stopped by
  itself after twelve minutes with nobody connected. The sandbox reaches it over SSH, which
  gives the browser a SOCKS proxy at 127.0.0.1:1080. The machine's `tunnel` user can only
  forward connections, never to the machine itself, its network or the metadata server, and
  the machine has no service account.
- A team's own proxy (http, https or socks5, with a user and password if needed), for
  countries Google Cloud has no region in, or for residential addresses.

Either way the browser also takes the place's language, time zone and location, and the run
asks Cloudflare how it sees the visitor, so the results can say where the app saw it from.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import shlex
import time

import httpx

log = logging.getLogger("testninja.exits")

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "testninjs")
COMPUTE = f"https://compute.googleapis.com/compute/v1/projects/{PROJECT}"
MACHINE = os.environ.get("TESTNINJA_EXIT_MACHINE", "e2-micro")
IMAGE = "projects/debian-cloud/global/images/family/debian-12"
SOCKS = "socks5://127.0.0.1:1080"
TRACE = "https://www.cloudflare.com/cdn-cgi/trace"

STARTUP = r"""#!/bin/bash
# TestNinja exit point, setup 3. Runs at every boot.
id tunnel >/dev/null 2>&1 || useradd -m -s /usr/sbin/nologin tunnel
install -d -m 700 -o tunnel -g tunnel /home/tunnel/.ssh
key=$(curl -s -H 'Metadata-Flavor: Google' \
  http://metadata.google.internal/computeMetadata/v1/instance/attributes/tunnel-key)
echo "restrict,port-forwarding $key" > /home/tunnel/.ssh/authorized_keys
chown tunnel:tunnel /home/tunnel/.ssh/authorized_keys
chmod 600 /home/tunnel/.ssh/authorized_keys
cat > /etc/ssh/sshd_config.d/10-tunnel.conf <<'EOF'
ClientAliveInterval 30
ClientAliveCountMax 4
MaxStartups 50:30:200
Match User tunnel
  AllowTcpForwarding local
  PermitTTY no
  X11Forwarding no
  AllowAgentForwarding no
  AllowStreamLocalForwarding no
  PermitTunnel no
  PermitListen none
  ForceCommand /usr/sbin/nologin
EOF
systemctl reload ssh 2>/dev/null || systemctl reload sshd
# Forwarded connections never reach this machine, private networks or the metadata server.
command -v nft >/dev/null || (apt-get update -qq && apt-get install -y -qq nftables)
uid=$(id -u tunnel)
nft -f - <<EOF
table inet tnexit
delete table inet tnexit
table inet tnexit {
  chain out {
    type filter hook output priority 0; policy accept;
    meta skuid $uid ip daddr 169.254.169.254 udp dport 53 accept
    meta skuid $uid ip daddr 169.254.169.254 tcp dport 53 accept
    meta skuid $uid ip daddr { 0.0.0.0/8, 127.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16 } reject
    meta skuid $uid ip6 daddr { ::1, fc00::/7, fe80::/10 } reject
  }
}
EOF
# Stop after twelve minutes with no tunnel open.
cat > /usr/local/bin/tn-idle <<'EOF'
#!/bin/bash
f=/run/tn-idle
# Busy only while a tunnel session is open: scanners knocking on port 22 never sign in.
if pgrep -u tunnel >/dev/null; then echo 0 > $f; exit 0; fi
n=$(( $(cat $f 2>/dev/null || echo 0) + 1 )); echo $n > $f
if [ "$n" -ge 12 ]; then /sbin/shutdown -h now; fi
exit 0
EOF
chmod 755 /usr/local/bin/tn-idle
cat > /etc/systemd/system/tn-idle.service <<'EOF'
[Service]
Type=oneshot
ExecStart=/usr/local/bin/tn-idle
EOF
cat > /etc/systemd/system/tn-idle.timer <<'EOF'
[Timer]
OnBootSec=60
OnUnitActiveSec=60
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now tn-idle.timer
"""


class ExitError(RuntimeError):
    """The place could not be reached; the message is written for the people on the ticket."""


def private_key() -> str | None:
    key = os.environ.get("TESTNINJA_EXIT_KEY", "").strip()
    return key + "\n" if key else None


def public_key(private: str) -> str:
    from cryptography.hazmat.primitives import serialization
    key = serialization.load_ssh_private_key(private.encode(), password=None)
    return key.public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode() \
        + " testninja-exit"


async def _token() -> str:
    import google.auth
    import google.auth.transport.requests

    def get() -> str:
        creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        creds.refresh(google.auth.transport.requests.Request())
        return creds.token
    return await asyncio.to_thread(get)


class Compute:
    """The few Compute Engine calls an exit point needs."""

    def __init__(self, token: str):
        self.http = httpx.AsyncClient(timeout=30, headers={"Authorization": f"Bearer {token}"})

    async def close(self) -> None:
        await self.http.aclose()

    async def call(self, method: str, path: str, **kw) -> dict:
        res = await self.http.request(method, f"{COMPUTE}/{path}", **kw)
        if res.status_code == 404:
            return {"_missing": True}
        if res.status_code >= 400:
            raise ExitError(f"Google Cloud refused ({res.status_code}): {res.text[:300]}")
        return res.json() if res.content else {}

    async def wait(self, op: dict, zone: str, seconds: float = 120) -> None:
        name, end = op.get("name"), time.monotonic() + seconds
        while name and time.monotonic() < end:
            cur = await self.call("GET", f"zones/{zone}/operations/{name}")
            if cur.get("status") == "DONE":
                if cur.get("error"):
                    errs = cur["error"].get("errors") or [{}]
                    raise ExitError(errs[0].get("message") or "operation failed")
                return
            await asyncio.sleep(2)

    async def create(self, name: str, zone: str, pub: str) -> None:
        body = {
            "name": name,
            "machineType": f"zones/{zone}/machineTypes/{MACHINE}",
            "labels": {"app": "testninja", "role": "exit"},
            "tags": {"items": ["testninja-exit"]},
            "disks": [{"boot": True, "autoDelete": True, "initializeParams": {
                "sourceImage": IMAGE, "diskSizeGb": "10",
                "diskType": f"zones/{zone}/diskTypes/pd-balanced"}}],
            "networkInterfaces": [{"network": "global/networks/default", "accessConfigs": [
                {"type": "ONE_TO_ONE_NAT", "name": "External NAT"}]}],
            "metadata": {"items": [
                {"key": "startup-script", "value": STARTUP},
                {"key": "tunnel-key", "value": pub},
                {"key": "enable-guest-attributes", "value": "TRUE"},
                {"key": "block-project-ssh-keys", "value": "TRUE"}]},
            "serviceAccounts": [],
            "shieldedInstanceConfig": {"enableSecureBoot": True, "enableVtpm": True,
                                       "enableIntegrityMonitoring": True},
        }
        op = await self.call("POST", f"zones/{zone}/instances", json=body)
        await self.wait(op, zone)

    async def keep_setup(self, inst: dict, zone: str) -> None:
        """A machine made with an older setup script gets the current one (next boot)."""
        meta = inst.get("metadata") or {}
        items = meta.get("items") or []
        if next((i.get("value") for i in items if i.get("key") == "startup-script"), None) \
                == STARTUP:
            return
        items = [i for i in items if i.get("key") != "startup-script"] + [
            {"key": "startup-script", "value": STARTUP}]
        op = await self.call("POST", f"zones/{zone}/instances/{inst['name']}/setMetadata",
                             json={"fingerprint": meta.get("fingerprint"), "items": items})
        await self.wait(op, zone)

    async def host_keys(self, name: str, zone: str) -> list[str]:
        res = await self.call("GET", f"zones/{zone}/instances/{name}/getGuestAttributes",
                              params={"queryPath": "hostkeys/"})
        items = ((res.get("queryValue") or {}).get("items")) or []
        return [f"{i['key']} {i['value']}" for i in items if i.get("key") and i.get("value")]


async def ensure_exit(exit: dict, deadline: float = 180) -> tuple[str, list[str]]:
    """Make sure the place's exit machine is running; returns its address and host keys."""
    region, zone = exit["region"], exit["zone"]
    name = f"tn-exit-{exit['id']}"
    key = private_key()
    if not key:
        raise ExitError("TestNinja's exit points are not set up on this runner.")
    c = Compute(await _token())
    end = time.monotonic() + deadline
    started = False
    try:
        while time.monotonic() < end:
            inst = await c.call("GET", f"zones/{zone}/instances/{name}")
            if inst.get("_missing"):
                log.info("creating exit point %s in %s", name, zone)
                await c.create(name, zone, public_key(key))
                started = True
                continue
            status = inst.get("status")
            if status == "RUNNING":
                ip = next((a.get("natIP") for n in inst.get("networkInterfaces", [])
                           for a in n.get("accessConfigs", []) if a.get("natIP")), None)
                keys = await c.host_keys(name, zone)
                if ip and keys:
                    return ip, keys
            elif status in ("TERMINATED", "STOPPED") and not started:
                log.info("starting exit point %s", name)
                await c.keep_setup(inst, zone)
                op = await c.call("POST", f"zones/{zone}/instances/{name}/start")
                await c.wait(op, zone)
                started = True
                continue
            elif status in ("TERMINATED", "STOPPED"):
                started = False          # it stopped again (idle shutdown raced us): restart
            elif status == "SUSPENDED":
                await c.call("POST", f"zones/{zone}/instances/{name}/resume")
            await asyncio.sleep(3)
    finally:
        await c.close()
    raise ExitError(f"The exit point in {region} did not start in time.")


async def open_tunnel(browser, ip: str, host_keys: list[str], deadline: float = 120) -> None:
    """SSH from the sandbox to the exit point, with a SOCKS proxy at 127.0.0.1:1080."""
    key = private_key()
    known = "".join(f"{ip} {k}\n" for k in host_keys)
    await browser.sh(
        "mkdir -p /root/.tn && chmod 700 /root/.tn && "
        f"echo {shlex.quote(base64.b64encode(key.encode()).decode())} | base64 -d "
        "> /root/.tn/key && chmod 600 /root/.tn/key && "
        f"echo {shlex.quote(base64.b64encode(known.encode()).decode())} | base64 -d "
        "> /root/.tn/known_hosts", log_as="write the exit point's key")
    ssh = ("ssh -f -N -D 127.0.0.1:1080 -i /root/.tn/key "
           "-o UserKnownHostsFile=/root/.tn/known_hosts -o StrictHostKeyChecking=yes "
           "-o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=4 "
           "-o ConnectTimeout=15 -o BatchMode=yes "
           f"tunnel@{ip}")
    end, last = time.monotonic() + deadline, ""
    while time.monotonic() < end:
        # The machine's startup script makes the tunnel user a few seconds after boot.
        out = await browser.sh(f"{ssh} 2>&1; echo EXIT=$?", timeout=30, check=False)
        if out.strip().endswith("EXIT=0"):
            return
        last = out
        await asyncio.sleep(4)
    raise ExitError(f"Could not open the tunnel to the exit point ({last[-200:].strip()}).")


async def seen_from(browser, proxy: str) -> dict:
    """How Cloudflare sees a visitor coming through the proxy: country, its data centre, IP."""
    flag = "--socks5-hostname 127.0.0.1:1080" if proxy == SOCKS else f"-x {shlex.quote(proxy)}"
    out = await browser.sh(f"curl -s -m 15 {flag} {TRACE}", timeout=30, check=False,
                           log_as=f"curl {TRACE} through the place's exit")
    fields = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    return {"country": fields.get("loc"), "colo": fields.get("colo"), "ip": fields.get("ip")}


async def use_place(browser, place: dict, engine: str) -> dict:
    """Route the sandbox's browser through the place's exit and give it the place's language,
    time zone and location (from the first agent-browser command on). Returns what the run
    shows: where the place was seen from, or why it could not be reached."""
    exit = place.get("exit") or {}
    proxy = None
    try:
        if exit.get("kind") == "gcp":
            ip, keys = await ensure_exit(exit)
            await open_tunnel(browser, ip, keys)
            proxy = SOCKS
        elif exit.get("kind") == "proxy" and exit.get("url"):
            proxy = exit["url"]
        seen = await seen_from(browser, proxy) if proxy else {}
    except ExitError as err:
        return {"id": place["id"], "ok": False, "problem": str(err)}
    except Exception as err:  # noqa: BLE001 - reported on the run, never silently ignored
        log.exception("place %s failed", place["id"])
        return {"id": place["id"], "ok": False,
                "problem": f"The exit point could not be reached ({type(err).__name__})."}
    if proxy:
        if not seen.get("country"):
            return {"id": place["id"], "ok": False,
                    "problem": "Traffic did not get through the exit point."}
        browser.env["AGENT_BROWSER_PROXY"] = proxy
        browser.env["AGENT_BROWSER_PROXY_BYPASS"] = "localhost,127.0.0.1"
        browser.proxy = proxy
    if place.get("timezone"):
        browser.env["TZ"] = place["timezone"]
    want = (place.get("country") or "").upper()
    got = (seen.get("country") or "").upper()
    out = {"id": place["id"], "ok": True, "seen": seen, "engine": engine,
           "matches": (not proxy) or not want or got == want}
    if proxy and want and got and got != want:
        out["problem"] = (f"Websites see this exit point as {got}, not {want}; results may not "
                          f"show what visitors in {place.get('name') or want} get.")
    return out

