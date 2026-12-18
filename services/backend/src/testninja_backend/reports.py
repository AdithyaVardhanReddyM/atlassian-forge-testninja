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


def adf(run: dict, *, watch: str | None = None, asked_by: str | None = None,
        asked: str | None = None, max_failures: int = 6) -> dict:
    """The comment on the work item, as an Atlassian document."""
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


async def post_comment(installation_id: str, issue_key: str, body: dict) -> str | None:
    """Comment on a work item as TestNinja. Returns the comment id, or None if Jira refused."""
    cloud_id, token, _ = await site(installation_id)
    if not cloud_id or not token:
        log.warning("no app token for %s; cannot comment on %s", installation_id, issue_key)
        return None
    url = f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3/issue/{issue_key}/comment"
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(url, json={"body": body}, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/json"})
    if r.status_code >= 400:
        log.warning("comment on %s refused: %s %s", issue_key, r.status_code, r.text[:300])
        return None
    return r.json().get("id")


async def on_run_finished(run_id: str) -> None:
    """Post the results comment for a run that asked for one, once."""
    from .media import watch_url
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
    watch = watch_url(run_id) if run.get("evidence", {}).get("recordingSeconds") else None
    try:
        await post_comment(row[0], run["issueKey"], adf(
            run, watch=watch, asked_by=report.get("askedBy"), asked=report.get("asked")))
    except Exception:
        log.exception("could not post the results of %s", run_id)
