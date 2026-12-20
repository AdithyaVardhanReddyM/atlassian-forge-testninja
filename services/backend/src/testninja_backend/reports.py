"""Reporting a run where it was asked for, when nobody is watching the TestNinja panel.

A run started by assigning the work item to TestNinja, by mentioning it, by moving the work item
to a status or by a /testninja comment ends with one comment on the work item: the summary
sentence, a line per check, and the failures with what was expected and what the tester saw.
The same text, as Markdown, answers the Rovo agent connector (agent.py) and other agents (mcp.py).

The comment is posted with the app's own token, so its author is TestNinja.
"""

from __future__ import annotations

import logging
import re

import httpx

from . import db

log = logging.getLogger("testninja.reports")

LABEL = {"passed": "Passed", "failed": "Failed", "could_not_verify": "Could not verify",
         "not_tested": "Not tested", "overridden": "Accepted by a reviewer",
         "pending": "Not checked yet"}
ICON = {"passed": "✅", "failed": "❌", "could_not_verify": "⚠️", "not_tested": "➖",
        "overridden": "☑️", "pending": "⏳"}
SCREEN = {"desktop": "desktop", "tablet": "tablet", "phone": "phone", "android": "Android",
          "ios": "iPhone"}
_MD = re.compile(r"\*\*|__|`")


def plain(text: str | None, limit: int = 400) -> str:
    """What the tester wrote, as one plain line: no Markdown marks, no line breaks."""
    text = _MD.sub("", text or "")
    text = re.sub(r"^\s*[-*•]\s+", "", text, flags=re.M)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def label(r: dict) -> str:
    """The result's word; a check waiting for a person (personchecks.py) says so."""
    if r.get("status") == "could_not_verify" and (r.get("byPerson") or str(
            r.get("blocker") or "").startswith("Waiting for a person")):
        return "Waiting for a person"
    if r.get("checkedBy") and r.get("status") in ("passed", "failed"):
        return "Passed, checked by hand" if r["status"] == "passed" else "Failed, checked by hand"
    return LABEL.get(r["status"], r["status"])


def several_screens(run: dict) -> bool:
    return len(run.get("screens") or []) > 1


def check_name(r: dict, run: dict) -> str:
    """The criterion, with its screen when the run covered several or a non-desktop one. A
    closing full stop is dropped, as the result follows it ("…the list: Passed")."""
    name = r["criterion"].rstrip().rstrip(".")
    where = []
    screen = r.get("screen")
    if screen and (several_screens(run) or screen != "desktop"):
        where.append(SCREEN.get(screen, screen))
    if r.get("place"):
        info = {p["id"]: p for p in run.get("placeInfo") or []}
        where.append("from " + (info.get(r["place"]) or {}).get("name", r["place"]))
    return f"{name} ({', '.join(where)})" if where else name


def tested_line(run: dict) -> str:
    """What was tested: the pull request and commit, or the preview address."""
    parts = []
    if run.get("pullRequest"):
        where = run.get("repository") or "the pull request"
        parts.append(f"pull request #{run['pullRequest']} in {where}")
    if run.get("commit"):
        parts.append(f"commit {run['commit'][:7]}")
    if not parts and run.get("previewUrl"):
        parts.append(run["previewUrl"])
    if run.get("builds"):
        from .builds import describe
        parts.append(describe(run["builds"]))
    if run.get("placeInfo"):
        parts.append("from " + ", ".join(p["name"] for p in run["placeInfo"]))
    return ", ".join(parts)


