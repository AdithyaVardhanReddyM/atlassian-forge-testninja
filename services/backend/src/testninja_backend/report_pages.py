"""Test report pages in Confluence, kept by TestNinja and read back before the next run.

One page per epic (the feature), one per project for work items without an epic, and, when the
site turns it on, one per release (fix version). After every run on one of their work items,
TestNinja rewrites the sections it owns and leaves the rest of the page alone:

  owned by TestNinja   Summary, Results, Failures, Sign-off (and the note at the top)
  owned by people      Testing notes, Known issues, and any section someone adds

New practical notes from the tester ("Bulk archive is in the ⋯ menu of the list") are added to
Testing notes, unless the page already says the same. Before each run, the tester reads Testing
notes and Known issues of the work item's pages (guidance.py), so what people write there steers
the next run. Every update is a page version, so the page history shows what was known when.
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from datetime import UTC, datetime

from . import db
from .confluence import Confluence, ConfluenceUnavailable, adf_text, sections
from .jira import JiraClient
from .media import WORDS
from .summary import counts

log = logging.getLogger("testninja.report_pages")

OWNED = ("Summary", "Results", "Failures", "Sign-off")
NOTES, KNOWN = "Testing notes", "Known issues"
PARENT_TITLE = "TestNinja test reports"
BYLINE_PROPERTY = "testninja-byline-5d2b9c41"
_locks: dict[tuple, asyncio.Lock] = {}


# ---------------------------------------------------------------- ADF helpers

def t(text: str, *marks: str, href: str | None = None) -> dict:
    node: dict = {"type": "text", "text": text}
    m = [{"type": k} for k in marks]
    if href:
        m.append({"type": "link", "attrs": {"href": href}})
    if m:
        node["marks"] = m
    return node


def p(*content: dict) -> dict:
    return {"type": "paragraph", "content": [c for c in content if c and (c.get("text") or
                                                                         c.get("type") != "text")]}


def h(text: str, level: int = 2) -> dict:
    return {"type": "heading", "attrs": {"level": level}, "content": [t(text)]}


def card(url: str) -> dict:
    return {"type": "inlineCard", "attrs": {"url": url}}


def mention(account_id: str) -> dict:
    return {"type": "mention", "attrs": {"id": account_id}}


def status_lozenge(text: str, color: str) -> dict:
    return {"type": "status", "attrs": {"text": text, "color": color,
                                        "localId": str(uuid.uuid4())}}


def cell(*content: dict, header: bool = False, width: int | None = None) -> dict:
    return {"type": "tableHeader" if header else "tableCell",
            "attrs": {"colwidth": [width]} if width else {}, "content": [p(*content)]}


def table(head: list[str], rows: list[list[list[dict]]],
          widths: list[int] | None = None) -> dict:
    w = widths or [None] * len(head)
    return {"type": "table", "attrs": {"isNumberColumnEnabled": False, "layout": "wide"},
            "content": [{"type": "tableRow", "content": [cell(t(x), header=True, width=w[i])
                                                         for i, x in enumerate(head)]}]
            + [{"type": "tableRow", "content": [cell(*c, width=w[i]) for i, c in enumerate(r)]}
               for r in rows]}


def finding(label: str, text: str) -> list[dict]:
    """A finding from the tester: one paragraph, or a list when it noted several facts."""
    lines = [x.strip() for x in plain(text).splitlines() if x.strip()]
    items = [x[2:].strip() for x in lines if x.startswith(("- ", "* "))]
    lead = [x for x in lines if not x.startswith(("- ", "* "))]
    out = [p(t(label, "strong"), t(" ".join(lead)))] if lead else [p(t(label, "strong"))]
    if items:
        out.append(bullets([[t(i)] for i in items]))
    return out


def bullets(items: list[list[dict]]) -> dict:
    return {"type": "bulletList", "content": [
        {"type": "listItem", "content": [p(*i)]} for i in items]}


def panel(kind: str, *content: dict) -> dict:
    return {"type": "panel", "attrs": {"panelType": kind}, "content": list(content)}


COLOR = {"Passed": "green", "Failed": "red", "Not verified": "yellow", "Testing": "blue",
         "Not tested": "neutral"}


def plain(text: str | None) -> str:
    return re.sub(r"\*\*|`", "", text or "").strip()


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


# ---------------------------------------------------------------- which pages a work item is on

async def jira_for(installation_id: str) -> tuple[JiraClient, str] | None:
    from .reports import site
    cloud_id, token, site_url = await site(installation_id)
    if not cloud_id or not token:
        return None
    return JiraClient(cloud_id, token), (site_url or "").rstrip("/")


async def groups_for(installation_id: str, issue_key: str,
                     settings: dict | None = None) -> list[dict]:
    """The report pages a work item belongs on: [{kind, ref, name}]."""
    settings = settings or await page_settings(installation_id)
    found = await jira_for(installation_id)
    if not found:
        return []
    jira, _ = found
    try:
        issue = await jira.get(f"/rest/api/3/issue/{issue_key}",
                               fields="parent,project,fixVersions,issuetype")
    except Exception as err:  # noqa: BLE001
        log.info("could not read %s for its report pages: %s", issue_key, err)
        return []
    f = issue.get("fields") or {}
    out = []
    if settings["epics"]:
        parent = f.get("parent") or {}
        level = (((parent.get("fields") or {}).get("issuetype") or {}).get("hierarchyLevel"))
        if parent.get("key") and (level is None or level >= 1):
            out.append({"kind": "epic", "ref": parent["key"],
                        "name": (parent.get("fields") or {}).get("summary") or parent["key"]})
        else:
            proj = f.get("project") or {}
            out.append({"kind": "project", "ref": proj.get("key") or issue_key.split("-")[0],
                        "name": proj.get("name") or proj.get("key")})
    if settings["releases"]:
        for v in f.get("fixVersions") or []:
            out.append({"kind": "release", "ref": str(v["id"]), "name": v.get("name")})
    return out


async def page_settings(installation_id: str) -> dict:
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select confluence_space_id, confluence_space_key, reports_parent_id,
                      report_epics, report_releases, guide_page_id, read_linked_pages
               from installations where installation_id = %s""",
            (installation_id,))).fetchone()
    if not row:
        return {"spaceId": None, "spaceKey": None, "parentId": None, "epics": False,
                "releases": False, "guidePageId": None, "readLinked": True}
    return {"spaceId": row[0], "spaceKey": row[1], "parentId": row[2], "epics": bool(row[3]),
            "releases": bool(row[4]), "guidePageId": row[5], "readLinked": bool(row[6])}


