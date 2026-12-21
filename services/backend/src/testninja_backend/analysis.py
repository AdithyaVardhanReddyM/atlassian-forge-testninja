"""Why a check failed: a root cause analysis for every failed or unverified criterion.

After a run finishes, each problem gets one model call with everything the run left behind for
that criterion: what was expected and seen, the tester's steps, the step log, console errors,
failed requests and API checks in its time window, whether it also fails on the target branch,
how it went in earlier runs, and the pull request's diff.

The event timeline is built here from those real events, each with an id; the model only says
which event is the root cause and which are its effects, so a "root cause" label always sits on
something that happened. The code it points at is cut from the real diff, around the line it
names, so the snippet shown is the code the pull request changed.

The analysis feeds the results view (category, the key error, timeline, code, fix, a trend of
earlier runs), bug descriptions, the fix prompt for coding agents, the pull request comment
("Likely cause"), the Confluence report page and the quality report's failure categories.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .forge_auth import ForgeContext, forge_context

log = logging.getLogger("testninja.analysis")
router = APIRouter()

CATEGORIES = {
    "app_bug": "App bug",
    "api_error": "API error",
    "test_issue": "Test issue",
    "environment": "Environment",
    "intended_change": "Intended change",
    "flaky": "Flaky",
}
MAX_PROBLEMS = 8
MAX_EVENTS = 28
RECORDING = re.compile(r"\s*[—–-]+\s*recording (?:criterion|check) \d+\.?$", re.I)
PLANNING = re.compile(r"^(I'll|I will|Let me|Let's|Next,? I'll|Now I'll|Now let me)\b", re.I)

PROMPT = """\
You are a senior QA engineer writing a root cause analysis of one failed acceptance check from
an automated browser test of a web app. Be concrete and brief. Use only the facts below.

Work item: {ticket}
Check (criterion {position}{screen}): {criterion}
Result: {status}{blocker}
Expected: {expected}
What the tester saw: {observed}
Steps the tester took:
{steps}
On the target branch: {main}
Earlier runs of this check, oldest first: {history}

Events during this check, in order (id, seconds into the recording, what):
{events}

{diff_part}

Decide the category:
- app_bug: the app does the wrong thing (logic, UI, JavaScript error)
- api_error: a request the page made failed or returned wrong data (4xx/5xx, bad body)
- test_issue: the check or its test data is wrong, ambiguous or out of date
- environment: the preview, sign-in, a feature flag, the network or a third party got in the way
- intended_change: the pull request changes this behaviour on purpose; the check needs updating
- flaky: the same check passes and fails without a code change (see earlier runs, attempts)

Answer JSON only:
{{"category": "app_bug|api_error|test_issue|environment|intended_change|flaky",
 "errorType": "2-3 words naming the kind of error, never this app's own words, so the same kind groups together across work items: JavaScript error, HTTP 500, Wrong text, Wrong count, Missing control, Timeout, Sign-in failed",
 "headline": "the single most telling error or observation, quoted exactly when it is from an event",
 "explanation": "2-3 plain sentences: what went wrong and why, for the developer who will fix it",
 "cause": "the id of the earliest event that shows the problem (an error, a failed request or
           check, or the first time the tester saw the wrong behaviour), e.g. E7",
 "effects": ["ids of later events that follow from it, such as the retry and the result"],
 "code": {{"file": "path from the diff", "line": 123, "why": "under 15 words"}} or null,
 "fix": "one or two sentences: what to change, where",
 "confidence": "high|medium|low"}}