def markdown(run: dict, *, watch: str | None = None, panel: str | None = None,
             max_failures: int = 6) -> str:
    """The run as Markdown: for the Rovo agent connector and for other agents."""
    state = run["state"]
    head = {"finished": "TestNinja finished testing", "error": "TestNinja could not finish",
            "cancelled": "TestNinja stopped testing"}.get(state, "TestNinja is testing")
    out = [f"**{head} {run['issueKey']}.** {run['summary']}"]
    tested = tested_line(run)
    if tested:
        out.append(f"Tested {tested}.")
    if state == "error" and run.get("error"):
        out.append(plain(run["error"]))
    rows = [f"- {ICON.get(r['status'], '')} {r['position']}. {check_name(r, run)}: "
            f"{label(r)}" for r in run.get("results") or []]
    if rows:
        out.append("\n".join(rows))
    problems = [r for r in run.get("results") or []
                if r["status"] in ("failed", "could_not_verify")
                and not (r.get("byPerson") and r["status"] == "could_not_verify")]
    for r in problems[:max_failures]:
        lines = [f"**{r['position']}. {check_name(r, run)}**"]
        if r["status"] == "could_not_verify":
            lines.append(f"Could not verify: {plain(r.get('blocker') or r.get('observed'))}")
        else:
            if r.get("expected"):
                lines.append(f"Expected: {plain(r['expected'])}")
            if r.get("observed"):
                lines.append(f"Observed: {plain(r['observed'])}")
            if r.get("mainStatus") == "failed":
                lines.append("This also fails on the branch the pull request merges into.")
        out.append("\n".join(lines))
    links = []
    if watch:
        links.append(f"[Watch the recording]({watch})")
    if panel:
        links.append(f"[Open {run['issueKey']}]({panel})")
    if links:
        out.append(" · ".join(links))
    return "\n\n".join(out)


# ---------------------------------------------------------------- the Jira comment (ADF)

def _text(text: str, *marks: str, href: str | None = None) -> dict:
    node: dict = {"type": "text", "text": text}
    m = [{"type": k} for k in marks]
    if href:
        m.append({"type": "link", "attrs": {"href": href}})
    if m:
        node["marks"] = m
    return node


def _para(*content: dict) -> dict:
    return {"type": "paragraph", "content": [c for c in content if c]}


# Status lozenges and panels: Jira draws them in the comment, so the verdict reads at a glance.
LOZENGE = {"passed": ("PASSED", "green"), "failed": ("FAILED", "red"),
           "could_not_verify": ("COULD NOT VERIFY", "yellow"), "not_tested": ("NOT TESTED",
                                                                           "neutral"),
           "overridden": ("ACCEPTED", "blue"), "pending": ("NOT CHECKED", "neutral")}
BROWSER = {"desktop": "Chrome on a desktop", "tablet": "Chrome on a tablet",
           "phone": "Chrome on a phone", "chrome": "Chrome", "firefox": "Firefox",
           "edge": "Microsoft Edge", "safari": "Safari on iPhone", "android": "Android",
           "ios": "iPhone"}


def _status(text: str, color: str) -> dict:
    import uuid
    return {"type": "status", "attrs": {"text": text, "color": color,
                                        "localId": str(uuid.uuid4())}}


def _cell(*blocks: dict, header: bool = False, width: int | None = None) -> dict:
    node: dict = {"type": "tableHeader" if header else "tableCell",
                  "content": list(blocks) or [_para()]}
    if width:
        node["attrs"] = {"colwidth": [width]}
    return node


def _clock(seconds: float | None) -> str:
    s = int(seconds or 0)
    return f"{s // 60}:{s % 60:02d}"


def _verdict(run: dict) -> tuple[str, str, str]:
    """(lozenge text, lozenge colour, panel type) for the whole run."""
    results = run.get("results") or []
    if run["state"] == "error":
        return "DID NOT FINISH", "red", "error"
    if run["state"] == "cancelled":
        return "STOPPED", "neutral", "note"
    if any(r["status"] == "failed" for r in results):
        return "FAILED", "red", "error"
    if any(r["status"] in ("could_not_verify", "pending", "not_tested") for r in results):
        return "NEEDS A LOOK", "yellow", "warning"
    return ("PASSED", "green", "success") if results else ("FINISHED", "blue", "info")


