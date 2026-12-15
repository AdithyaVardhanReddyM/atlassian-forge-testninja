"""Getting into the preview: wait until it answers, and say plainly what stands in the way.

The check runs inside the run's Daytona sandbox (Node's fetch), never on TestNinja's own
servers, so a preview address can't make TestNinja reach anything private. Access headers (a
Vercel bypass secret, a password, a service token) are passed in base64 and masked in logs; the
browser then sends them to the preview's own address only (agent-browser --headers).

The wording of describe() matches previews.describe_response in the backend.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
import shlex
import time
from urllib.parse import urlparse

from .sandbox import BrowserSandbox

PROBE_JS = (
    "const [u,h]=process.argv.slice(1);"
    "const hd=JSON.parse(Buffer.from(h,'base64').toString());"
    "fetch(u,{headers:{'user-agent':'Mozilla/5.0 (TestNinja preview check)',...hd},"
    "redirect:'manual',signal:AbortSignal.timeout(15000)})"
    ".then(async r=>{let b='';try{b=(await r.text()).slice(0,4000)}catch(e){}"
    "console.log(JSON.stringify({status:r.status,headers:Object.fromEntries(r.headers),"
    "location:r.headers.get('location')||'',body:b}))})"
    ".catch(e=>console.log(JSON.stringify({error:String((e.cause&&e.cause.code)||e.name||e)})))"
)
# Statuses worth waiting on: the preview is still being deployed or warming up.
RETRY_STATUSES = {404, 408, 425, 429, 500, 502, 503, 504}


def host_matches(host: str | None, pattern: str) -> bool:
    """Same rule as previews.host_matches: '*' stands for any run of letters, digits, dots
    and hyphens."""
    if not host:
        return False
    rx = "^" + re.escape(pattern.lower()).replace(r"\*", "[a-z0-9.-]*") + "$"
    return bool(re.match(rx, host.lower().rstrip(".")))


def host_allowed(url_or_host: str | None, patterns: list[str] | None) -> bool:
    """Whether an address is one of the run's trusted addresses. None means the backend sent
    no list (an older backend): allow, as before."""
    if patterns is None:
        return True
    value = (url_or_host or "").strip()
    host = urlparse(value).hostname if "://" in value else value.split("/")[0]
    return any(host_matches(host, p) for p in patterns)


def describe(res: dict) -> tuple[bool, str | None]:
    """(reachable, problem) for one check of the preview."""
    if res.get("error"):
        return False, f"The preview address did not answer ({res['error']})."
    status = int(res.get("status") or 0)
    headers = {k.lower(): str(v) for k, v in (res.get("headers") or {}).items()}
    body = (res.get("body") or "").lower()
    location = res.get("location") or ""
    if "vercel.com/sso-api" in location or (status == 401 and (
            "vercel" in headers.get("server", "").lower() or "vercel" in body)):
        return False, ("Vercel asks for a login before the preview loads (Vercel "
                       "Authentication). Add a Vercel protection bypass secret for this address "
                       "under Preview access in TestNinja settings.")
    if "cloudflareaccess.com" in location:
        return False, ("Cloudflare Access asks for a login before the preview loads. Add a "
                       "service token under Preview access in TestNinja settings.")
    if status == 401 and "basic" in headers.get("www-authenticate", "").lower():
        return False, ("The preview asks for a username and password. Add them under Preview "
                       "access in TestNinja settings.")
    if status in (401, 403):
        return False, (f"The preview refused access (HTTP {status}). If it is protected by a "
                       "password or header, add it under Preview access in TestNinja settings; "
                       "if it only allows certain IP addresses, allow TestNinja's.")
    if status in RETRY_STATUSES:
        return False, f"The preview answered HTTP {status}."
    return True, None


async def probe(browser: BrowserSandbox, url: str, headers: dict) -> dict:
    encoded = base64.b64encode(json.dumps(headers).encode()).decode()
    cmd = f"node -e {shlex.quote(PROBE_JS)} {shlex.quote(url)} {encoded}"
    out = await browser.sh(cmd, timeout=40, check=False,
                           log_as=f"node -e <preview check> {shlex.quote(url)} <access>")
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                break
    return {"error": "no answer from the check"}


async def wait_until_ready(browser: BrowserSandbox, url: str, headers: dict, *,
                           max_wait: float = 180, interval: float = 10) -> str | None:
    """Wait for the preview to answer. Returns None when it is ready, or the problem to report
    for every criterion. A login wall stops the wait at once: waiting will not remove it."""
    deadline = time.monotonic() + max_wait
    while True:
        res = await probe(browser, url, headers)
        ok, problem = describe(res)
        if ok:
            return None
        if not (res.get("error") or int(res.get("status") or 0) in RETRY_STATUSES):
            return problem
        if time.monotonic() + interval > deadline:
            minutes = max(1, round(max_wait / 60))
            unit = "minute" if minutes == 1 else "minutes"
            return f"{problem} TestNinja waited {minutes} {unit} for it to come up."
        await asyncio.sleep(interval)