async def members(jira: JiraClient, group: dict, installation_id: str) -> list[dict]:
    """The work items a report page covers, in rank order."""
    if group["kind"] == "epic":
        jql = f'parent = {group["ref"]} ORDER BY rank'
    elif group["kind"] == "release":
        jql = f'fixVersion = {int(group["ref"])} ORDER BY rank'
    else:
        async with db.pool.connection() as conn:
            keys = [r[0] for r in await (await conn.execute(
                """select distinct issue_key from runs where installation_id = %s
                   and purpose = 'test' and issue_key like %s""",
                (installation_id, f"{group['ref']}-%"))).fetchall()]
        if not keys:
            return []
        jql = f"key in ({','.join(keys[:300])}) AND parent is EMPTY ORDER BY key"
    issues = await jira.search(jql, fields="summary,status,issuetype", limit=300)
    return [{"key": i["key"], "summary": (i.get("fields") or {}).get("summary"),
             "status": ((i.get("fields") or {}).get("status") or {}).get("name"),
             "type": ((i.get("fields") or {}).get("issuetype") or {}).get("name")}
            for i in issues
            if ((i.get("fields") or {}).get("issuetype") or {}).get("hierarchyLevel", 0) <= 0]


# ---------------------------------------------------------------- what the page says

async def facts(installation_id: str, keys: list[str]) -> dict[str, dict]:
    """Latest run, its problems, and review decisions, per work item."""
    out: dict[str, dict] = {k: {"run": None, "results": [], "decisions": [], "bugs": [],
                                "analyses": {}, "pages": None} for k in keys}
    if not keys:
        return out
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select distinct on (issue_key) issue_key, id, state, summary, finished_at,
                      created_at, commit_sha, repository, pull_request, screens, app_builds
               from runs where installation_id = %s and issue_key = any(%s)
                 and purpose = 'test' order by issue_key, created_at desc""",
            (installation_id, keys))
        cols = [c.name for c in cur.description]
        for row in await cur.fetchall():
            run = dict(zip(cols, row))
            res = await (await conn.execute(
                """select position, criterion, status, expected, observed, blocker, screen,
                          steps, override_reason
                   from criterion_results where run_id = %s order by position""",
                (run["id"],))).fetchall()
            rcols = ("position", "criterion", "status", "expected", "observed", "blocker",
                     "screen", "steps", "override_reason")
            out[run["issue_key"]]["run"] = run
            out[run["issue_key"]]["results"] = [dict(zip(rcols, r)) for r in res]
            from . import analysis, pagechecks
            out[run["issue_key"]]["analyses"] = await analysis.for_run(conn, str(run["id"]))
            out[run["issue_key"]]["pages"] = await pagechecks.run_summary(conn, str(run["id"]))
        rows = await (await conn.execute(
            """select p.issue_key, p.host, p.repo_full_name, p.pr_number, a.commit_sha,
                      a.decision, a.account_id, a.created_at, a.reason, p.html_url
               from approvals a join pull_requests p on p.id = a.pull_request_id
               where p.jira_installation = %s and p.issue_key = any(%s)
               order by a.created_at desc limit 200""", (installation_id, keys))).fetchall()
        for key, host, repo, num, sha, decision, acc, at, reason, url in rows:
            out[key]["decisions"].append({"host": host, "repo": repo, "number": num,
                                          "commit": sha, "decision": decision, "by": acc,
                                          "at": at, "reason": reason, "url": url})
        for key, bug in await (await conn.execute(
                """select issue_key, bug_key from bug_links where installation_id = %s
                   and issue_key = any(%s) and fixed_reported_at is null""",
                (installation_id, keys))).fetchall():
            out[key]["bugs"].append(bug)
    return out


def item_status(f: dict) -> str:
    from .workitems import result_status
    return result_status(f["run"], f["results"])


def owned_sections(group: dict, items: list[dict], data: dict, site: str) -> dict[str, list]:
    """The sections TestNinja writes, as ADF nodes, by heading."""
    now = datetime.now(UTC).strftime("%d %b %Y, %H:%M UTC")
    statuses = {i["key"]: item_status(data[i["key"]]) for i in items}
    tally = {s: list(statuses.values()).count(s) for s in COLOR}
    tested = len(items) - tally["Not tested"]
    parts = [f"{len(items)} work item{'s' if len(items) != 1 else ''}"]
    if items:
        parts.append(f"{tally['Passed']} passed")
        for s in ("Failed", "Not verified", "Testing", "Not tested"):
            if tally[s]:
                parts.append(f"{tally[s]} {s.lower()}")
    last = max((d["run"]["finished_at"] or d["run"]["created_at"] for d in data.values()
                if d["run"]), default=None)
    summary = [p(t(", ".join(parts) + ".", "strong"))]
    if group["kind"] == "epic":
        summary.append(p(t("Epic: "), card(f"{site}/browse/{group['ref']}")))
    if last:
        summary.append(p(t(f"Last test run {last.strftime('%d %b %Y, %H:%M UTC')}. "
                           f"Updated by TestNinja {now}.")))
    summary.append(p(t(f"Tested {tested} of {len(items)}.")))
    checked = [data[i["key"]]["pages"] for i in items if data[i["key"]].get("pages")]
    if checked:
        a11y = [c["a11y"] for c in checked if c.get("a11y")]
        issues = sum(a["issues"] for a in a11y)
        new = sum(a["new"] or 0 for a in a11y)
        changed = sum(c["visual"]["changed"] for c in checked)
        unexplained = sum(c["visual"]["unexplained"] for c in checked)
        std = next((a.get("standard") for a in a11y if a.get("standard")), "WCAG")
        bits = []
        if a11y:
            bits.append(f"{issues} accessibility issue{'s' if issues != 1 else ''} against {std}"
                        + (f" ({new} new in pull requests)" if new else ""))
        bits.append(f"{changed} page{'s' if changed != 1 else ''} changed visually"
                    + (f", {unexplained} change{'s' if unexplained != 1 else ''} not explained by "
                       "the work item" if unexplained else ""))
        summary.append(p(t("Pages checked in the latest runs: ", "strong"),
                         t("; ".join(bits) + ".")))

    rows = []
    for i in items:
        d = data[i["key"]]
        st = statuses[i["key"]]
        c = counts(d["results"])
        from .screens import label
        run_screens = list((d["run"] or {}).get("screens") or [])
        where = (" on " + ", ".join(label(x) for x in run_screens)
                 if run_screens and run_screens != ["desktop"] else "")
        detail = (f"{c['passed'] + c['overridden']} of {len(d['results'])} passed{where}"
                  if d["results"] else "No run yet")
        when = ((d["run"]["finished_at"] or d["run"]["created_at"]).strftime("%d %b %Y")
                if d["run"] else "")
        approval = next((x for x in d["decisions"]
                         if d["run"] and x["commit"] == d["run"]["commit_sha"]), None)
        rows.append([[card(f"{site}/browse/{i['key']}")],
                     [status_lozenge(st.upper(), COLOR.get(st, "neutral"))],
                     [t(detail)],
                     [t({"approved": "Approved", "changes_requested": "Changes requested"}
                        .get((approval or {}).get("decision"), "-"))],
                     [t(when)]])
    results = [table(["Work item", "Result", "Checks", "Review", "Tested"], rows,
                     [340, 140, 140, 160, 130])] if rows else [p(t("No work items yet."))]

    failures = []
    for i in items:
        d = data[i["key"]]
        for r in d["results"]:
            if r["status"] not in ("failed", "could_not_verify"):
                continue
            from .builds import build_name
            from .screens import label
            screen = f" ({label(r['screen'])})" if r.get("screen") and r["screen"] != "desktop" \
                else ""
            failures.append(h(f"{i['key']}: {plain(r['criterion'])}{screen}"[:250], 3))
            build = ((d["run"] or {}).get("app_builds") or {}).get(r.get("screen") or "")
            failures.append(p(t(WORDS.get(r["status"], r["status"]), "strong"),
                              t(" on "), card(f"{site}/browse/{i['key']}"),
                              *([t(f" in the {label(r['screen'])} build {build_name(build)}")]
                                if build else [])))
            if r.get("steps"):
                failures.append({"type": "orderedList", "content": [
                    {"type": "listItem", "content": [p(t(plain(s)))]} for s in r["steps"]]})
            if r.get("expected"):
                failures += finding("Expected: ", r["expected"])
            seen = r.get("observed") or r.get("blocker")
            if seen:
                failures += finding("What happened: ", seen)
            a = (d.get("analyses") or {}).get(r["position"])
            if a:
                from .analysis import cause_line
                line = cause_line(a)
                if line:
                    label, _, rest = line.partition(": ")
                    failures += finding(f"{label}: ", rest)
                if a.get("fix"):
                    failures += finding("Suggested fix: ", a["fix"])
        if d["bugs"]:
            failures.append(p(t(f"Open bugs for {i['key']}: ", "strong"),
                              *[card(f"{site}/browse/{b}") for b in d["bugs"]]))
    if not failures:
        failures = [p(t("No failures in the latest runs."))]

    decisions = []
    for i in items:
        for x in data[i["key"]]["decisions"][:5]:
            where = f"{x['repo'] or ''} #{x['number']}"
            decisions.append([[card(f"{site}/browse/{i['key']}")],
                              [t(where, href=x["url"]) if x.get("url") else t(where)],
                              [t((x["commit"] or "")[:7], "code")],
                              [t("Approved" if x["decision"] == "approved"
                                 else "Changes requested")],
                              [mention(x["by"])] if x.get("by") else [t("-")],
                              [t(x["at"].strftime("%d %b %Y, %H:%M"))],
                              [t(plain(x["reason"]) or "-")]])
    signoff = [table(["Work item", "Pull request", "Commit", "Decision", "By", "When",
                      "Reason"], decisions, [250, 190, 90, 110, 140, 130, 180])] if decisions \
        else [p(t("No review decisions on pull requests yet."))]
    return {"Summary": summary, "Results": results, "Failures": failures, "Sign-off": signoff}


def intro() -> dict:
    return panel("info", p(t("TestNinja updates this page after every test run on these work "
                             "items, and reads "), t(NOTES, "strong"), t(" and "),
                           t(KNOWN, "strong"),
                           t(" before the next run. Edit those two sections freely; TestNinja "
                             "rewrites only Summary, Results, Failures and Sign-off.")))


def default_notes() -> list[dict]:
    return [h(NOTES), p(t("Notes for whoever tests this next, TestNinja included: how to reach "
                          "the feature, test data that works, things to leave alone.", "em"))]


def default_known() -> list[dict]:
    return [h(KNOWN), p(t("Problems the team already knows about. TestNinja still checks them, "
                          "and calls a match a known issue rather than a new failure.", "em"))]


def merge(existing: dict | None, owned: dict[str, list], new_notes: list[str],
          run_label: str) -> tuple[dict, int]:
    """The page with TestNinja's sections replaced and new notes added; returns (adf, number
    of notes added)."""
    kept: list[tuple[str | None, list[dict]]] = []
    for title, nodes in sections(existing):
        if title is None or title in OWNED:
            continue                     # the intro and owned sections are written fresh
        kept.append((title, nodes))
    if not any(title == NOTES for title, _ in kept):
        kept.insert(0, (NOTES, default_notes()))
    if not any(title == KNOWN for title, _ in kept):
        idx = next(i for i, (title, _) in enumerate(kept) if title == NOTES) + 1
        kept.insert(idx, (KNOWN, default_known()))
    added = 0
    for title, nodes in kept:
        if title != NOTES:
            continue
        have = norm(adf_text({"type": "doc", "content": nodes}))
        fresh = [n for n in new_notes if norm(n) and norm(n) not in have]
        if fresh:
            items = [[t(plain(n)), t(f"  ({run_label})", "em")] for n in fresh]
            lists = [n for n in nodes if n.get("type") == "bulletList"]
            if lists:
                lists[-1]["content"] += bullets(items)["content"]
            else:
                nodes.append(bullets(items))
            added = len(fresh)
    content = [intro()]
    for name in OWNED:
        content += [h(name)] + owned[name]
    for _, nodes in kept:
        content += nodes
    return {"type": "doc", "version": 1, "content": content}, added


def page_title(group: dict) -> str:
    if group["kind"] == "epic":
        return f"Test report: {group['name']} ({group['ref']})"[:255]
    if group["kind"] == "release":
        return f"Release test report: {group['name']}"[:255]
    return f"Test report: {group['name']} ({group['ref']}), work items without an epic"[:255]


# ---------------------------------------------------------------- writing

async def ensure_parent(cf: Confluence, installation_id: str, settings: dict) -> str | None:
    if settings["parentId"]:
        page = await cf.page(settings["parentId"], body=False)
        if page and page.get("status") == "current":
            return settings["parentId"]
    space = settings["spaceId"]
    found = await cf.find_page(space, PARENT_TITLE)
    if not found:
        found = await cf.create_page(space, PARENT_TITLE, {"type": "doc", "version": 1, "content": [
            p(t("Test reports TestNinja keeps for each epic and release, listed under this page. "
                "Each one is updated after every test run on its work items; the page history "
                "shows what was known when."))]})
    async with db.pool.connection() as conn:
        await conn.execute("update installations set reports_parent_id = %s "
                           "where installation_id = %s", (found["id"], installation_id))
    return found["id"]


async def write_report(installation_id: str, group: dict, *, notes: list[str] | None = None,
                       run_label: str = "", settings: dict | None = None) -> dict | None:
    """Create or update one report page. Returns {pageId, url, notesAdded} or None."""
    settings = settings or await page_settings(installation_id)
    if not settings["spaceId"]:
        return None
    lock = _locks.setdefault((installation_id, group["kind"], group["ref"]), asyncio.Lock())
    async with lock:
        found = await jira_for(installation_id)
        if not found:
            return None
        jira, site = found
        items = await members(jira, group, installation_id)
        data = await facts(installation_id, [i["key"] for i in items])
        owned = owned_sections(group, items, data, site)
        cf = await Confluence.for_installation(installation_id)
        async with db.pool.connection() as conn:
            row = await (await conn.execute(
                """select page_id from report_pages where installation_id = %s and kind = %s
                   and ref = %s""", (installation_id, group["kind"], group["ref"]))).fetchone()
        page = await cf.page(row[0]) if row else None
        if page and page.get("status") not in (None, "current"):
            page = None
        title = page_title(group)
        tally = [item_status(data[i["key"]]) for i in items]
        byline = {"title": f"{tally.count('Passed')} of {len(items)} passed",
                  "tooltip": "TestNinja: latest results of the work items on this page"}
        for attempt in range(2):
            adf, added = merge(page["adf"] if page else None, owned, notes or [], run_label)
            try:
                if page:
                    res = await cf.update_page(page["id"], page["title"] or title, adf,
                                               page["version"],
                                               f"TestNinja: results updated{' after ' + run_label if run_label else ''}")
                    page_id, url = page["id"], page.get("url")
                else:
                    parent = await ensure_parent(cf, installation_id, settings)
                    res = await cf.create_page(settings["spaceId"], title, adf, parent)
                    page_id, url = res["id"], res.get("url")
                break
            except RuntimeError as err:
                if "409" in str(err) and page and attempt == 0:
                    page = await cf.page(page["id"])        # someone saved meanwhile
                    continue
                if "title" in str(err).lower() and not page and attempt == 0:
                    existing = await cf.find_page(settings["spaceId"], title)
                    if existing:
                        page = await cf.page(existing["id"])
                        continue
                raise
        try:
            await cf.set_property(page_id, BYLINE_PROPERTY, byline)
        except Exception:  # noqa: BLE001  (the byline is a nice-to-have)
            log.info("byline property on %s failed", page_id, exc_info=True)
        async with db.pool.connection() as conn:
            await conn.execute(
                """insert into report_pages (installation_id, kind, ref, page_id, title,
                                             space_key, last_written_version, updated_at)
                   values (%s, %s, %s, %s, %s, %s, %s, now())
                   on conflict (installation_id, kind, ref) do update set
                     page_id = excluded.page_id, title = excluded.title,
                     last_written_version = excluded.last_written_version,
                     last_error = null, updated_at = now()""",
                (installation_id, group["kind"], group["ref"], page_id, title,
                 settings["spaceKey"], res.get("version")))
        return {"pageId": page_id, "url": url, "notesAdded": added}


async def on_run_finished(run_id: str) -> None:
    """After a run: update the pages its work item belongs on, adding the tester's notes."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select r.installation_id, r.issue_key, r.purpose, e.next_notes, r.commit_sha
               from runs r left join run_evidence e on e.run_id = r.id where r.id = %s""",
            (run_id,))).fetchone()
    if not row or row[2] != "test":
        return
    installation_id, key, _, notes, commit = row
    settings = await page_settings(installation_id)
    if not settings["spaceId"]:
        return
    label = f"run on {key}" + (f", commit {commit[:7]}" if commit else "") + ", " + \
        datetime.now(UTC).strftime("%d %b %Y")
    for group in await groups_for(installation_id, key, settings):
        try:
            await write_report(installation_id, group,
                               notes=(notes or []) if group["kind"] != "release" else [],
                               run_label=label, settings=settings)
        except ConfluenceUnavailable as err:
            log.info("report page for %s skipped: %s", key, err)
            await _note_error(installation_id, group, str(err))
        except Exception as err:  # noqa: BLE001
            log.exception("report page for %s failed", key)
            await _note_error(installation_id, group, str(err)[:300])


async def _note_error(installation_id: str, group: dict, error: str) -> None:
    async with db.pool.connection() as conn:
        await conn.execute(
            """update report_pages set last_error = %s, updated_at = now()
               where installation_id = %s and kind = %s and ref = %s""",
            (error, installation_id, group["kind"], group["ref"]))