def ran_on(run: dict) -> str:
    """The browsers and phones, by name: "iPhone 16 Pro (iOS 26) and Pixel 9 (Android 15)"."""
    named = {}
    for rec in (run.get("evidence") or {}).get("deviceRecordings") or []:
        if rec.get("screen") and rec.get("device"):
            named[rec["screen"]] = rec["device"]
    out = []
    for screen in run.get("screens") or []:
        base = str(screen).split("@")[0]
        name = named.get(base) or BROWSER.get(base, base)
        if name not in out:
            out.append(name)
    return " and ".join([", ".join(out[:-1]), out[-1]]) if len(out) > 1 else (out[0] if out
                                                                             else "")


def _took(run: dict) -> str | None:
    from datetime import datetime
    try:
        a = datetime.fromisoformat(run.get("startedAt") or run["createdAt"])
        b = datetime.fromisoformat(run["finishedAt"])
    except (KeyError, TypeError, ValueError):
        return None
    s = int((b - a).total_seconds())
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def adf(run: dict, *, watch: str | None = None, asked_by: str | None = None,
        asked: str | None = None, max_failures: int = 6) -> dict:
    """The comment on the work item, as an Atlassian document: a verdict panel, a table with a
    row per criterion (its result, what the tester saw, and a link to that moment of the
    recording), and a panel per failure with what was expected and what happened."""
    from .media import watch_url
    state = run["state"]
    results = run.get("results") or []
    word, colour, panel = _verdict(run)
    passed = sum(r["status"] in ("passed", "overridden") for r in results)

    head = [_text("TestNinja  ", "strong"), _status(word, colour), _text("  ")]
    head.append(_text(f"{passed} of {len(results)} criteria passed" if results and
                      state == "finished" else (run.get("summary") or "")))
    facts: list[dict] = []

    def fact(name: str, *value: dict) -> None:
        if facts:
            facts.append(_text("   ·   "))
        facts.append(_text(f"{name} ", "strong"))
        facts.extend(value)

    if run.get("pullRequest"):
        fact("Pull request", _text(f"#{run['pullRequest']}" + (
            f" in {run['repository']}" if run.get("repository") else "")))
    if run.get("commit"):
        fact("Commit", _text(run["commit"][:7], "code"))
    if run.get("previewUrl"):
        fact("Preview", _text(run["previewUrl"].replace("https://", ""), href=run["previewUrl"]))
    if run.get("builds"):
        from .builds import describe
        fact("Build", _text(describe(run["builds"]).removeprefix("the ")))
    where = ran_on(run)
    if where:
        fact("Ran on", _text(where))
    if run.get("placeInfo"):
        fact("From", _text(", ".join(p["name"] for p in run["placeInfo"])))
    took = _took(run)
    if took and state == "finished":
        fact("Took", _text(took))
    if run.get("testAccount"):
        fact("Signed in as", _text(run["testAccount"]))
    box = [_para(*head)]
    if run.get("summary") and results and state == "finished":
        box.append(_para(_text(plain(run["summary"], 300), "em")))
    if facts:
        box.append(_para(*facts))
    if state == "error" and run.get("error"):
        box.append(_para(_text(plain(run["error"]))))
    content: list[dict] = [{"type": "panel", "attrs": {"panelType": panel}, "content": box}]

    if results:
        rows = [{"type": "tableRow", "content": [
            _cell(_para(_text("#")), header=True, width=48),
            _cell(_para(_text("Criterion")), header=True),
            _cell(_para(_text("Result")), header=True, width=170),
            _cell(_para(_text("What TestNinja saw")), header=True)]}]
        for r in results:
            text, col = LOZENGE.get(r["status"], (r["status"].upper(), "neutral"))
            if label(r) == "Waiting for a person":
                text, col = "WAITING FOR A PERSON", "purple"
            elif r.get("checkedBy"):
                text += " · BY HAND"
            result = [_para(_status(text, col))]
            if watch and r.get("startedAt") is not None and state == "finished":
                result.append(_para(_text(f"▶ {_clock(r['startedAt'])}",
                                          href=watch_url(run["id"], r["position"]))))
            saw = plain(r.get("blocker") if r["status"] == "could_not_verify" else
                        r.get("observed"), 220)
            rows.append({"type": "tableRow", "content": [
                _cell(_para(_text(str(r["position"]), "strong"))),
                _cell(_para(_text(plain(check_name(r, run), 300)))),
                _cell(*result),
                _cell(_para(_text(saw)) if saw else _para(_text("—")))]})
        content.append({"type": "table", "attrs": {"isNumberColumnEnabled": False,
                                                   "layout": "default"}, "content": rows})

    problems = [r for r in results if r["status"] in ("failed", "could_not_verify")
                and not (r.get("byPerson") and r["status"] == "could_not_verify")]
    for r in problems[:max_failures]:
        inner = [_para(_text(f"{r['position']}. {plain(check_name(r, run), 200)}", "strong"))]
        if r["status"] == "could_not_verify":
            inner.append(_para(_text("Could not verify: ", "strong"),
                               _text(plain(r.get("blocker") or r.get("observed")))))
        else:
            if r.get("expected"):
                inner.append(_para(_text("Expected  ", "strong"), _text(plain(r["expected"]))))
            if r.get("observed"):
                inner.append(_para(_text("What happened  ", "strong"),
                                   _text(plain(r["observed"]))))
            if r.get("mainStatus") == "failed":
                inner.append(_para(_text("This also fails on the branch the pull request "
                                         "merges into, so this change did not cause it.", "em")))
        if watch and r.get("startedAt") is not None:
            inner.append(_para(_text("▶ Watch this moment",
                                     href=watch_url(run["id"], r["position"]))))
        content.append({"type": "panel", "attrs": {
            "panelType": "error" if r["status"] == "failed" else "warning"}, "content": inner})
    if len(problems) > max_failures:
        content.append(_para(_text(f"{len(problems) - max_failures} more are in the TestNinja "
                                   "panel on this work item.")))

    tail: list[dict] = []
    if watch and state == "finished":
        tail += [_text("▶ Watch the recording", "strong", href=watch), _text("   ·   ")]
    tail.append(_text("Screenshots, steps and logs are in the TestNinja panel on this work item."))
    if asked_by:
        tail += [_text("   ·   " + (asked or "Asked by ")),
                 {"type": "mention", "attrs": {"id": asked_by}}]
    content.append(_para(*tail))
    return {"type": "doc", "version": 1, "content": content}


