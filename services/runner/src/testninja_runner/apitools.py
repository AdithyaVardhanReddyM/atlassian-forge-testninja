"""API testing: the tester calls the team's API, checks the answers, and chains values between
API calls and the app.

- `api_request` sends a request from the run's sandbox (never from TestNinja's servers), only to
  the team's own addresses. Saved preview access headers for that address are added for it, and
  `{{password}}` becomes the test account's password where the password may be used.
- `check_response` decides pass or fail in code, not by the model: status, headers, timing and
  any value in the JSON body (`body.items[0].quantity`), with plain operators. A criterion whose
  check failed cannot be recorded as passed.
- `save_value` / `remember_value` keep a value (an order number from a response or from the
  page) for later steps as `{{name}}`, in API calls and in text typed into the app.
- `page_requests` / `request_detail` read the requests the app itself sent, so a criterion such
  as "saving sends done=true" can be checked on the real request.

Every call, check and saved value becomes evidence on the criterion it was made for.
"""

from __future__ import annotations

import base64
import json
import re
import shlex
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

import regex

from .access import host_allowed
from .capture import mask_headers, masker

FETCH_JS = (
    "const s=JSON.parse(Buffer.from(process.argv[1],'base64').toString());const t=Date.now();"
    "fetch(s.url,{method:s.method,headers:s.headers,body:s.body||undefined,redirect:'follow',"
    "signal:AbortSignal.timeout(s.timeout||30000)}).then(async r=>{const b=Buffer.from(await "
    "r.arrayBuffer());console.log(JSON.stringify({status:r.status,statusText:r.statusText,"
    "ms:Date.now()-t,headers:Object.fromEntries(r.headers),size:b.length,url:r.url,"
    "body:b.toString('utf8').slice(0,200000)}))}).catch(e=>console.log(JSON.stringify({error:"
    "String((e.cause&&e.cause.code)||e.name||e),message:String(e.message||''),ms:Date.now()-t})))")

OPERATORS = ("equals", "not_equals", "contains", "not_contains", "exists", "not_exists",
             "greater_than", "less_than", "at_least", "at_most", "matches", "is_type",
             "length_equals")
# "matches" checks: at most this much of the value, for at most this long.
MATCH_LIMIT = 2_000_000
MATCH_SECONDS = 2.0
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
VALUE = re.compile(r"\{\{\s*([A-Za-z_][\w.-]*)\s*\}\}")


@dataclass
class ApiState:
    """API calls, checks and saved values of one tester."""

    calls: list[dict] = field(default_factory=list)       # evidence (masked)
    raw: dict = field(default_factory=dict)              # id -> parsed response, for checks
    checks: list[dict] = field(default_factory=list)
    values: dict = field(default_factory=dict)           # name -> value
    saved: list[dict] = field(default_factory=list)      # evidence of saved values
    page_ids: dict = field(default_factory=dict)         # P3 -> agent-browser requestId
    taken: int = 0                                       # evidence already given to a result
    taken_checks: int = 0
    taken_saved: int = 0

    def since_last_result(self) -> dict | None:
        """Calls, checks and values made since the last recorded result (they belong to the
        criterion being recorded now)."""
        calls, checks, saved = (self.calls[self.taken:], self.checks[self.taken_checks:],
                                self.saved[self.taken_saved:])
        self.taken, self.taken_checks, self.taken_saved = (len(self.calls), len(self.checks),
                                                           len(self.saved))
        if not (calls or checks or saved):
            return None
        return {"calls": calls, "checks": checks, "values": saved}

    def open_failed_checks(self) -> list[dict]:
        return [c for c in self.checks[self.taken_checks:] if not c["passed"]]


