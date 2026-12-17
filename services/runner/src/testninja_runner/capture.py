"""What the page did while it was tested: every network request, console messages, page errors and
web vitals, each tied to the criterion it happened during.

Network: a HAR recording per browser session (agent-browser `network har`, Chrome and Edge), cut
down inside the sandbox to what a reviewer needs: method, address, status, type, timing, size,
and the bodies of API calls and failed requests. Firefox has no HAR in agent-browser, so its
request list (no timings) is used instead.

Console, page errors and vitals are read and cleared after each criterion is judged, so each
message lands on the criterion that caused it.

Secrets never leave the sandbox unmasked: authorization, cookie and access headers, the test
account password and the preview access values are replaced with "•••" wherever they appear.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import shlex

from .sandbox import BrowserSandbox

log = logging.getLogger("testninja.capture")

MASK = "•••"
SECRET_HEADERS = re.compile(
    r"^(authorization|proxy-authorization|cookie|set-cookie|x-api-key|api-key|apikey|"
    r"x-auth-token|x-access-token|x-csrf-token|x-xsrf-token|x-vercel-protection-bypass|"
    r"x-vercel-set-bypass-cookie|cf-access-client-id|cf-access-client-secret)$", re.I)
IGNORED = re.compile(r"/favicon\.ico($|\?)|google-analytics|googletagmanager|doubleclick|"
                     r"/_vercel/(insights|speed-insights)|sentry\.io|segment\.(io|com)|"
                     r"hotjar|clarity\.ms|^data:|^blob:|^chrome-extension:", re.I)

# Runs in the sandbox: HAR in, a compact JSON list out. Bodies are kept for API calls (JSON, XML,
# text from fetch/XHR) and for failed requests, and cut to a size a reviewer can read.
HAR_REDUCER = r"""
const fs=require('fs');
const [inp,out,sec]=process.argv.slice(1);
const secrets=JSON.parse(Buffer.from(sec||'W10=','base64').toString()).filter(s=>s&&s.length>=4);
const SECRET=/^(authorization|proxy-authorization|cookie|set-cookie|x-api-key|api-key|apikey|x-auth-token|x-access-token|x-csrf-token|x-xsrf-token|x-vercel-protection-bypass|x-vercel-set-bypass-cookie|cf-access-client-id|cf-access-client-secret)$/i;
const IGN=/\/favicon\.ico($|\?)|google-analytics|googletagmanager|doubleclick|\/_vercel\/(insights|speed-insights)|sentry\.io|segment\.(io|com)|hotjar|clarity\.ms|^data:|^blob:|^chrome-extension:/i;
const mask=t=>{if(t==null)return t;t=String(t);for(const s of secrets)t=t.split(s).join('•••');return t};
const hdrs=l=>Object.fromEntries((l||[]).map(h=>[h.name.toLowerCase(),SECRET.test(h.name)?'•••':mask(h.value).slice(0,300)]));
let h;try{h=JSON.parse(fs.readFileSync(inp,'utf8'))}catch(e){fs.writeFileSync(out,'[]');process.exit(0)}
let total=0;const rows=[];
for(const e of (h.log&&h.log.entries)||[]){
  const req=e.request||{},res=e.response||{},c=res.content||{};
  if(!req.url||IGN.test(req.url))continue;
  const mime=(c.mimeType||'').toLowerCase(),status=res.status||0;
  const type=(e._resourceType||'').toLowerCase()||(/json|xml|graphql/.test(mime)?'fetch':/html/.test(mime)?'document':/javascript/.test(mime)?'script':/css/.test(mime)?'stylesheet':/image/.test(mime)?'image':/font/.test(mime)?'font':'other');
  const api=/json|xml|graphql|text\/plain|x-www-form/.test(mime)||/xhr|fetch/.test(type);
  const failed=status>=400||status===0;
  const keep=(api||failed)&&!/image|font|video|audio/.test(mime)&&total<1500000;
  const resBody=keep&&c.text?mask(c.encoding==='base64'?Buffer.from(c.text,'base64').toString('utf8'):c.text).slice(0,16000):null;
  const reqBody=req.postData&&req.postData.text?mask(req.postData.text).slice(0,8000):null;
  total+=(resBody||'').length+(reqBody||'').length;
  rows.push({t:Date.parse(e.startedDateTime),ms:Math.round(e.time||0),method:req.method,url:mask(req.url).slice(0,2000),
    status,statusText:res.statusText||'',type,mime:mime.split(';')[0],size:Math.max(c.size||0,res.bodySize||0),
    error:e._failureText||res._error||null,api,
    reqHeaders:keep?hdrs(req.headers):undefined,resHeaders:keep?hdrs(res.headers):undefined,reqBody,resBody});
}
rows.sort((a,b)=>a.t-b.t);
fs.writeFileSync(out,JSON.stringify(rows.slice(-800)));
"""


def masker(secrets: list[str]):
    keep = [s for s in secrets if s and len(s) >= 4]

    def mask(text):
        if text is None:
            return None
        text = str(text)
        for s in keep:
            text = text.replace(s, MASK)
        return text
    return mask


def mask_headers(headers: dict | None, mask) -> dict:
    return {str(k).lower(): (MASK if SECRET_HEADERS.match(str(k)) else (mask(v) or "")[:300])
            for k, v in (headers or {}).items()}


async def start_network(browser: BrowserSandbox, engine: str) -> bool:
    """Start the HAR recording before the first page load (Chrome and Edge)."""
    if engine == "firefox":
        await browser.browser("network", "requests", "--clear", check=False)
        return False
    out = await browser.browser("network", "har", "start", "--content", "text", check=False)
    return "started" in out.lower() or "✓" in out


async def stop_network(browser: BrowserSandbox, name: str, har: bool,
                       secrets: list[str]) -> list[dict]:
    """Stop the recording and return the compact request list (epoch ms in `t`)."""
    mask = masker(secrets)
    if not har:
        return await request_list(browser, mask)
    remote = f"/tmp/{name}.har"
    await browser.browser("network", "har", "stop", remote, check=False, timeout=180)
    encoded = base64.b64encode(json.dumps(secrets).encode()).decode()
    await browser.sh(f"node -e {shlex.quote(HAR_REDUCER)} {remote} /tmp/{name}.json {encoded}",
                     timeout=180, check=False,
                     log_as=f"node -e <har reducer> {remote} /tmp/{name}.json <secrets>")
    out = await browser.sh(f"cat /tmp/{name}.json", timeout=120, check=False)
    try:
        rows = json.loads(out)
        return rows if isinstance(rows, list) else []
    except json.JSONDecodeError:
        log.warning("network log unreadable (%d chars)", len(out))
        return await request_list(browser, mask)


async def request_list(browser: BrowserSandbox, mask) -> list[dict]:
    """The page's requests without timings (Firefox, or when the HAR failed)."""
    raw = await browser.browser("network", "requests", "--json", check=False, timeout=60)
    try:
        reqs = json.loads(raw)["data"]["requests"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return []
    rows = []
    for q in reqs[-800:]:
        url = q.get("url") or ""
        if IGNORED.search(url):
            continue
        status = q.get("status") or 0
        mime = (q.get("mimeType") or "").lower()
        rows.append({"t": int(q.get("timestamp") or 0), "ms": None, "method": q.get("method"),
                     "url": mask(url)[:2000], "status": status, "statusText": "",
                     "type": (q.get("resourceType") or "other").lower(),
                     "mime": mime.split(";")[0], "size": None, "error": None,
                     "api": bool(re.search(r"json|xml|graphql", mime))
                     or (q.get("resourceType") or "").lower() in ("xhr", "fetch"),
                     "reqHeaders": mask_headers(q.get("headers"), mask),
                     "resHeaders": mask_headers(q.get("responseHeaders"), mask),
                     "reqBody": None, "resBody": None})
    return rows


def place(rows: list[dict], *, rec_epoch_ms: float, base: float, windows: list[tuple],
          screen: str) -> list[dict]:
    """Give each request its offset in the run's video (`at`) and the criterion whose window it
    fell in (`position`; None for the page loading before the first criterion)."""
    out = []
    for r in rows:
        at = round((r["t"] - rec_epoch_ms) / 1000 + base, 1) if r.get("t") else None
        pos = None
        if at is not None:
            for start, end, p in windows:
                if start - 0.5 <= at <= end + 0.5:
                    pos = p
                    break
        out.append({**r, "at": at, "position": pos, "screen": screen})
    return out


SEP = "@@TESTNINJA@@"


async def after_criterion(browser: BrowserSandbox, *, engine: str, position: int, at: float,
                          screen: str, mask) -> tuple[list[dict], dict | None]:
    """Console messages and page errors since the last criterion, then clear them; the page's
    web vitals; and the address the page is on. Returns (messages, vitals, url)."""
    cmds = [["console", "--json"], ["console", "--clear"], ["errors", "--json"],
            ["errors", "--clear"], ["get", "url"]]
    if engine != "firefox":
        cmds.append(["vitals", "--json"])
    try:
        outs = await browser.browser_many(cmds, separator=SEP)
    except Exception as err:  # evidence must never cost a result
        log.warning("console read failed: %s", err)
        return [], None, None
    lines = [x.strip() for x in outs[4].splitlines() if x.strip().startswith("http")]
    page_url = lines[-1] if lines else None
    messages: list[dict] = []
    try:
        for m in json.loads(outs[0])["data"]["messages"][-100:]:
            text = mask(m.get("text") or "")
            if not text.strip() or "Download the React DevTools" in text:
                continue
            level = {"warning": "warn"}.get(m.get("type"), m.get("type") or "log")
            messages.append({"level": level, "text": text[:2000], "position": position,
                             "at": at, "screen": screen})
    except (json.JSONDecodeError, KeyError, TypeError, IndexError):
        pass
    try:
        for e in json.loads(outs[2])["data"]["errors"][-50:]:
            text = e.get("message") or e.get("text") or json.dumps(e)[:500] \
                if isinstance(e, dict) else str(e)
            messages.append({"level": "uncaught", "text": mask(text)[:2000],
                             "position": position, "at": at, "screen": screen})
    except (json.JSONDecodeError, KeyError, TypeError, IndexError):
        pass
    vitals = None
    if len(outs) > 5:
        try:
            v = json.loads(outs[5])["data"]
            lcp = (v.get("lcp") or {}).get("startTime")
            vitals = {"url": mask(v.get("url")), "lcp": lcp, "fcp": v.get("fcp"),
                      "cls": (v.get("cls") or {}).get("score"), "inp": v.get("inp"),
                      "ttfb": v.get("ttfb"), "position": position, "screen": screen}
            if all(vitals[k] is None for k in ("lcp", "fcp", "cls", "inp", "ttfb")):
                vitals = None
        except (json.JSONDecodeError, KeyError, TypeError, IndexError, AttributeError):
            pass
    return messages, vitals, page_url


def summarise_failures(network: list[dict], messages: list[dict]) -> tuple[list[dict], list[dict]]:
    """The old evidence lists (failed requests, console errors) from the full logs, for the
    places that still read them: the pull request comment, report pages, the summary."""
    failed = [{"method": r["method"], "url": r["url"][:500], "type": r["type"],
               "status": str(r["status"] or "no response"), "position": r.get("position"),
               "screen": r.get("screen")}
              for r in network if (r.get("status") or 0) >= 400
              # No status: failed in a HAR (it has timings), still pending in a request list.
              or (not r.get("status") and (r.get("error") or r.get("ms") is not None))]
    errors = [{"kind": "uncaught" if m["level"] == "uncaught" else "console.error",
               "text": m["text"][:500], "position": m.get("position"), "screen": m.get("screen")}
              for m in messages if m["level"] in ("error", "uncaught")]
    seen, unique = set(), []
    for e in errors:
        if e["text"] not in seen:
            seen.add(e["text"])
            unique.append(e)
    return failed[:50], unique[:50]