def simple_adf(run: dict, *, watch: str | None = None, asked_by: str | None = None,
        asked: str | None = None, max_failures: int = 6) -> dict:
    """The plain comment: what is posted if Jira turns down the rich one."""
    state = run["state"]
    content: list[dict] = [_para(_text("TestNinja: ", "strong"), _text(run["summary"]))]
    facts: list[dict] = []
    tested = tested_line(run)
    if tested:
        facts.append(_text(f"Tested {tested}. "))
    if asked_by:
        facts += [_text(asked or "Asked by "), {"type": "mention", "attrs": {"id": asked_by}},
                  _text(".")]
    if facts:
        content.append(_para(*facts))
    if state == "error" and run.get("error"):
        content.append(_para(_text(plain(run["error"]))))
    results = run.get("results") or []
    if results:
        content.append({"type": "bulletList", "content": [
            {"type": "listItem", "content": [_para(
                _text(f"{ICON.get(r['status'], '')} "),
                _text(f"{r['position']}. {check_name(r, run)}: "),
                _text(label(r),
                      *(("strong",) if r["status"] in ("failed", "could_not_verify") else ())),
            )]} for r in results]})
    problems = [r for r in results if r["status"] in ("failed", "could_not_verify")
                and not (r.get("byPerson") and r["status"] == "could_not_verify")]
    for r in problems[:max_failures]:
        content.append({"type": "heading", "attrs": {"level": 4}, "content": [
            _text(f"{ICON[r['status']]} {r['position']}. {plain(check_name(r, run), 200)}")]})
        if r["status"] == "could_not_verify":
            content.append(_para(_text("Could not verify: ", "strong"),
                                 _text(plain(r.get("blocker") or r.get("observed")))))
            continue
        if r.get("expected"):
            content.append(_para(_text("Expected: ", "strong"), _text(plain(r["expected"]))))
        if r.get("observed"):
            content.append(_para(_text("Observed: ", "strong"), _text(plain(r["observed"]))))
        if r.get("mainStatus") == "failed":
            content.append(_para(_text("This also fails on the branch the pull request merges "
                                       "into, so this change did not cause it.", "em")))
    if len(problems) > max_failures:
        content.append(_para(_text(f"{len(problems) - max_failures} more are in the TestNinja "
                                   "panel on this work item.")))
    tail = [_text("Screenshots and details are in the TestNinja panel on this work item.")]
    if watch and state == "finished":
        tail = [_text("Watch the recording", href=watch),
                _text(" · screenshots and details are in the TestNinja panel.")]
    content.append(_para(*tail))
    return {"type": "doc", "version": 1, "content": content}