def resolve(data, path: str):
    """`body.items[0].quantity`, `status`, `headers.content-type`, `body.items.length`.
    Returns (found, value)."""
    path = (path or "").strip()
    if path.startswith("$"):
        path = "body" + path[1:]
    tokens = re.findall(r"[^.\[\]]+|\[\d+\]|\[\"[^\"]*\"\]|\['[^']*'\]", path)
    cur = data
    for tok in tokens:
        if tok.startswith("["):
            key = tok[1:-1].strip("'\"")
            if key.isdigit() and isinstance(cur, list):
                i = int(key)
                if i >= len(cur):
                    return False, None
                cur = cur[i]
                continue
            tok = key
        if tok == "length" and isinstance(cur, (list, str, dict)):
            cur = len(cur)
            continue
        if isinstance(cur, dict):
            lowered = {str(k).lower(): k for k in cur}
            if tok in cur:
                cur = cur[tok]
            elif tok.lower() in lowered:
                cur = cur[lowered[tok.lower()]]
            else:
                return False, None
        elif isinstance(cur, list) and tok.isdigit() and int(tok) < len(cur):
            cur = cur[int(tok)]
        else:
            return False, None
    return True, cur


def literal(text: str):
    """The expected value as the model wrote it: a number, true/false/null, JSON, or text."""
    t = (text or "").strip()
    try:
        return json.loads(t)
    except (json.JSONDecodeError, ValueError):
        return t.strip('"')


def compare(found: bool, actual, operator: str, expected: str) -> bool:
    exp = literal(expected)
    if operator == "exists":
        return found and actual is not None
    if operator == "not_exists":
        return not found or actual is None
    if not found:
        return False
    if operator in ("equals", "not_equals"):
        same = actual == exp or (not isinstance(actual, (dict, list))
                                 and str(actual).strip() == str(exp).strip())
        if isinstance(actual, (int, float)) and isinstance(exp, (int, float)):
            same = abs(float(actual) - float(exp)) < 1e-9
        return same if operator == "equals" else not same
    if operator in ("contains", "not_contains"):
        if isinstance(actual, list):
            hit = exp in actual or any(str(exp) == str(a) for a in actual) \
                or any(isinstance(a, dict) and isinstance(exp, dict)
                       and all(a.get(k) == v for k, v in exp.items()) for a in actual)
        elif isinstance(actual, dict):
            hit = str(exp) in actual or (isinstance(exp, dict)
                                         and all(actual.get(k) == v for k, v in exp.items()))
        else:
            hit = str(exp).lower() in str(actual).lower()
        return hit if operator == "contains" else not hit
    if operator in ("greater_than", "less_than", "at_least", "at_most"):
        try:
            a, e = float(actual), float(exp)
        except (TypeError, ValueError):
            return False
        return {"greater_than": a > e, "less_than": a < e, "at_least": a >= e,
                "at_most": a <= e}[operator]
    if operator == "matches":
        # The pattern comes from the model: give it a time limit, or a pattern such as
        # "[\s\S]*x[\s\S]*" on a large script stalls the whole run (quadratic backtracking).
        try:
            return regex.search(str(exp), str(actual)[:MATCH_LIMIT], timeout=MATCH_SECONDS) \
                is not None
        except (regex.error, TimeoutError):
            return False
    if operator == "is_type":
        kinds = {"string": str, "number": (int, float), "boolean": bool, "array": list,
                 "object": dict, "null": type(None)}
        want = kinds.get(str(exp).lower())
        if want is None:
            return False
        if str(exp).lower() == "number" and isinstance(actual, bool):
            return False
        return isinstance(actual, want)
    if operator == "length_equals":
        try:
            return len(actual) == int(exp)
        except (TypeError, ValueError):
            return False
    return False


def short(value, limit: int = 160) -> str:
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def parse_body(text: str | None, headers: dict | None):
    if text is None:
        return None
    ctype = (headers or {}).get("content-type", "")
    if "json" in ctype or text[:1] in "[{":
        try:
            return json.loads(text)
        except (json.JSONDecodeError, ValueError):
            pass
    return text