"""


# ---------------------------------------------------------------- the facts

def _short(text, limit=220) -> str:
    return " ".join(str(text or "").split())[:limit]


def events_for(position: int, steps: list[dict], console: list[dict], network: list[dict],
               api: dict | None, result: dict) -> list[dict]:
    """The criterion's events in time order, each {id, at, kind, title, detail}."""
    out: list[dict] = []
    judged = result.get("judged_at_s")
    for s in steps:
        kind, text, at = s["kind"], s.get("text") or "", s.get("at")
        if kind == "say":
            # The tester's notes say what it saw ("the toolbar still reads 4 open"); its plans
            # ("Let me take a snapshot") say nothing about the app.
            if PLANNING.match(text):
                continue
            kind = "note"
            text = RECORDING.sub("", text) or text
        elif kind == "result":
            # The final verdict is added below with what was seen; an earlier attempt's
            # verdict stays, in words.
            if judged is not None and at is not None and abs(float(at) - float(judged)) < 2:
                continue
            text = {"Failed": "Tester marked it failed", "Passed": "Tester marked it passed"}.get(
                text, text)
        out.append({"at": at, "kind": kind, "title": _short(text, 200), "ok": s.get("ok"),
                    "detail": s.get("url") if kind != "note" else None})
    for m in console:
        if m.get("position") != position or m.get("level") not in ("error", "uncaught", "warn"):
            continue
        out.append({"at": m.get("at"), "kind": "console", "level": m.get("level"),
                    "title": ("Uncaught error: " if m["level"] == "uncaught" else
                              "Console warning: " if m["level"] == "warn" else "Console error: ")
                    + _short(m.get("text"), 180), "detail": _short(m.get("text"), 800)})
    for i, r in enumerate(network):
        if r.get("position") != position:
            continue
        status = r.get("status") or 0
        if status and status < 400 and not r.get("error"):
            continue
        # The path reads at a glance; the full address goes with the answer under "Show".
        url = r.get("url") or ""
        parts = urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        out.append({"at": r.get("at"), "kind": "request", "index": i,
                    "title": f"{r.get('method')} {_short(path if parts.netloc else url, 90)} "
                             f"{'answered ' + str(status) if status else 'failed'}",
                    "detail": "\n".join(x for x in (url, _short(r.get("error") or r.get("resBody"),
                                                                  600)) if x)})
    for c in (api or {}).get("checks") or []:
        if c.get("passed") is False:
            out.append({"at": None, "kind": "check",
                        "title": f"Check failed: {c.get('path')} {c.get('operator')} "
                                 f"{_short(c.get('expected'), 60)} (got {_short(c.get('actual'), 60)})"})
    out.append({"at": result.get("judged_at_s"), "kind": "result",
                "title": {"failed": "Check failed", "could_not_verify": "Could not verify"}
                .get(result["status"], result["status"]) + (
                    f": {_short(result.get('blocker'), 120)}" if result.get("blocker") else ""),
                "detail": _short(result.get("observed"), 400)})
    timed = [e for e in out if e.get("at") is not None]
    timed.sort(key=lambda e: float(e["at"]))
    untimed = [e for e in out if e.get("at") is None and e["kind"] != "result"]
    last = [e for e in out if e.get("at") is None and e["kind"] == "result"]
    events = (timed + untimed + last)
    # Keep the errors, then the steps closest to the end (the moment it went wrong).
    if len(events) > MAX_EVENTS:
        keep = [e for e in events if e["kind"] in ("console", "request", "check", "result")]
        keep = keep[-MAX_EVENTS:]
        rest = [e for e in events if e not in keep][-(MAX_EVENTS - min(len(keep), MAX_EVENTS)):]
        events = [e for e in events if e in keep or e in rest][:MAX_EVENTS]
    for i, e in enumerate(events, 1):
        e["id"] = f"E{i}"
        if e.get("at") is not None:
            e["at"] = round(float(e["at"]), 1)
    return events


def hunks(diff: str) -> dict[str, list[tuple[int | None, str]]]:
    """A unified diff as {file: [(new line number or None for removed lines, text)]}."""
    files: dict[str, list[tuple[int | None, str]]] = {}
    current = None
    line_no = 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            path = raw[4:].strip()
            current = path[2:] if path.startswith("b/") else (None if path == "/dev/null" else path)
            if current:
                files.setdefault(current, [])
            continue
        if raw.startswith("--- ") or raw.startswith("diff --git") or raw.startswith("index "):
            continue
        m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw)
        if m:
            line_no = int(m.group(1))
            if current:
                files[current].append((None, "@@"))
            continue
        if current is None:
            continue
        if raw.startswith("-"):
            files[current].append((None, raw))
        elif raw.startswith("+") or raw.startswith(" "):
            files[current].append((line_no, raw))
            line_no += 1
    return files