def notice_adf(text: str, asked_by: str | None = None) -> dict:
    """A short answer on the work item, such as why a run could not start."""
    parts = [_text("TestNinja: ", "strong"), _text(text)]
    if asked_by:
        parts = [{"type": "mention", "attrs": {"id": asked_by}}, _text(" ")] + parts
    return {"type": "doc", "version": 1, "content": [_para(*parts)]}


# ---------------------------------------------------------------- posting

async def site(installation_id: str) -> tuple[str | None, str | None, str | None]:
    """(cloud id, app token, site address) kept for a Jira site."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select cloud_id, system_token, site_url from installations "
            "where installation_id = %s", (installation_id,))).fetchone()
    return (row[0], row[1], row[2]) if row else (None, None, None)


async def post_comment(installation_id: str, issue_key: str, body: dict,
                       fallback: dict | None = None) -> str | None:
    """Comment on a work item as TestNinja. Returns the comment id, or None if Jira refused.
    `fallback` is posted instead if Jira turns the comment down (a rich layout it cannot
    show)."""
    cloud_id, token, _ = await site(installation_id)
    if not cloud_id or not token:
        log.warning("no app token for %s; cannot comment on %s", installation_id, issue_key)
        return None
    url = f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3/issue/{issue_key}/comment"
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(url, json={"body": body}, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/json"})
    if r.status_code == 400 and fallback is not None:
        log.warning("rich comment on %s refused, posting the plain one: %s", issue_key,
                    r.text[:300])
        return await post_comment(installation_id, issue_key, fallback)
    if r.status_code >= 400:
        log.warning("comment on %s refused: %s %s", issue_key, r.status_code, r.text[:300])
        return None
    return r.json().get("id")


async def on_run_finished(run_id: str) -> None:
    """Post the results comment for a run that asked for one, once."""
    from .media import has_recording, watch_url
    from .runs import load_run
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """update runs set reported_at = now()
               where id = %s and reported_at is null and report_to ? 'comment'
                 and state in ('finished', 'error')
               returning installation_id, report_to""", (run_id,))).fetchone()
        if not row:
            return
        run = await load_run(conn, run_id, with_links=False)
    report = row[1] or {}
    watch = watch_url(run_id) if has_recording(run) else None
    try:
        args = {"watch": watch, "asked_by": report.get("askedBy"), "asked": report.get("asked")}
        await post_comment(row[0], run["issueKey"], adf(run, **args),
                           fallback=simple_adf(run, **args))
    except Exception:
        log.exception("could not post the results of %s", run_id)