def api_tools(state, *, sandbox, run_shell, api_hosts: list[str] | None,
              password_hosts: list[str] | None, access_for, secrets: list[str],
              browser=None) -> list:
    """The API tools for a tester. `state` has `.api` (ApiState), `.password`, `.offset()`,
    `.current_position()` and `.step(...)`; `run_shell(cmd, log_as)` runs in the sandbox;
    `access_for(url)` returns saved access headers for an address; `browser` (the browser
    sandbox) enables the page's own requests and session."""
    api: ApiState = state.api
    mask = masker(secrets + ([state.password] if state.password else []))

    def fill_values(text: str, host: str | None) -> tuple[str, str | None]:
        """{{name}} -> saved value. Returns (text, error)."""
        def sub(m):
            name = m.group(1)
            if name == "password":
                return "\x00PASSWORD\x00"
            return str(api.values.get(name, m.group(0)))
        out = VALUE.sub(sub, text or "")
        if "\x00PASSWORD\x00" in out:
            if not state.password:
                return out, "This run has no saved password for {{password}}."
            if password_hosts is not None and not host_allowed(host, password_hosts):
                return out, (f"TestNinja does not send the test password to {host}: it is not "
                             "one of the team's addresses.")
            out = out.replace("\x00PASSWORD\x00", state.password)
        missing = [m.group(1) for m in VALUE.finditer(out)]
        if missing:
            return out, (f"No saved value named {missing[0]}. Save it first with save_value "
                         "or remember_value.")
        return out, None

    async def api_request(method: str, url: str, body: str = "", headers: str = "",
                          use_page_session: bool = False) -> str:
        """Call an API of the app under test and see its answer. Use it for criteria about
        an API, or to check data behind the screen (that an order was stored, a total).

        method: GET, POST, PUT, PATCH, DELETE.
        url: the full address, e.g. "https://api.staging.acme.com/v1/orders/{{order_id}}".
            {{name}} inserts a value saved earlier; {{password}} the test account password.
        body: the request body as JSON text (or form text), for POST/PUT/PATCH.
        headers: extra headers as a JSON object, e.g. {"Accept": "application/json"}. Saved
            access headers for the address are added automatically; don't ask for tokens.
        use_page_session: true to send the request from the open page, with the signed-in
            user's cookies (only for addresses the page itself may call).
        Returns an id such as R1, the status, timing and the (shortened) response. Check it
        with check_response; read more of it with check_response's `actual` value."""
        method = (method or "GET").upper()
        if method not in METHODS:
            return f"ERROR: method must be one of {', '.join(METHODS)}."
        target = urlparse(url if "://" in url else f"https://{url}")
        host = target.hostname
        if not host:
            return "ERROR: give a full address such as https://api.example.com/v1/items."
        if api_hosts is not None and not host_allowed(host, api_hosts):
            return (f"ERROR: {host} is not one of the team's addresses, so TestNinja does not "
                    "call it. Record could_not_verify with the blocker \"API address not "
                    f"allowed\" and say a Jira admin can add {host} under Previews > Team "
                    "addresses in TestNinja settings.")
        real_url, err = fill_values(target.geturl(), host)
        if err:
            return f"ERROR: {err}"
        real_body, err = fill_values(body or "", host)
        if err:
            return f"ERROR: {err}"
        extra: dict = {}
        if headers.strip():
            try:
                extra = {str(k): str(v) for k, v in json.loads(headers).items()}
            except (json.JSONDecodeError, AttributeError):
                return "ERROR: headers must be a JSON object."
        for k in list(extra):
            extra[k], err = fill_values(extra[k], host)
            if err:
                return f"ERROR: {err}"
        if real_body and not any(k.lower() == "content-type" for k in extra):
            extra["Content-Type"] = ("application/json" if real_body.strip()[:1] in "[{"
                                     else "application/x-www-form-urlencoded")
        saved = {str(k).lower(): v for k, v in (await access_for(real_url)).items()}
        sent_headers = {**saved, **extra}
        call_id = f"R{len([c for c in api.calls if c['source'] == 'agent']) + 1}"
        state.step("api", f"{method} {short(mask(real_url), 140)}")
        started = time.monotonic()
        if use_page_session and browser is not None:
            res = await _page_fetch(browser, method, real_url, real_body, sent_headers)
        else:
            spec = {"method": method, "url": real_url, "headers": sent_headers,
                    "body": real_body or None}
            encoded = base64.b64encode(json.dumps(spec).encode()).decode()
            out = await run_shell(f"node -e {shlex.quote(FETCH_JS)} {encoded}",
                                  f"node -e <api request> {method} {mask(real_url)}")
            res = _last_json(out) or {"error": "no answer", "message": out[-300:]}
        res.setdefault("ms", round((time.monotonic() - started) * 1000))
        parsed = parse_body(res.get("body"), res.get("headers"))
        api.raw[call_id] = {"status": res.get("status"), "statusText": res.get("statusText"),
                            "ms": res.get("ms"), "duration": res.get("ms"),
                            "headers": {str(k).lower(): v for k, v in
                                        (res.get("headers") or {}).items()},
                            "body": parsed, "size": res.get("size"), "error": res.get("error")}
        evidence = {
            "id": call_id, "source": "page" if use_page_session else "agent",
            "at": state.offset(), "method": method, "url": mask(real_url)[:2000],
            "status": res.get("status"), "ms": res.get("ms"), "size": res.get("size"),
            "error": res.get("error") and f"{res['error']} {res.get('message', '')}".strip(),
            "requestHeaders": {k: ("•••" if k in saved else v) for k, v in
                               mask_headers(sent_headers, mask).items()},
            "requestBody": mask(real_body)[:8000] if real_body else None,
            "responseHeaders": mask_headers({k: v for k, v in (res.get("headers") or {}).items()
                                             if k.lower() in KEEP_HEADERS}, mask),
            "responseBody": mask(res.get("body"))[:32000] if res.get("body") else None,
        }
        api.calls.append(evidence)
        if res.get("error"):
            state.step("api", f"{method} {short(mask(real_url), 100)} did not answer: "
                       f"{res['error']}", ok=False)
            return (f"{call_id}: no response ({res['error']} {res.get('message', '')}). "
                    "Check the address; it must be reachable from the internet.")
        shown = json.dumps(parsed, ensure_ascii=False, indent=1) if isinstance(
            parsed, (dict, list)) else str(parsed or "")
        if len(shown) > 6000:
            shown = shown[:6000] + "\n… (shortened; check specific values with check_response)"
        return (f"{call_id}: {res.get('status')} {res.get('statusText', '')} in {res.get('ms')} ms, "
                f"{res.get('size') or 0} bytes, content-type "
                f"{(res.get('headers') or {}).get('content-type', 'unknown')}\n{mask(shown)}")

    async def check_response(response: str, path: str, operator: str, expected: str = "") -> str:
        """Check one value of an API response (R1) or of a request the page sent (P2). The
        check is evaluated exactly, and shown to reviewers as evidence.

        path: "status", "duration" (ms), "headers.content-type", "body" (whole body),
            "body.items[0].quantity", "body.items.length"; for page requests also
            "request.body.done" and "request.headers.content-type".
        operator: equals, not_equals, contains, not_contains, exists, not_exists,
            greater_than, less_than, at_least, at_most, matches (regular expression),
            is_type (string, number, boolean, array, object, null), length_equals.
        expected: the expected value, e.g. "200", "processing", "10", "true", "{{order_id}}".
        """
        rid = (response or "").strip().upper()
        if operator not in OPERATORS:
            return f"ERROR: operator must be one of {', '.join(OPERATORS)}."
        data = api.raw.get(rid)
        if data is None and rid.startswith("P") and browser is not None:
            data = await _page_request(browser, api, rid, mask)
        if data is None:
            return f"ERROR: no response {rid}. Use an id from api_request (R1) or page_requests (P1)."
        exp, err = fill_values(expected or "", None)
        if err and "password" not in err:
            return f"ERROR: {err}"
        found, actual = resolve(data, path)
        passed = compare(found, actual, operator, exp)
        shown_actual = "(missing)" if not found else short(mask(actual) if isinstance(actual, str)
                                                           else actual)
        api.checks.append({"call": rid, "path": path, "operator": operator,
                           "expected": mask(exp)[:300], "actual": shown_actual,
                           "passed": passed, "at": state.offset()})
        words = operator.replace("_", " ")
        state.step("check", f"{rid} {path} {words} {short(mask(exp), 60)}".strip(), ok=passed)
        return (f"{'PASSED' if passed else 'FAILED'}: {rid} {path} {words} "
                f"{mask(exp)!r}; actual {shown_actual}")

    async def save_value(name: str, response: str, path: str) -> str:
        """Keep a value from a response (R1) or page request (P2) for later steps as {{name}},
        e.g. save_value("order_id", "R1", "body.id")."""
        name = re.sub(r"[^\w.-]", "_", (name or "").strip())[:40]
        rid = (response or "").strip().upper()
        data = api.raw.get(rid)
        if data is None and rid.startswith("P") and browser is not None:
            data = await _page_request(browser, api, rid, mask)
        if not name or data is None:
            return "ERROR: give a name and a response id such as R1."
        found, value = resolve(data, path)
        if not found:
            return f"ERROR: {rid} has nothing at {path}."
        api.values[name] = value if isinstance(value, (str, int, float, bool)) else json.dumps(value)
        api.saved.append({"name": name, "value": short(mask(api.values[name]), 200),
                          "from": f"{rid} {path}", "at": state.offset()})
        state.step("value", f"Saved {name} = {short(mask(api.values[name]), 80)}")
        return f"Saved {{{{{name}}}}} = {short(mask(api.values[name]), 200)}"

    async def remember_value(name: str, value: str) -> str:
        """Keep a value you read on the page (an order number, a total) for later steps as
        {{name}}, in API calls, checks and text you type."""
        name = re.sub(r"[^\w.-]", "_", (name or "").strip())[:40]
        if not name:
            return "ERROR: give the value a name."
        api.values[name] = value
        api.saved.append({"name": name, "value": short(mask(value), 200), "from": "the page",
                          "at": state.offset()})
        state.step("value", f"Saved {name} = {short(mask(value), 80)}")
        return f"Saved {{{{{name}}}}} = {short(mask(value), 200)}"

    tools = [api_request, check_response, save_value, remember_value]
    if browser is None:
        return tools

    async def page_requests(filter: str = "", method: str = "", status: str = "") -> str:
        """List requests the app itself sent while you used it (newest last), to check what
        the page sent to its API. filter: part of the address, e.g. "/api/tasks";
        method: POST; status: "4xx" or "200". Returns ids such as P3 for request_detail,
        check_response and save_value."""
        args = ["network", "requests", "--json", "--type", "xhr,fetch,document"]
        if filter:
            args += ["--filter", filter]
        if method:
            args += ["--method", method.upper()]
        if status:
            args += ["--status", status]
        raw = await browser.browser(*args, check=False, timeout=60)
        try:
            reqs = json.loads(raw)["data"]["requests"][-25:]
        except (json.JSONDecodeError, KeyError, TypeError):
            return "No requests found."
        lines = []
        for q in reqs:
            pid = next((k for k, v in api.page_ids.items() if v == q.get("requestId")), None)
            if not pid:
                pid = f"P{len(api.page_ids) + 1}"
                api.page_ids[pid] = q.get("requestId")
            lines.append(f"{pid}: {q.get('method')} {short(mask(q.get('url')), 120)} -> "
                         f"{q.get('status') or 'pending'} ({(q.get('resourceType') or '').lower()})")
        return "\n".join(lines) or "No requests found."

    async def request_detail(request: str) -> str:
        """The headers and bodies of a request the page sent (an id from page_requests)."""
        data = await _page_request(browser, api, (request or "").strip().upper(), mask)
        if data is None:
            return "ERROR: unknown request id; call page_requests first."
        text = json.dumps({"status": data["status"], "request": data["request"],
                           "body": data["body"]}, ensure_ascii=False, indent=1)
        return mask(text)[:6000]

    return tools + [page_requests, request_detail]