def snippet(diff: str, file: str | None, line: int | None, around: int = 4) -> dict | None:
    """The lines of the diff around `line` of `file`: {file, lines: [{n, text, mark}]}."""
    if not diff or not file:
        return None
    files = hunks(diff)
    name = file if file in files else next((f for f in files if f.endswith(file.lstrip("./"))
                                            or file.endswith(f)), None)
    if not name:
        return None
    rows = files[name]
    idx = None
    if line:
        idx = next((i for i, (n, _) in enumerate(rows) if n == line), None)
        if idx is None:
            near = [(abs(n - line), i) for i, (n, _) in enumerate(rows) if n is not None]
            idx = min(near)[1] if near and min(near)[0] <= 6 else None
    if idx is None:   # the first added line of the file
        idx = next((i for i, (_, t) in enumerate(rows) if t.startswith("+")), None)
    if idx is None:
        return None
    lo, hi = max(0, idx - around), min(len(rows), idx + around + 1)
    out = []
    for i in range(lo, hi):
        n, text = rows[i]
        if text == "@@":
            continue
        mark = "added" if text.startswith("+") else "removed" if text.startswith("-") else None
        out.append({"n": n, "text": text[1:][:220], "mark": mark, "focus": i == idx})
    return {"file": name, "lines": out}


def trend(history: list[str], current: str) -> dict:
    """This check's results over its earlier runs and this one: oldest first."""
    seq = (history + [current])[-10:]
    fails = sum(1 for s in seq if s in ("failed", "could_not_verify"))
    flips = sum(1 for a, b in zip(seq, seq[1:]) if (a == "passed") != (b == "passed"))
    return {"results": seq, "failed": fails, "runs": len(seq), "flips": flips}


# ---------------------------------------------------------------- the analysis

async def _diff(conn, pr_id) -> str:
    if not pr_id:
        return ""
    from .pullrequests import host_for, load_pr
    try:
        pr = await load_pr(conn, str(pr_id))
        if not pr:
            return ""
        host = await host_for(conn, pr)
        return await host.diff_text(pr)
    except Exception as err:   # the analysis stands without code
        log.info("diff for %s unavailable: %s", pr_id, err)
        return ""


def _diff_for_prompt(diff: str, limit: int = 14_000) -> str:
    """The diff, without lockfiles and generated files, cut to fit the prompt."""
    if not diff:
        return "No pull request diff is available."
    keep, skip = [], False
    for line in diff.splitlines():
        if line.startswith("diff --git"):
            skip = bool(re.search(r"(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|\.min\.js|"
                                  r"\.map|dist/|build/|\.snap)\b", line))
        if not skip:
            keep.append(line[:240])
    text = "\n".join(keep)
    return "The pull request's diff:\n" + text[:limit] + ("\n[diff cut]" if len(text) > limit
                                                           else "")