KEEP_HEADERS = {"content-type", "content-length", "location", "cache-control", "etag",
                "x-request-id", "x-correlation-id", "retry-after", "www-authenticate",
                "access-control-allow-origin"}


def _last_json(out: str) -> dict | None:
    for line in reversed((out or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                return None
    return None


async def _page_fetch(browser, method: str, url: str, body: str, headers: dict) -> dict:
    """fetch() from the open page, with its cookies (same-origin or CORS-allowed only)."""
    spec = json.dumps({"method": method, "url": url, "body": body or None, "headers": headers})
    script = (f"(async()=>{{const s={spec};const t=performance.now();try{{const r=await fetch("
              "s.url,{method:s.method,headers:s.headers,body:s.body||undefined,credentials:"
              "'include'});const b=await r.text();return JSON.stringify({status:r.status,"
              "statusText:r.statusText,ms:Math.round(performance.now()-t),headers:"
              "Object.fromEntries(r.headers),size:b.length,body:b.slice(0,200000)})}catch(e){"
              "return JSON.stringify({error:String(e.name||e),message:String(e.message||''),"
              "ms:Math.round(performance.now()-t)})}})()")
    out = await browser.browser("eval", script, check=False, timeout=60,
                                log_as=["eval", f"<page fetch {method} {url[:200]}>"])
    text = out.strip().splitlines()[-1] if out.strip() else ""
    for _ in range(2):  # eval prints the returned string as JSON, possibly quoted once more
        try:
            value = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            break
        if isinstance(value, dict):
            return value
        text = value if isinstance(value, str) else ""
    return {"error": "page fetch failed", "message": out[-300:]}


async def _page_request(browser, api: ApiState, rid: str, mask) -> dict | None:
    """A page request's full detail, shaped like an API response for checks."""
    if rid in api.raw:
        return api.raw[rid]
    request_id = api.page_ids.get(rid)
    if not request_id:
        return None
    raw = await browser.browser("network", "request", request_id, "--json", check=False,
                                timeout=60)
    try:
        d = json.loads(raw)["data"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return None
    headers = {str(k).lower(): v for k, v in (d.get("responseHeaders") or {}).items()}
    req_headers = {str(k).lower(): v for k, v in (d.get("headers") or {}).items()}
    req_body = d.get("postData") or d.get("requestBody")
    data = {"status": d.get("status"), "headers": headers,
            "body": parse_body(d.get("responseBody"), headers),
            "request": {"method": d.get("method"), "url": mask(d.get("url")),
                        "headers": mask_headers(req_headers, mask),
                        "body": parse_body(req_body, req_headers)}}
    api.raw[rid] = data
    api.calls.append({
        "id": rid, "source": "page", "at": None, "method": d.get("method"),
        "url": mask(d.get("url") or "")[:2000], "status": d.get("status"), "ms": None,
        "size": None, "error": None, "requestHeaders": mask_headers(req_headers, mask),
        "requestBody": mask(req_body)[:8000] if isinstance(req_body, str) else None,
        "responseHeaders": mask_headers({k: v for k, v in headers.items()
                                         if k in KEEP_HEADERS}, mask),
        "responseBody": mask(d.get("responseBody"))[:32000] if d.get("responseBody") else None})
    return data


def secret_values(headers: dict, password: str | None) -> list[str]:
    """Values that must never appear in evidence."""
    out = [str(v) for v in (headers or {}).values() if v and len(str(v)) >= 6]
    if password:
        out.append(password)
    return out