async def analyse_run(run_id: str, positions: list[int] | None = None) -> int:
    """Analyse the run's problems (or the given positions). Returns how many were analysed."""
    from .impact import json_completion
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select r.installation_id, r.issue_key, r.ticket_summary, r.pull_request_id,
                      r.state, r.purpose, e.console_log, e.network
               from runs r left join run_evidence e on e.run_id = r.id where r.id = %s""",
            (run_id,))
        run = await cur.fetchone()
        if not run or run[4] not in ("finished", "error") or run[5] != "test":
            return 0
        installation_id, issue_key, summary, pr_id, _, _, console, network = run
        cur = await conn.execute(
            """select position, criterion, status, expected, observed, blocker, steps, screen,
                      attempts, main_status, judged_at_s, api
               from criterion_results where run_id = %s and not by_person
                 and status in ('failed', 'could_not_verify') order by position""", (run_id,))
        cols = [c.name for c in cur.description]
        problems = [dict(zip(cols, r)) for r in await cur.fetchall()]
        if positions:
            problems = [p for p in problems if p["position"] in positions]
        problems = problems[:MAX_PROBLEMS]
        if not problems:
            return 0
        diff = await _diff(conn, pr_id)
        steps_rows = await (await conn.execute(
            """select position, at_s, kind, text, url, ok from run_steps where run_id = %s
               and position = any(%s) order by seq""",
            (run_id, [p["position"] for p in problems]))).fetchall()
        histories = {}
        for p in problems:
            rows = await (await conn.execute(
                """select c.status from criterion_results c join runs r on r.id = c.run_id
                   where r.installation_id = %s and r.issue_key = %s and r.purpose = 'test'
                     and lower(c.criterion) = lower(%s) and coalesce(c.screen, '') = %s
                     and r.id <> %s and r.state = 'finished'
                   order by r.created_at desc limit 9""",
                (installation_id, issue_key, p["criterion"], p.get("screen") or "", run_id)
            )).fetchall()
            histories[p["position"]] = [r[0] for r in reversed(rows)]
    steps_by: dict[int, list[dict]] = {}
    for pos, at, kind, text, url, ok in steps_rows:
        steps_by.setdefault(pos, []).append({"at": float(at) if at is not None else None,
                                             "kind": kind, "text": text, "url": url, "ok": ok})
    done = 0
    for p in problems:
        events = events_for(p["position"], steps_by.get(p["position"], []), console or [],
                            network or [], p.get("api"), p)
        hist = trend(histories.get(p["position"], []), p["status"])
        main = {"failed": "also fails there (not caused by this pull request)",
                "passed": "passes there (this pull request caused it)",
                "absent": "the feature is not there yet"}.get(p.get("main_status") or "",
                                                              "not checked")
        prompt = PROMPT.format(
            ticket=f"{issue_key} {summary or ''}", position=p["position"],
            screen=f", {p['screen']} screen" if p.get("screen") else "",
            criterion=_short(p["criterion"], 500), status=p["status"],
            blocker=f" (blocker: {p['blocker']})" if p.get("blocker") else "",
            expected=_short(p.get("expected"), 500) or "(as the criterion says)",
            observed=_short(p.get("observed"), 700) or "(nothing recorded)",
            steps="\n".join(f"- {_short(s, 160)}" for s in (p.get("steps") or [])) or "(none)",
            main=main, history=", ".join(hist["results"][:-1]) or "none",
            events="\n".join(f"{e['id']} [{e['at'] if e.get('at') is not None else '-'}s] "
                             f"{e['kind']}: {e['title']}" for e in events),
            diff_part=_diff_for_prompt(diff))
        try:
            answer = await json_completion(prompt, max_tokens=4000, site=installation_id)
        except Exception as err:
            log.warning("analysis of %s/%s failed: %s", run_id, p["position"], err)
            continue
        if not answer:
            continue
        ids = {e["id"] for e in events}
        cause = answer.get("cause") if answer.get("cause") in ids else None
        effects = [x for x in answer.get("effects") or [] if x in ids and x != cause]
        for e in events:
            e["role"] = "cause" if e["id"] == cause else "effect" if e["id"] in effects else None
        code = answer.get("code") if isinstance(answer.get("code"), dict) else None
        cut = None
        if code and diff:
            try:
                cut = snippet(diff, str(code.get("file") or ""), int(code.get("line") or 0))
            except (TypeError, ValueError):
                cut = snippet(diff, str(code.get("file") or ""), None)
            if cut:
                cut["why"] = _short(code.get("why"), 160)
        category = answer.get("category") if answer.get("category") in CATEGORIES else "app_bug"
        result = {
            "category": category, "categoryLabel": CATEGORIES[category],
            "errorType": _short(answer.get("errorType"), 40),
            "headline": _short(answer.get("headline"), 300),
            "explanation": _short(answer.get("explanation"), 900),
            "fix": _short(answer.get("fix"), 500),
            "confidence": answer.get("confidence") if answer.get("confidence")
            in ("high", "medium", "low") else "medium",
            "events": events, "code": cut, "trend": hist,
            "newInPr": p.get("main_status") in ("passed", "absent"),
        }
        try:
            if p["status"] != "failed":       # a check that could not run has no failure to match
                raise LookupError("not a failure")
            async with db.pool.connection() as conn:
                result["seenBefore"] = await seen_before(
                    conn, installation_id, run_id, issue_key, p["criterion"], result)
        except Exception as err:  # noqa: BLE001  (the analysis stands without it)
            log.info("seen-before lookup for %s/%s: %s", run_id, p["position"], err)
        async with db.pool.connection() as conn:
            await conn.execute(
                """insert into failure_analyses (run_id, position, analysis, category)
                   values (%s, %s, %s, %s)
                   on conflict (run_id, position) do update set analysis = excluded.analysis,
                     category = excluded.category, helpful = null, feedback_by = null,
                     created_at = now()""",
                (run_id, p["position"], json.dumps(result), category))
        done += 1
    return done


# ---------------------------------------------------------------- seen before

_NOISE = re.compile(r"https?://\S+|\b[0-9a-f]{7,}\b|\d+|[\"'“”‘’`]")


def _signature(text: str | None) -> str:
    return re.sub(r"\s+", " ", _NOISE.sub(" ", (text or "").lower())).strip()


def _similar(a: str, b: str) -> float:
    from difflib import SequenceMatcher
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _cause(analysis: dict) -> str:
    """The signature of the event an analysis marked as the cause, for a request or an error
    (not a tester's note, which is free text)."""
    for e in analysis.get("events") or []:
        if e.get("role") == "cause" and e.get("kind") in ("request", "console", "error", "api"):
            title = re.sub(r"https?://[^/\s]+", "", (e.get("title") or "").lower())
            title = re.sub(r"\b[0-9a-f]{7,}\b|\b\d{4,}\b|[\"'“”‘’`]", " ", title)
            return f"{e.get('kind')}: " + re.sub(r"\s+", " ", title).strip()
    return ""


def _files(diff: str, limit: int = 6) -> list[str]:
    out = []
    for m in re.finditer(r"^diff --git a/(\S+) b/(\S+)", diff or "", re.M):
        if m.group(2) not in out:
            out.append(m.group(2))
    return out[:limit]


async def _fix_for(conn, installation_id: str, key: str, at, criterion: str):
    """What fixed an earlier failure: the first later run of that work item where the same
    check passed (run id, time, pull request id, commit), or None."""
    return await (await conn.execute(
        """select r.id, r.created_at, r.pull_request_id, r.commit_sha
           from runs r join criterion_results c on c.run_id = r.id
           where r.installation_id = %s and r.issue_key = %s and r.purpose = 'test'
             and r.created_at > %s and c.status = 'passed' and lower(c.criterion) = lower(%s)
           order by r.created_at limit 1""",
        (installation_id, key, at, criterion))).fetchone()


async def seen_before(conn, installation_id: str, run_id: str, issue_key: str, criterion: str,
                      result: dict) -> dict | None:
    """The same failure earlier on this site (the same kind of error with a similar key error,
    or the same check failing the same way), and what fixed it: the pull request whose run
    first passed that check afterwards, with the files it changed."""
    rows = await (await conn.execute(
        """select f.run_id, f.position, f.analysis, r.issue_key, r.created_at, c.criterion
           from failure_analyses f join runs r on r.id = f.run_id
           join criterion_results c on c.run_id = f.run_id and c.position = f.position
           where r.installation_id = %s and r.purpose = 'test' and f.run_id <> %s
             and c.status = 'failed'
             and r.created_at < (select created_at from runs where id = %s)
             and r.created_at > now() - interval '180 days'
           order by r.created_at desc limit 300""",
        (installation_id, run_id, run_id))).fetchall()
    head = _signature(result.get("headline"))
    kind = (result.get("errorType") or "").lower()
    crit = _signature(criterion)
    cause = _cause(result)
    by_item: dict[str, tuple[float, tuple]] = {}
    for prev_run, pos, a, key, at, prev_crit in rows:
        a = a or {}
        same_kind = kind and (a.get("errorType") or "").lower() == kind
        s_head = _similar(head, _signature(a.get("headline")))
        s_crit = _similar(crit, _signature(prev_crit))
        # The event the analysis marked as the cause ("POST /api/x answered 500") is the
        # steadiest signature: headlines are written afresh each time and word it differently.
        prev_cause = _cause(a)
        same_cause = bool(cause) and cause == prev_cause
        sc = max(s_head * (1.0 if same_kind else 0.75), s_crit * 0.9 if s_head > 0.35 else 0,
                 (0.95 if same_kind else 0.7) if same_cause else 0)
        if key == issue_key and s_crit > 0.9:
            sc = max(sc, 0.8)                          # the same check failing again
        if sc >= 0.62 and sc > by_item.get(key, (0.0, None))[0]:
            by_item[key] = (sc, (prev_run, pos, a, key, at, prev_crit))
    if not by_item:
        return None
    # Of the close matches (one per work item), show one that was fixed when there is one:
    # what fixed it last time is the useful part. Otherwise the closest match.
    ranked = sorted(by_item.values(), key=lambda m: -m[0])
    top = ranked[0][0]
    best, fix = ranked[0][1], None
    for sc, cand in ranked[:5]:
        if sc < top - 0.1:
            break
        found = await _fix_for(conn, installation_id, cand[3], cand[4], cand[5])
        if found:
            best, fix = cand, found
            break
    prev_run, pos, a, key, at, prev_crit = best
    count = sum(1 for r in rows if r[3] == key and _similar(_signature(r[5]), _signature(prev_crit)) > 0.9)
    out = {"issueKey": key, "at": at.isoformat(), "criterion": prev_crit,
           "headline": a.get("headline"), "category": a.get("categoryLabel"),
           "sameItem": key == issue_key, "times": max(count, 1), "fixedBy": None}
    if fix and fix[2]:
        pr = await (await conn.execute(
            """select host, repo_full_name, pr_number, title, html_url, state, updated_at
               from pull_requests where id = %s""", (fix[2],))).fetchone()
        if pr:
            diff = await _diff(conn, fix[2])
            url = pr[4] or (f"https://github.com/{pr[1]}/pull/{pr[2]}" if pr[0] == "github"
                            else f"https://bitbucket.org/{pr[1]}/pull-requests/{pr[2]}")
            out["fixedBy"] = {"host": pr[0], "repo": pr[1], "number": pr[2], "title": pr[3],
                              "url": url, "state": pr[5], "commit": (fix[3] or "")[:7],
                              "at": fix[1].isoformat(), "files": _files(diff)}
    elif fix:
        out["fixedBy"] = {"at": fix[1].isoformat(), "commit": (fix[3] or "")[:7], "url": None,
                          "files": []}
    return out


async def seen_before_for(installation_id: str, issue_key: str) -> list[dict]:
    """For Rovo chat: the latest run's failures on this work item that happened before."""
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select f.position, c.criterion, f.analysis from failure_analyses f
               join criterion_results c on c.run_id = f.run_id and c.position = f.position
               where f.run_id = (select id from runs where installation_id = %s
                                   and issue_key = %s and purpose = 'test'
                                 order by created_at desc limit 1)
               order by f.position""", (installation_id, issue_key))).fetchall()
    return [{"position": p, "criterion": c, "headline": (a or {}).get("headline"),
             "seenBefore": (a or {}).get("seenBefore")} for p, c, a in rows]


async def for_run(conn, run_id: str) -> dict[int, dict]:
    rows = await (await conn.execute(
        "select position, analysis, helpful from failure_analyses where run_id = %s",
        (run_id,))).fetchall()
    return {pos: {**a, "helpful": helpful} for pos, a, helpful in rows}


async def on_run_finished(run_id: str) -> None:
    """Analyse the problems, then refresh what shows them: the pull request comment and the
    Confluence report page."""
    try:
        n = await analyse_run(run_id)
    except Exception:
        log.exception("analysis of %s failed", run_id)
        n = 0
    if n:
        async with db.pool.connection() as conn:
            row = await (await conn.execute(
                "select installation_id, issue_key, pull_request_id from runs where id = %s",
                (run_id,))).fetchone()
            if row and row[2]:
                from .feedback import after_change
                try:
                    await after_change(conn, row[0], row[1], str(row[2]))
                except Exception:
                    log.exception("could not refresh the pull request after the analysis")


# ---------------------------------------------------------------- routes

class AnalysisRef(BaseModel):
    runId: str = Field(max_length=40)
    position: int = Field(ge=1)


async def _check(conn, installation_id: str, run_id: str) -> None:
    try:
        row = await (await conn.execute(
            "select 1 from runs where id = %s and installation_id = %s",
            (run_id, installation_id))).fetchone()
    except Exception as err:
        raise HTTPException(404, {"error": "That run no longer exists."}) from err
    if not row:
        raise HTTPException(404, {"error": "That run no longer exists."})


# Analyses being worked out on this instance, so a second click joins the first.
_working: dict[tuple[str, int], asyncio.Task] = {}
# Forge gives a remote call 25 seconds; longer analyses finish in the background.
ANSWER_WITHIN_S = 15


@router.post("/forge/jira/analysis/refresh")
async def refresh(body: AnalysisRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Work out the cause again (after a person corrected something, or on a first look).
    Answers with the analysis when it is ready in time; otherwise {pending, since}, and the
    panel asks /analysis/get for one newer than `since`."""
    async with db.pool.connection() as conn:
        await _check(conn, ctx.installation_id, body.runId)
        since = (await (await conn.execute("select now()")).fetchone())[0]
    key = (body.runId, body.position)
    task = _working.get(key)
    if task is None or task.done():
        task = asyncio.create_task(analyse_run(body.runId, [body.position]))
        _working[key] = task
        task.add_done_callback(lambda t: _working.pop(key, None) if _working.get(key) is t
                               else None)
    try:
        await asyncio.wait_for(asyncio.shield(task), ANSWER_WITHIN_S)
    except TimeoutError:
        return {"pending": True, "since": since.isoformat()}
    async with db.pool.connection() as conn:
        found = (await for_run(conn, body.runId)).get(body.position)
    if not found:
        raise HTTPException(502, {"error": "TestNinja could not work out a cause this time. "
                                           "Try again in a moment."})
    return {"analysis": found}


class AnalysisSince(AnalysisRef):
    since: str | None = Field(default=None, max_length=40)


@router.post("/forge/jira/analysis/get")
async def get_one(body: AnalysisSince,
                  ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """One check's analysis, if there is one newer than `since` (from /analysis/refresh)."""
    async with db.pool.connection() as conn:
        await _check(conn, ctx.installation_id, body.runId)
        if body.since:
            newer = await (await conn.execute(
                """select 1 from failure_analyses where run_id = %s and position = %s
                     and created_at >= %s::timestamptz""",
                (body.runId, body.position, body.since))).fetchone()
            if not newer:
                return {"analysis": None}
        return {"analysis": (await for_run(conn, body.runId)).get(body.position)}


class Helpful(AnalysisRef):
    helpful: bool


@router.post("/forge/jira/analysis/feedback")
async def feedback(body: Helpful, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Was this analysis helpful? Kept to measure and improve it."""
    async with db.pool.connection() as conn:
        await _check(conn, ctx.installation_id, body.runId)
        await conn.execute(
            """update failure_analyses set helpful = %s, feedback_by = %s
               where run_id = %s and position = %s""",
            (body.helpful, ctx.account_id, body.runId, body.position))
    return {"ok": True}


def cause_line(a: dict | None) -> str | None:
    """One line for comments, bugs and report pages: "Likely cause (App bug): ..."."""
    if not a:
        return None
    text = a.get("explanation") or a.get("headline")
    if not text:
        return None
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    return f"Likely cause ({a.get('categoryLabel') or 'App bug'}): {first}"

