"""Test suites: lasting tests for a feature, a flow or an API, beyond one work item.

A team gives TestNinja its documents (Confluence spec and user-flow pages, work items or an epic,
links, an OpenAPI description, notes), the address of a build or environment and, if needed, a
saved test account. An exploring run reads the documents, uses the app, and proposes tests
grouped by feature or flow, each with plain steps and an expected result, linked to the document
it came from (the runner's explore.py). People review the proposals in Jira: keep, edit or drop.

Kept tests run as a suite run on any address (a run whose criteria are the tests), from the
TestNinja page in Jira, Rovo, a coding agent (MCP), on a schedule, and on pull requests that
reach the suite's area (impact.py picks the tests). Each suite has a Confluence page TestNinja
keeps: what it covers, every test with its latest result, and Testing notes people write, which
the tester reads before each suite run.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, forge_tokens

log = logging.getLogger("testninja.suites")
router = APIRouter()

MAX_TESTS_PER_RUN = 40
SCHEDULES = ("none", "hourly", "daily", "weekdays")
URL = re.compile(r"^https?://\S+\.\S+")


# ---------------------------------------------------------------- reading

def test_view(row: dict) -> dict:
    return {"id": str(row["id"]), "position": row["position"], "group": row["group_name"],
            "title": row["title"], "kind": row["kind"], "steps": row["steps"] or [],
            "expected": row["expected"], "source": row["source"], "priority": row["priority"],
            "pageUrl": row["page_url"], "status": row["status"],
            "lastStatus": row["last_status"],
            "lastRunId": str(row["last_run_id"]) if row["last_run_id"] else None,
            "lastRunAt": row["last_run_at"].isoformat() if row["last_run_at"] else None,
            "afterTestId": str(row["after_test_id"]) if row.get("after_test_id") else None}


def suite_view(row: dict, counts: dict | None = None) -> dict:
    c = counts or {}
    return {"id": str(row["id"]), "name": row["name"], "projectKey": row["project_key"],
            "goal": row["goal"], "targetUrl": row["target_url"],
            "testAccountId": str(row["test_account_id"]) if row["test_account_id"] else None,
            "kinds": row["kinds"] or ["web"], "allowChanges": row["allow_changes"],
            "maxTests": row["max_tests"], "sources": row["sources"] or [],
            "pages": row["pages"] or [], "notes": row["notes"] or [],
            "summary": row["summary"],
            "exploreRunId": str(row["explore_run_id"]) if row["explore_run_id"] else None,
            "lastRunId": str(row["last_run_id"]) if row["last_run_id"] else None,
            "epicKey": row["epic_key"], "components": row["components"] or [],
            "labels": row["labels"] or [], "onPullRequests": row["on_pull_requests"],
            "schedule": row["schedule"],
            "nextRunAt": row["next_run_at"].isoformat() if row["next_run_at"] else None,
            "pageId": row["page_id"], "createdBy": row["created_by"],
            "createdAt": row["created_at"].isoformat(),
            "updatedAt": row["updated_at"].isoformat(),
            "counts": {"active": c.get("active", 0), "proposed": c.get("proposed", 0),
                       "rejected": c.get("rejected", 0), "passed": c.get("passed", 0),
                       "failed": c.get("failed", 0)}}


async def _rows(conn, sql: str, args: tuple) -> list[dict]:
    cur = await conn.execute(sql, args)
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r)) for r in await cur.fetchall()]


async def load_suite(conn, installation_id: str, suite_id: str) -> dict | None:
    try:
        rows = await _rows(conn, "select * from test_suites where id = %s and installation_id = %s",
                           (suite_id, installation_id))
    except Exception:  # a malformed id is not found
        return None
    return rows[0] if rows else None


async def tests_of(conn, suite_id: str, statuses: tuple = ("active", "proposed")) -> list[dict]:
    return await _rows(conn, """select * from suite_tests where suite_id = %s
                                and status = any(%s) order by position""",
                       (suite_id, list(statuses)))


async def test_info(conn, ids: list[str]) -> dict[str, dict]:
    """Titles and groups of suite tests, for showing a suite run's results."""
    if not ids:
        return {}
    rows = await _rows(conn, """select id, title, group_name, kind, steps, expected
                                from suite_tests where id = any(%s::uuid[])""", (ids,))
    return {str(r["id"]): {"title": r["title"], "group": r["group_name"], "testKind": r["kind"],
                           "plannedSteps": r["steps"] or [], "expectedText": r["expected"]}
            for r in rows}


def criterion_text(t: dict, after: dict | None = None) -> str:
    """A suite test as the tester reads it: the title, the steps and what passes. A chained test
    says it continues from where its first test ended."""
    steps = "\n".join(f"   {i}. {s}" for i, s in enumerate(t["steps"] or [], 1))
    kind = " (API test)" if t["kind"] == "api" else ""
    cont = (f"\n   Continues from \"{after['title']}\": start on the screen and with the state "
            "that test left (signed in, items created). Do not reload, sign out or start over."
            if after else "")
    return f"{t['title']}{kind}{cont}\n   Steps:\n{steps}\n   Passes when: {t['expected']}"


def chain_order(tests: list[dict], all_tests: list[dict]) -> list[dict]:
    """The tests to run in an order where every chained test comes right after the test it
    starts from; a chained test brings its first test along when that was not picked."""
    by_id = {str(t["id"]): t for t in all_tests}
    out: list[dict] = []
    seen: set[str] = set()

    def add(t: dict, depth: int = 0) -> None:
        tid = str(t["id"])
        if tid in seen or depth > 10:
            return
        before = by_id.get(str(t.get("after_test_id") or ""))
        if before:
            add(before, depth + 1)
        seen.add(tid)
        out.append(t)
    for t in tests:
        add(t)
    return out


# ---------------------------------------------------------------- exploring

async def on_explore_item(conn, run_id: str, item: dict) -> None:
    """One proposal, page or note from an exploring run, saved on its suite as it arrives."""
    row = await (await conn.execute("select suite_id from runs where id = %s",
                                     (run_id,))).fetchone()
    if not row or not row[0]:
        return
    suite_id = row[0]
    kind = item.get("kind")
    if kind == "test":
        steps = [str(s)[:300] for s in (item.get("steps") or [])][:12]
        if not item.get("title") or not steps or not item.get("expected"):
            return
        dup = await (await conn.execute(
            "select 1 from suite_tests where suite_id = %s and lower(title) = lower(%s)",
            (suite_id, item["title"][:200]))).fetchone()
        if dup:
            return
        await conn.execute(
            """insert into suite_tests (suite_id, position, group_name, title, kind, steps,
                                        expected, source, priority, page_url, status,
                                        from_run_id)
               values (%s, coalesce((select max(position) from suite_tests where suite_id = %s),
                                    0) + 1, %s, %s, %s, %s, %s, %s, %s, %s, 'proposed', %s)""",
            (suite_id, suite_id, (item.get("group") or "General")[:80], item["title"][:200],
             "api" if item.get("testKind") == "api" else "web", json.dumps(steps),
             item["expected"][:1200], (item.get("source") or "explored")[:200],
             "high" if item.get("priority") == "high" else "normal",
             (item.get("pageUrl") or None), run_id))
    elif kind == "page":
        await conn.execute(
            """update test_suites set pages = (case when jsonb_array_length(pages) >= 80 then pages
                                               else pages || %s::jsonb end), updated_at = now()
               where id = %s and not exists (select 1 from jsonb_array_elements(pages) p
                                             where p->>'url' = %s)""",
            (json.dumps([{k: item.get(k) for k in ("url", "title", "text")}]), suite_id,
             item.get("url") or ""))
    elif kind in ("mismatch", "unreachable"):
        await conn.execute(
            """update test_suites set notes = notes || %s::jsonb, updated_at = now()
               where id = %s and jsonb_array_length(notes) < 60""",
            (json.dumps([{k: item.get(k) for k in ("kind", "source", "says", "title", "text")}]),
             suite_id))
    elif kind == "summary":
        await conn.execute("update test_suites set summary = %s, updated_at = now() where id = %s",
                           ((item.get("text") or "")[:800], suite_id))


async def explore_inputs(conn, run_id: str) -> dict | None:
    """What the explorer reads: the suite's goal, its documents as text, links and API
    descriptions to fetch, and the tests it already has."""
    row = await (await conn.execute("select suite_id, installation_id from runs where id = %s",
                                    (run_id,))).fetchone()
    if not row or not row[0]:
        return None
    suite = await load_suite(conn, row[1], str(row[0]))
    if not suite:
        return None
    existing = await tests_of(conn, str(suite["id"]), ("active", "proposed", "rejected"))
    docs, links, openapi, hosts = [], [], [], []
    for src in suite["sources"] or []:
        kind = src.get("kind")
        try:
            if kind == "confluence" and src.get("id"):
                docs.append(await _confluence_text(row[1], src))
            elif kind == "jira" and src.get("key"):
                docs.append(await _jira_text(row[1], src))
            elif kind == "text" and src.get("text"):
                docs.append({"kind": "notes", "title": src.get("title") or "Notes from the team",
                             "text": src["text"][:20000]})
            elif kind == "link" and URL.match(src.get("url") or ""):
                links.append(src["url"])
            elif kind == "openapi" and URL.match(src.get("url") or ""):
                openapi.append(src["url"])
                from .previews import host_of
                hosts.append(host_of(src["url"]))
        except Exception as err:  # one unreadable document must not stop exploring
            log.warning("source %s unreadable: %s", src, err)
            docs.append({"kind": kind, "title": src.get("title") or kind,
                         "text": f"(TestNinja could not read this document: {err})"})
    return {"id": str(suite["id"]), "name": suite["name"], "goal": suite["goal"],
            "kinds": suite["kinds"] or ["web"], "allowChanges": suite["allow_changes"],
            "maxTests": suite["max_tests"], "sources": [d for d in docs if d],
            "links": links, "openapi": openapi, "hosts": [h for h in hosts if h],
            "existing": [{"group": t["group_name"], "title": t["title"]} for t in existing]}


async def _confluence_text(installation_id: str, src: dict) -> dict:
    from .confluence import Confluence, adf_text
    cf = await Confluence.for_installation(installation_id)
    page = await cf.page(src["id"])
    if not page:
        return {"kind": "confluence", "title": src.get("title") or "Confluence page",
                "text": "(page not found)"}
    return {"kind": "Confluence page", "title": page["title"],
            "text": adf_text(page["adf"], 20000) if page.get("adf") else ""}


async def _jira_text(installation_id: str, src: dict) -> dict:
    from .confluence import adf_text
    from .runs import site_ticket
    from .report_pages import jira_for
    key = src["key"].upper()
    ticket = await site_ticket(installation_id, key)
    text = [f"{key}: {ticket.get('summary') or ''}"]
    if ticket.get("criteria"):
        text.append("Acceptance criteria:\n" + "\n".join(f"- {c}" for c in ticket["criteria"]))
    if ticket.get("context"):
        text.append(ticket["context"])
    # An epic: its children's summaries and criteria too.
    found = await jira_for(installation_id)
    if found:
        jira, _ = found
        try:
            children = await jira.search(f'parent = "{key}" order by created asc',
                                         fields="summary,description", limit=30)
            for issue in children:
                f = issue.get("fields") or {}
                desc = adf_text(f.get("description"), 1500) if f.get("description") else ""
                text.append(f"Child {issue['key']}: {f.get('summary')}\n{desc}")
        except Exception:  # noqa: BLE001  (not an epic, or no access)
            pass
    return {"kind": "Jira work item", "title": f"{key} {ticket.get('summary') or ''}",
            "text": "\n\n".join(text)[:20000]}


# ---------------------------------------------------------------- starting runs

class CannotRun(Exception):
    """The suite run could not start; the message is for the person who asked."""


async def start_explore(installation_id: str, suite_id: str, *, triggered_by: str | None,
                        steering: str | None = None) -> str:
    from .runs import insert_and_launch
    async with db.pool.connection() as conn:
        suite = await load_suite(conn, installation_id, suite_id)
        if not suite:
            raise CannotRun("That test suite no longer exists.")
        if not URL.match(suite["target_url"] or ""):
            raise CannotRun("Give the suite an address to explore, such as your staging site.")
        busy = await (await conn.execute(
            """select 1 from runs where suite_id = %s and purpose = 'explore'
               and state in ('queued', 'running')""", (suite_id,))).fetchone()
        if busy:
            raise CannotRun("TestNinja is already exploring for this suite.")
        ticket = {"summary": f"Exploring for the test suite \"{suite['name']}\"",
                  "context": suite["goal"]}
        run_id = await insert_and_launch(
            conn, installation_id=installation_id, issue_key=f"suite:{suite_id}", ticket=ticket,
            preview=suite["target_url"], criteria=[], trigger="explore",
            triggered_by=triggered_by, steering=steering,
            account_id=str(suite["test_account_id"]) if suite["test_account_id"] else None,
            purpose="explore", screens=["desktop"], suite_id=suite_id)
        await conn.execute("update test_suites set explore_run_id = %s, updated_at = now() "
                           "where id = %s", (run_id, suite_id))
    return run_id


async def start_suite_run(installation_id: str, suite_id: str, *, triggered_by: str | None,
                          trigger: str = "suite", target_url: str | None = None,
                          test_ids: list[str] | None = None, groups: list[str] | None = None,
                          screens: list[str] | None = None, test_account_id: str | None = None,
                          steering: str | None = None, report_to: dict | None = None) -> str:
    """Run a suite's kept tests (or some of them) on an address. Returns the run id."""
    from .runs import insert_and_launch
    async with db.pool.connection() as conn:
        suite = await load_suite(conn, installation_id, suite_id)
        if not suite:
            raise CannotRun("That test suite no longer exists.")
        target = (target_url or suite["target_url"] or "").strip()
        if not URL.match(target):
            raise CannotRun("Give an address to run the suite on, such as your staging site.")
        busy = await (await conn.execute(
            """select id from runs where suite_id = %s and purpose = 'suite'
               and state in ('queued', 'running') limit 1""", (suite_id,))).fetchone()
        if busy:
            return str(busy[0])
        tests = await tests_of(conn, suite_id, ("active",))
        if test_ids:
            tests = [t for t in tests if str(t["id"]) in set(test_ids)]
        if groups:
            wanted = {g.lower() for g in groups}
            tests = [t for t in tests if t["group_name"].lower() in wanted]
        if not tests:
            raise CannotRun("This suite has no kept tests to run yet. Review the proposed "
                            "tests and keep the ones you want first.")
        everything = await tests_of(conn, suite_id, ("active",))
        tests = chain_order(tests, everything)[:MAX_TESTS_PER_RUN]
        by_id = {str(t["id"]): t for t in everything}
        texts = [criterion_text(t, by_id.get(str(t.get("after_test_id") or "")))
                 for t in tests]
        account = test_account_id if test_account_id not in (None, "") else (
            str(suite["test_account_id"]) if suite["test_account_id"] else None)
        if account == "none":
            account = None
        guide = await suite_notes(installation_id, suite)
        ticket = {"summary": f"Test suite \"{suite['name']}\"",
                  "context": "\n\n".join(x for x in (suite["goal"], guide) if x) or None}
        run_id = await insert_and_launch(
            conn, installation_id=installation_id, issue_key=f"suite:{suite_id}", ticket=ticket,
            preview=target, criteria=texts, trigger=trigger, triggered_by=triggered_by,
            steering=steering, account_id=account, purpose="suite",
            screens=screens or ["desktop"], report_to=report_to, suite_id=suite_id)
        by_text = dict(zip(texts, (str(t["id"]) for t in tests)))
        for text, tid in by_text.items():
            await conn.execute("""update criterion_results set test_id = %s
                                  where run_id = %s and criterion = %s""", (tid, run_id, text))
        # A chained test's row points at its first test's row on the same screen and place,
        # so the runner can say it was not tested when that one did not pass.
        for t in tests:
            if t.get("after_test_id") and str(t["after_test_id"]) in by_text.values():
                await conn.execute(
                    """update criterion_results c set after_position = p.position
                       from criterion_results p
                       where c.run_id = %s and c.test_id = %s and p.run_id = c.run_id
                         and p.test_id = %s and p.screen is not distinct from c.screen
                         and p.place is not distinct from c.place""",
                    (run_id, t["id"], t["after_test_id"]))
        await conn.execute("update test_suites set last_run_id = %s, updated_at = now() "
                           "where id = %s", (run_id, suite_id))
    return run_id


async def suite_notes(installation_id: str, suite: dict) -> str | None:
    """The Testing notes people wrote on the suite's Confluence page, read before each run."""
    if not suite.get("page_id"):
        return None
    try:
        from .confluence import Confluence, adf_text, sections
        cf = await Confluence.for_installation(installation_id)
        page = await cf.page(suite["page_id"])
        for title, nodes in sections(page["adf"] if page else None):
            if title and title.strip().lower() == "testing notes":
                text = adf_text({"type": "doc", "content": nodes}, 6000).strip()
                return f"Testing notes from the suite's Confluence page:\n{text}" if text else None
    except Exception:  # noqa: BLE001  (notes help; a run goes on without them)
        log.info("suite notes", exc_info=True)
    return None


async def on_run_finished(run_id: str) -> None:
    """After an exploring run: say how many tests it proposed. After a suite run: each test's
    latest result, and the suite's Confluence page."""
    try:
        async with db.pool.connection() as conn:
            row = await (await conn.execute(
                "select purpose, suite_id, installation_id, state from runs where id = %s",
                (run_id,))).fetchone()
            if not row or not row[1] or row[0] not in ("explore", "suite"):
                return
            purpose, suite_id, installation_id, state = row
            if purpose == "explore":
                n = (await (await conn.execute(
                    "select count(*) from suite_tests where from_run_id = %s",
                    (run_id,))).fetchone())[0]
                await conn.execute(
                    "update runs set summary = %s where id = %s",
                    (f"Proposed {n} test{'s' if n != 1 else ''} for review." if n else
                     "Explored the app but proposed no tests.", run_id))
                return
            await conn.execute(
                """update suite_tests t set last_status = c.status, last_run_id = %s,
                          last_run_at = now(), updated_at = now()
                   from (select test_id, case when bool_or(status = 'failed') then 'failed'
                                              when bool_or(status = 'could_not_verify')
                                                then 'could_not_verify'
                                              when bool_and(status in ('passed', 'overridden'))
                                                then 'passed' else 'not_tested' end as status
                         from criterion_results where run_id = %s and test_id is not null
                         group by test_id) c
                   where t.id = c.test_id""", (run_id, run_id))
        await write_suite_page(installation_id, str(suite_id))
        async with db.pool.connection() as conn:
            report = (await (await conn.execute("select report_to from runs where id = %s",
                                                (run_id,))).fetchone() or [None])[0] or {}
        if report.get("release") and state in ("finished", "error"):
            await release_follow_up(installation_id, str(suite_id), str(report["release"]))
    except Exception:  # noqa: BLE001
        log.exception("suite follow-up for %s", run_id)


async def schedule_next(schedule: str, now: datetime | None = None) -> datetime | None:
    now = now or datetime.now(UTC)
    if schedule == "hourly":
        return now + timedelta(hours=1)
    if schedule in ("daily", "weekdays"):
        nxt = (now + timedelta(days=1)).replace(hour=6, minute=0, second=0, microsecond=0)
        while schedule == "weekdays" and nxt.weekday() >= 5:
            nxt += timedelta(days=1)
        return nxt
    return None


async def run_due(installation_id: str) -> None:
    """Called every few minutes (the Jira app's scheduled trigger): start suites whose
    schedule is due."""
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select id, schedule from test_suites where installation_id = %s
               and schedule <> 'none' and next_run_at is not null and next_run_at <= now()
               limit 5""", (installation_id,))).fetchall()
        for sid, schedule in rows:
            await conn.execute("update test_suites set next_run_at = %s where id = %s",
                               (await schedule_next(schedule), sid))
    for sid, _ in rows:
        try:
            await start_suite_run(installation_id, str(sid), triggered_by=None,
                                  trigger="schedule")
        except CannotRun as err:
            log.info("scheduled suite %s not run: %s", sid, err)


# ---------------------------------------------------------------- the suite's Confluence page

async def write_suite_page(installation_id: str, suite_id: str) -> dict | None:
    """Create or update the suite's page under "TestNinja test reports": what it covers, every
    kept test with its latest result, differences from the documents. TestNinja rewrites only
    those sections; Testing notes belong to people and are read before each suite run."""
    from .confluence import Confluence, ConfluenceUnavailable
    from .confluence import sections
    from .report_pages import (bullets, default_notes, ensure_parent, h, p, page_settings,
                               panel, plain, status_lozenge, t, table)
    settings = await page_settings(installation_id)
    if not settings.get("spaceId"):
        return None
    async with db.pool.connection() as conn:
        suite = await load_suite(conn, installation_id, suite_id)
        if not suite:
            return None
        tests = await tests_of(conn, suite_id, ("active",))
        last = await (await conn.execute(
            "select summary, finished_at from runs where id = %s",
            (suite["last_run_id"],))).fetchone() if suite["last_run_id"] else None
    colours = {"passed": ("Passed", "green"), "failed": ("Failed", "red"),
               "could_not_verify": ("Not verified", "yellow"), "not_tested": ("Not tested",
                                                                              "neutral")}
    rows = []
    for test in tests:
        label, colour = colours.get(test["last_status"] or "", ("Not run", "neutral"))
        rows.append([[t(test["group_name"])], [t(plain(test["title"]), "strong")],
                     [t("; ".join(plain(x) for x in test["steps"] or [])[:900])],
                     [t(plain(test["expected"])[:600])], [status_lozenge(label, colour)]])
    summary = [p(t(suite["summary"] or suite["goal"] or
                   f"{len(tests)} tests TestNinja runs on {suite['target_url'] or 'the app'}."))]
    if last:
        summary.append(p(t("Latest run: ", "strong"), t(last[0] or "")))
    owned = {
        "Summary": summary,
        "Tests": [table(["Group", "Test", "Steps", "Passes when", "Latest"], rows,
                        [110, 200, 300, 220, 100])] if rows else
                 [p(t("No kept tests yet. Review the proposed tests in Jira."))],
    }
    mismatches = [n for n in suite["notes"] or [] if n.get("kind") == "mismatch"]
    owned["Differences from the documents"] = [bullets([[
        t(f"{m.get('source') or 'A document'} says: ", "strong"), t(m.get("says") or ""),
        t(" The app: "), t(m.get("text") or "")] for m in mismatches])] if mismatches else [
        p(t("None found while exploring."))]
    title = f"Test suite: {suite['name']}"[:255]
    try:
        cf = await Confluence.for_installation(installation_id)
        page = await cf.page(suite["page_id"]) if suite["page_id"] else None
        if page and page.get("status") not in (None, "current"):
            page = None
        kept = [(name, nodes) for name, nodes in sections(page["adf"] if page else None)
                if name is not None and name not in owned]
        if not any(name == "Testing notes" for name, _ in kept):
            kept.insert(0, ("Testing notes", default_notes()))
        content = [panel("info", p(t(
            "TestNinja keeps Summary, Tests and Differences from the documents up to date after "
            "each run of this suite. Testing notes are yours: the tester reads them before "
            "every run.")))]
        for name in owned:
            content += [h(name)] + owned[name]
        for _, nodes in kept:
            content += nodes
        adf = {"type": "doc", "version": 1, "content": content}
        if page:
            res = await cf.update_page(page["id"], page["title"] or title, adf, page["version"],
                                       "TestNinja: suite results updated")
            page_id = page["id"]
        else:
            parent = await ensure_parent(cf, installation_id, settings)
            res = await cf.create_page(settings["spaceId"], title, adf, parent)
            page_id = res["id"]
    except (ConfluenceUnavailable, RuntimeError) as err:
        log.info("suite page for %s: %s", suite_id, err)
        return None
    async with db.pool.connection() as conn:
        await conn.execute("update test_suites set page_id = %s where id = %s",
                           (page_id, suite_id))
    return {"pageId": page_id, "url": res.get("url")}


# ---------------------------------------------------------------- Forge routes

class SourceIn(BaseModel):
    kind: Literal["confluence", "jira", "link", "openapi", "text"]
    id: str | None = Field(default=None, max_length=40)
    key: str | None = Field(default=None, max_length=40)
    url: str | None = Field(default=None, max_length=2000)
    title: str | None = Field(default=None, max_length=300)
    text: str | None = Field(default=None, max_length=30000)


class SuiteIn(BaseModel):
    suiteId: str | None = None
    name: str = Field(min_length=1, max_length=120)
    projectKey: str | None = Field(default=None, max_length=20)
    goal: str | None = Field(default=None, max_length=4000)
    targetUrl: str | None = Field(default=None, max_length=2000)
    testAccountId: str | None = None
    kinds: list[Literal["web", "api"]] = Field(default_factory=lambda: ["web"], max_length=2)
    allowChanges: bool = False
    maxTests: int = Field(default=25, ge=5, le=60)
    sources: list[SourceIn] = Field(default_factory=list, max_length=20)
    epicKey: str | None = Field(default=None, max_length=40)
    components: list[str] = Field(default_factory=list, max_length=20)
    labels: list[str] = Field(default_factory=list, max_length=20)
    onPullRequests: Literal["affected", "all", "never"] = "affected"
    schedule: Literal["none", "hourly", "daily", "weekdays"] = "none"
    explore: bool = True
    steering: str | None = Field(default=None, max_length=2000)


async def _account_ok(conn, installation_id: str, account: str | None) -> str | None:
    if not account or account == "none":
        return None
    ok = await (await conn.execute(
        "select 1 from test_accounts where id = %s and installation_id = %s",
        (account, installation_id))).fetchone()
    if not ok:
        raise HTTPException(400, {"error": "That test account no longer exists."})
    return account


@router.post("/forge/suites/save")
async def save_suite(body: SuiteIn, ctx: Annotated[ForgeContext, Depends(forge_context)],
                     tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Create a suite (and start exploring for it), or change one."""
    from .pullrequests import remember
    await remember(ctx, tokens)
    if body.targetUrl and not URL.match(body.targetUrl.strip()):
        raise HTTPException(400, {"error": "The address must start with https://"})
    sources = [s.model_dump(exclude_none=True) for s in body.sources]
    for s in sources:
        if s["kind"] in ("link", "openapi") and not URL.match(s.get("url") or ""):
            raise HTTPException(400, {"error": f"\"{s.get('url')}\" is not an address."})
    async with db.pool.connection() as conn:
        account = await _account_ok(conn, ctx.installation_id, body.testAccountId)
        values = (body.name.strip(), (body.projectKey or "").upper() or None, body.goal,
                  (body.targetUrl or "").strip() or None, account, body.kinds or ["web"],
                  body.allowChanges, body.maxTests, json.dumps(sources),
                  (body.epicKey or "").upper() or None, body.components, body.labels,
                  body.onPullRequests, body.schedule, await schedule_next(body.schedule))
        if body.suiteId:
            row = await (await conn.execute(
                """update test_suites set name = %s, project_key = %s, goal = %s,
                          target_url = %s, test_account_id = %s, kinds = %s, allow_changes = %s,
                          max_tests = %s, sources = %s, epic_key = %s, components = %s,
                          labels = %s, on_pull_requests = %s, schedule = %s,
                          next_run_at = %s, updated_at = now()
                   where id = %s and installation_id = %s returning id""",
                (*values, body.suiteId, ctx.installation_id))).fetchone()
            if not row:
                raise HTTPException(404, {"error": "That test suite no longer exists."})
            suite_id = body.suiteId
        else:
            row = await (await conn.execute(
                """insert into test_suites (name, project_key, goal, target_url,
                                            test_account_id, kinds, allow_changes, max_tests,
                                            sources, epic_key, components, labels,
                                            on_pull_requests, schedule, next_run_at,
                                            installation_id, created_by)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   returning id""", (*values, ctx.installation_id, ctx.account_id))).fetchone()
            suite_id = str(row[0])
    started = None
    if not body.suiteId and body.explore:
        try:
            started = await start_explore(ctx.installation_id, suite_id,
                                          triggered_by=ctx.account_id, steering=body.steering)
        except CannotRun as err:
            return {**await suite_detail(ctx.installation_id, suite_id), "warning": str(err)}
    return {**await suite_detail(ctx.installation_id, suite_id), "exploreRunId": started}


async def suite_detail(installation_id: str, suite_id: str) -> dict:
    from .runs import load_run
    async with db.pool.connection() as conn:
        suite = await load_suite(conn, installation_id, suite_id)
        if not suite:
            raise HTTPException(404, {"error": "That test suite no longer exists."})
        tests = await tests_of(conn, suite_id, ("active", "proposed", "rejected"))
        runs = await _rows(conn, """select id, purpose, state, summary, created_at, trigger,
                                           preview_url
                                    from runs where suite_id = %s
                                    order by created_at desc limit 15""", (suite_id,))
        explore = await load_run(conn, str(suite["explore_run_id"]), installation_id,
                                 with_links=False) if suite["explore_run_id"] else None
    counts: dict = {}
    for test in tests:
        counts[test["status"]] = counts.get(test["status"], 0) + 1
        if test["status"] == "active" and test["last_status"]:
            counts[test["last_status"]] = counts.get(test["last_status"], 0) + 1
    return {"suite": suite_view(suite, counts), "tests": [test_view(x) for x in tests],
            "runs": [{"id": str(r["id"]), "purpose": r["purpose"], "state": r["state"],
                      "summary": r["summary"], "createdAt": r["created_at"].isoformat(),
                      "trigger": r["trigger"], "address": r["preview_url"]} for r in runs],
            "exploring": {"id": explore["id"], "state": explore["state"],
                          "summary": explore["summary"], "live": explore["live"],
                          "error": explore["error"]} if explore else None}


class SuiteRef(BaseModel):
    suiteId: str


@router.post("/forge/suites/get")
async def get_suite(body: SuiteRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    return await suite_detail(ctx.installation_id, body.suiteId)


class SuiteList(BaseModel):
    projectKey: str | None = Field(default=None, max_length=20)


@router.post("/forge/suites/list")
async def list_suites(body: SuiteList, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    return {"suites": await suites_for(ctx.installation_id, body.projectKey)}


async def suites_for(installation_id: str, project: str | None = None) -> list[dict]:
    async with db.pool.connection() as conn:
        rows = await _rows(conn, """select * from test_suites where installation_id = %s
                                    and (%s::text is null or project_key = %s)
                                    order by updated_at desc limit 100""",
                           (installation_id, (project or "").upper() or None,
                            (project or "").upper() or None))
        counts = await (await conn.execute(
            """select suite_id, status, last_status, count(*) from suite_tests
               where suite_id = any(%s) group by suite_id, status, last_status""",
            ([r["id"] for r in rows],))).fetchall()
        states = {str(r[0]): r[1] for r in await (await conn.execute(
            """select distinct on (suite_id) suite_id, state from runs where suite_id = any(%s)
               order by suite_id, created_at desc""", ([r["id"] for r in rows],))).fetchall()}
    by: dict = {}
    for sid, status, last, n in counts:
        c = by.setdefault(str(sid), {})
        c[status] = c.get(status, 0) + n
        if status == "active" and last:
            c[last] = c.get(last, 0) + n
    out = []
    for r in rows:
        view = suite_view(r, by.get(str(r["id"])))
        view["runState"] = states.get(str(r["id"]))
        out.append(view)
    return out


@router.post("/forge/suites/delete")
async def delete_suite(body: SuiteRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        await conn.execute("delete from test_suites where id = %s and installation_id = %s",
                           (body.suiteId, ctx.installation_id))
    return {"ok": True}


class ExploreIn(BaseModel):
    suiteId: str
    steering: str | None = Field(default=None, max_length=2000)


@router.post("/forge/suites/explore")
async def explore_again(body: ExploreIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Explore again: more tests, a part of the app that changed, or what the note asks."""
    try:
        run_id = await start_explore(ctx.installation_id, body.suiteId,
                                     triggered_by=ctx.account_id, steering=body.steering)
    except CannotRun as err:
        raise HTTPException(400, {"error": str(err)}) from err
    return {**await get_suite(SuiteRef(suiteId=body.suiteId), ctx), "exploreRunId": run_id}


class TestIn(BaseModel):
    suiteId: str
    id: str | None = None
    group: str = Field(default="General", max_length=80)
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["web", "api"] = "web"
    steps: list[str] = Field(min_length=1, max_length=12)
    expected: str = Field(min_length=1, max_length=1200)
    priority: Literal["high", "normal"] = "normal"
    status: Literal["active", "proposed"] = "active"
    # Chained tests: this test starts where that one ends (same suite), after it passed.
    afterTestId: str | None = Field(default=None, max_length=60)


@router.post("/forge/suites/tests/save")
async def save_test(body: TestIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    steps = [s.strip()[:300] for s in body.steps if s.strip()]
    if not steps:
        raise HTTPException(400, {"error": "Add at least one step."})
    async with db.pool.connection() as conn:
        if not await load_suite(conn, ctx.installation_id, body.suiteId):
            raise HTTPException(404, {"error": "That test suite no longer exists."})
        after = body.afterTestId or None
        if after:
            # The first test must be in this suite, and the chain must not loop back.
            chain = {str(r[0]): str(r[1]) if r[1] else None for r in await (await conn.execute(
                "select id, after_test_id from suite_tests where suite_id = %s",
                (body.suiteId,))).fetchall()}
            if after not in chain:
                raise HTTPException(400, {"error": "That test is not in this suite."})
            cur, hops = after, 0
            while cur and hops < 50:
                if body.id and cur == body.id:
                    raise HTTPException(400, {"error": "A test cannot start after a test that "
                                                       "starts after it."})
                cur, hops = chain.get(cur), hops + 1
        if body.id:
            await conn.execute(
                """update suite_tests set group_name = %s, title = %s, kind = %s, steps = %s,
                          expected = %s, priority = %s, status = %s, after_test_id = %s,
                          updated_at = now()
                   where id = %s and suite_id = %s""",
                (body.group.strip() or "General", body.title.strip(), body.kind,
                 json.dumps(steps), body.expected.strip(), body.priority, body.status, after,
                 body.id, body.suiteId))
        else:
            await conn.execute(
                """insert into suite_tests (suite_id, position, group_name, title, kind, steps,
                                            expected, source, priority, status, after_test_id)
                   values (%s, coalesce((select max(position) from suite_tests
                                         where suite_id = %s), 0) + 1,
                           %s, %s, %s, %s, %s, 'written by the team', %s, %s, %s)""",
                (body.suiteId, body.suiteId, body.group.strip() or "General", body.title.strip(),
                 body.kind, json.dumps(steps), body.expected.strip(), body.priority, body.status,
                 after))
        await conn.execute("update test_suites set updated_at = now() where id = %s",
                           (body.suiteId,))
    return await get_suite(SuiteRef(suiteId=body.suiteId), ctx)


class ReviewIn(BaseModel):
    suiteId: str
    testIds: list[str] = Field(min_length=1, max_length=200)
    decision: Literal["active", "rejected", "proposed", "deleted"]


@router.post("/forge/suites/tests/review")
async def review_tests(body: ReviewIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Keep, drop or reconsider proposed tests (several at once)."""
    async with db.pool.connection() as conn:
        if not await load_suite(conn, ctx.installation_id, body.suiteId):
            raise HTTPException(404, {"error": "That test suite no longer exists."})
        if body.decision == "deleted":
            await conn.execute("delete from suite_tests where suite_id = %s and id = any(%s::uuid[])",
                               (body.suiteId, body.testIds))
        else:
            await conn.execute(
                """update suite_tests set status = %s, updated_at = now()
                   where suite_id = %s and id = any(%s::uuid[])""",
                (body.decision, body.suiteId, body.testIds))
        await conn.execute("update test_suites set updated_at = now() where id = %s",
                           (body.suiteId,))
    if body.decision == "active":
        from .pullrequests import in_background
        in_background(write_suite_page(ctx.installation_id, body.suiteId))
    return await get_suite(SuiteRef(suiteId=body.suiteId), ctx)


class RunIn(BaseModel):
    suiteId: str
    targetUrl: str | None = Field(default=None, max_length=2000)
    testIds: list[str] | None = Field(default=None, max_length=MAX_TESTS_PER_RUN)
    groups: list[str] | None = Field(default=None, max_length=30)
    screens: list[Literal["desktop", "tablet", "phone", "firefox", "edge", "safari"]] | None = \
        Field(default=None, max_length=6)
    testAccountId: str | None = None
    steering: str | None = Field(default=None, max_length=2000)


@router.post("/forge/suites/run")
async def run_suite(body: RunIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .runs import load_run
    try:
        run_id = await start_suite_run(
            ctx.installation_id, body.suiteId, triggered_by=ctx.account_id,
            target_url=body.targetUrl, test_ids=body.testIds, groups=body.groups,
            screens=body.screens, test_account_id=body.testAccountId, steering=body.steering)
    except CannotRun as err:
        raise HTTPException(400, {"error": str(err)}) from err
    async with db.pool.connection() as conn:
        return {"run": await load_run(conn, run_id, ctx.installation_id)}


class SourceSearch(BaseModel):
    query: str = Field(default="", max_length=200)


@router.post("/forge/suites/sources/search")
async def search_sources(body: SourceSearch, ctx: Annotated[ForgeContext, Depends(forge_context)],
                         tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Confluence pages and Jira work items to pick as a suite's documents."""
    from .confluence import Confluence
    from .jira import JiraClient
    out: dict = {"pages": [], "issues": []}
    q = body.query.strip()
    try:
        cf = await Confluence.for_installation(ctx.installation_id)
        out["pages"] = (await cf.search_pages(q, limit=8)) if q else []
    except Exception:  # noqa: BLE001  (Confluence is optional)
        out["pagesUnavailable"] = True
    try:
        jira = JiraClient(ctx.cloud_id, tokens.user or tokens.system)
        if re.match(r"^[A-Za-z][A-Za-z0-9]+-\d+$", q):
            jql = f'key = "{q.upper()}"'
        elif q:
            safe = q.replace('"', " ")
            jql = f'text ~ "{safe}*" order by updated desc'
        else:
            jql = "issuetype = Epic order by updated desc"
        found = await jira.search(jql, fields="summary,issuetype", limit=8)
        out["issues"] = [{"key": i["key"], "summary": (i.get("fields") or {}).get("summary"),
                          "type": ((i.get("fields") or {}).get("issuetype") or {}).get("name")}
                         for i in found]
    except Exception:  # noqa: BLE001
        log.info("issue search", exc_info=True)
    return out


class FromPage(BaseModel):
    pageId: str = Field(max_length=40)


@router.post("/forge/confluence/suite-options")
async def suite_from_page_options(body: FromPage,
                                  ctx: Annotated[ForgeContext, Depends(forge_context)],
                                  tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """What the "Create a test suite from this page" dialog needs: the page, the default
    address, test accounts, suites already made from this page."""
    from .accounts import list_accounts
    from .confluence import Confluence
    from .confluence_routes import _remember
    await _remember(ctx, tokens)
    title = None
    try:
        cf = await Confluence.for_installation(ctx.installation_id)
        page = await cf.page(body.pageId, body=False)
        title = page["title"] if page else None
    except Exception:  # noqa: BLE001
        pass
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select check_address, site_url from installations where installation_id = %s",
            (ctx.installation_id,))).fetchone()
        made = await _rows(conn, """select id, name from test_suites where installation_id = %s
                                    and sources @> %s::jsonb order by created_at desc limit 5""",
                           (ctx.installation_id, json.dumps([{"kind": "confluence",
                                                               "id": body.pageId}])))
    return {"title": title, "address": row[0] if row else None,
            "accounts": [{"id": a["id"], "label": a["label"], "isDefault": a["isDefault"]}
                         for a in await list_accounts(ctx.installation_id)],
            "suites": [{"id": str(m["id"]), "name": m["name"]} for m in made],
            "jiraUrl": hub_url(row[1] if row else None)}


def hub_url(site: str | None) -> str | None:
    """The TestNinja page in Jira (suites live there)."""
    import os
    app, env = os.environ.get("TESTNINJA_APP_ID"), os.environ.get("TESTNINJA_ENV_ID")
    if not site or not app or not env:
        return None
    return f"{site.rstrip('/')}/jira/apps/{app}/{env}"



# ---------------------------------------------------------------- for agents (Rovo, MCP, chat)

PAGE_LINK = re.compile(r"/wiki/(?:spaces/[^/]+/pages|pages)/(?:edit-v2/)?(\d+)")
ISSUE_KEY = re.compile(r"\b([A-Z][A-Z0-9]{1,9}-\d+)\b")


def sources_from_text(text: str) -> list[dict]:
    """Documents named in a sentence: Confluence page links, work item keys, other links (an
    OpenAPI or Swagger description when the address says so)."""
    out: list[dict] = []
    for url in re.findall(r"https?://[^\s,;)>\]]+", text or ""):
        m = PAGE_LINK.search(url)
        if m:
            out.append({"kind": "confluence", "id": m.group(1), "title": url})
        elif re.search(r"openapi|swagger|api-docs|\.ya?ml$|openapi\.json", url, re.I):
            out.append({"kind": "openapi", "url": url, "title": url})
        else:
            out.append({"kind": "link", "url": url, "title": url})
    stripped = re.sub(r"https?://\S+", " ", text or "")
    for key in dict.fromkeys(ISSUE_KEY.findall(stripped)):
        out.append({"kind": "jira", "key": key, "title": key})
    return out[:20]


async def find_suite(installation_id: str, ref: str) -> dict | None:
    """A suite by id or by (part of) its name."""
    ref = (ref or "").strip()
    async with db.pool.connection() as conn:
        if re.match(r"^[0-9a-f-]{36}$", ref):
            row = await load_suite(conn, installation_id, ref)
            if row:
                return row
        rows = await _rows(conn, """select * from test_suites where installation_id = %s
                                    and lower(name) like %s order by
                                    (lower(name) = %s) desc, updated_at desc limit 1""",
                           (installation_id, f"%{ref.lower()}%", ref.lower()))
    return rows[0] if rows else None


async def create_for_agent(installation_id: str, *, name: str, address: str, documents: str,
                           goal: str | None, account_id: str | None, project: str | None = None,
                           kinds: list[str] | None = None) -> dict:
    """Create a suite from an agent's request and start exploring. Sign-in uses the site's
    default test account; passwords never pass through chat."""
    if not URL.match((address or "").strip()):
        raise CannotRun("Give the address of the app to explore, such as your staging site.")
    sources = sources_from_text(documents or "")
    async with db.pool.connection() as conn:
        from .accounts import default_account_id
        account = await default_account_id(conn, installation_id)
        row = await (await conn.execute(
            """insert into test_suites (installation_id, name, project_key, goal, target_url,
                                        test_account_id, kinds, sources, created_by)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
            (installation_id, name.strip()[:120] or "New suite", project, goal,
             address.strip(), account, kinds or (["web", "api"] if any(
                 s["kind"] == "openapi" for s in sources) else ["web"]),
             json.dumps(sources), account_id))).fetchone()
    suite_id = str(row[0])
    run_id = await start_explore(installation_id, suite_id, triggered_by=account_id)
    return {"suiteId": suite_id, "runId": run_id, "sources": sources, "signedIn": bool(account)}


MARK = {"passed": "✅", "overridden": "✅", "failed": "❌", "could_not_verify": "⚠️",
        "not_tested": "➖", "pending": "⏳"}
WORD = {"passed": "passed", "overridden": "accepted by a reviewer", "failed": "failed",
        "could_not_verify": "could not verify", "not_tested": "not tested",
        "pending": "not reached"}


def _ago(when: datetime | None) -> str:
    if not when:
        return ""
    s = int((datetime.now(UTC) - when).total_seconds())
    return ("just now" if s < 60 else f"{s // 60} min ago" if s < 3600
            else f"{s // 3600} h ago" if s < 86400 else f"{s // 86400} days ago")


def _took(a: datetime | None, b: datetime | None) -> str:
    if not a or not b:
        return ""
    s = int((b - a).total_seconds())
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


async def results_text(installation_id: str, suite: dict) -> tuple[str, dict]:
    """The suite's latest run in words (for Rovo and other agents), and as data: the verdict,
    where and when it ran, every test with its result, why the ones that did not pass did not,
    and where to watch it."""
    from .media import has_recording, watch_url
    from .runs import load_run
    async with db.pool.connection() as conn:
        tests = await tests_of(conn, str(suite["id"]), ("active", "proposed"))
        run = await load_run(conn, str(suite["last_run_id"]), installation_id,
                             with_links=False) if suite["last_run_id"] else None
        site = (await (await conn.execute(
            "select site_url from installations where installation_id = %s",
            (installation_id,))).fetchone() or [None])[0]
    kept = [t for t in tests if t["status"] == "active"]
    proposed = len(tests) - len(kept)
    hub = hub_url(site)
    head = f"Test suite \"{suite['name']}\": {len(kept)} kept tests" + (
        f", {proposed} proposed and waiting for review" if proposed else "") + "."
    base = {"suite": suite["name"], "kept": len(kept), "proposed": proposed, "url": hub or ""}
    if not run:
        return head + " It has not run yet.", {**base, "run": None}
    c = run["counts"]
    passed = c["passed"] + c["overridden"]
    total = len(run["results"])
    when = datetime.fromisoformat(run["finishedAt"]) if run.get("finishedAt") else None
    start = datetime.fromisoformat(run["startedAt"]) if run.get("startedAt") else None
    active = run["state"] in ("queued", "running")
    verdict = ("Running now" if active else "Did not finish" if run["state"] != "finished"
               else "Failed" if c["failed"] else "Not fully verified" if c["could_not_verify"]
               else "Passed")
    where = run.get("previewUrl") or suite.get("target_url") or ""
    lines = [head,
             f"Latest run: {verdict}. {passed} of {total} tests passed"
             + (f", {c['failed']} failed" if c["failed"] else "")
             + (f", {c['could_not_verify']} could not be verified" if c["could_not_verify"] else "")
             + "." + (f" Ran on {where}" if where else "")
             + (f", finished {_ago(when)}" if when else ", started " + _ago(start) if start else "")
             + (f", took {_took(start, when)}" if when and start else "") + "."]
    items = []
    lines.append("Tests:")
    for r in run["results"]:
        name = r.get("title") or r["criterion"].splitlines()[0]
        why = (r.get("blocker") if r["status"] == "could_not_verify" else
               r.get("observed") if r["status"] == "failed" else None) or ""
        line = f"- {MARK.get(r['status'], '')} {name}: {WORD.get(r['status'], r['status'])}"
        if why:
            line += f". Seen: {why[:300]}"
        if r["status"] == "failed" and r.get("expected"):
            line += f" Expected: {r['expected'][:200]}"
        lines.append(line)
        items.append({"name": name, "status": r["status"], "why": why[:300]})
    watch = watch_url(str(run["id"])) if has_recording(run) and not active else None
    if watch:
        lines.append(f"Recording of the run: {watch}")
    if hub:
        lines.append(f"The suite on the TestNinja page: {hub}/suites")
    return "\n".join(lines), {**base, "run": {
        "id": run["id"], "state": run["state"], "summary": run["summary"], "counts": c,
        "verdict": verdict, "address": where, "tests": items, "watchUrl": watch or "",
        "finishedAt": run.get("finishedAt"), "took": _took(start, when)}}


# ---------------------------------------------------------------- Rovo actions

from fastapi import Request  # noqa: E402


def _inputs(payload: dict) -> dict:
    from .bulk import automation_inputs
    return automation_inputs(payload)


@router.post("/forge/rovo/suite-create")
async def rovo_create(request: Request, ctx: Annotated[ForgeContext, Depends(forge_context)]
                      ) -> dict:
    """Rovo action: create a test suite from documents and start exploring."""
    i = _inputs(await request.json())
    try:
        made = await create_for_agent(
            ctx.installation_id, name=str(i.get("name") or "New suite"),
            address=str(i.get("address") or ""), documents=str(i.get("documents") or ""),
            goal=str(i.get("goal") or "") or None, account_id=ctx.account_id)
    except CannotRun as err:
        return {"message": str(err), "suiteId": ""}
    async with db.pool.connection() as conn:
        site = (await (await conn.execute("select site_url from installations where "
                                          "installation_id = %s", (ctx.installation_id,))
                       ).fetchone() or [None])[0]
    return {"message": (f"Created the test suite and started exploring {i.get('address')} "
                        f"with {len(made['sources'])} documents. Proposed tests appear for "
                        "review on the TestNinja page in Jira in about ten minutes."),
            "suiteId": made["suiteId"], "url": hub_url(site) or ""}


@router.post("/forge/rovo/suite-run")
async def rovo_run(request: Request, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Rovo action: run a test suite."""
    i = _inputs(await request.json())
    suite = await find_suite(ctx.installation_id, str(i.get("suite") or ""))
    if not suite:
        return {"message": f"No test suite called \"{i.get('suite')}\".", "runId": ""}
    # Agents pass words such as "staging" when the person names no address: a suite's own
    # address is its staging site, so anything that is not an address means "the suite's own".
    asked = str(i.get("address") or "").strip()
    address = asked if URL.match(asked) else None
    try:
        run_id = await start_suite_run(ctx.installation_id, str(suite["id"]),
                                       triggered_by=ctx.account_id, trigger="agent",
                                       target_url=address)
    except CannotRun as err:
        return {"message": str(err), "runId": ""}
    where = address or suite["target_url"]
    async with db.pool.connection() as conn:
        kept = await tests_of(conn, str(suite["id"]), ("active",))
    from .live import live_url
    names = "\n".join(f"- {t['title']}" for t in kept[:12])
    more = f"\n- and {len(kept) - 12} more" if len(kept) > 12 else ""
    minutes = max(2, min(15, len(kept) + 1))
    return {"message": (f"Started the test suite \"{suite['name']}\" on {where}: "
                        f"{len(kept)} tests, in a real browser, recorded.\n"
                        f"Tests:\n{names}{more}\n"
                        f"Watch it live: {live_url(run_id)}\n"
                        f"It usually takes about {minutes} minutes. Ask how it went after that."),
            "runId": run_id, "liveUrl": live_url(run_id)}


@router.post("/forge/rovo/suite-results")
async def rovo_results(request: Request, ctx: Annotated[ForgeContext, Depends(forge_context)]
                       ) -> dict:
    """Rovo action: a suite's latest results, or every suite."""
    i = _inputs(await request.json())
    if not str(i.get("suite") or "").strip():
        found = await suites_for(ctx.installation_id)
        return {"message": "\n".join(f"- {x['name']}: {x['counts']['active']} tests kept, "
                                     f"{x['counts']['failed']} failing" for x in found)
                or "No test suites yet."}
    suite = await find_suite(ctx.installation_id, str(i.get("suite")))
    if not suite:
        return {"message": f"No test suite called \"{i.get('suite')}\"."}
    return {"message": (await results_text(ctx.installation_id, suite))[0]}


# ---------------------------------------------------------------- Jira Automation

@router.post("/forge/automation/suite-run")
async def automation_suite_run(request: Request,
                               ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Automation action: run a test suite, e.g. every night or when a version is released."""
    from .bulk import automation_error
    from .runs import upsert_installation
    from .screens import from_text
    i = _inputs(await request.json())
    ref = str(i.get("suite") or "").strip()
    if not ref:
        return automation_error("Run a TestNinja test suite needs the suite's name.")
    await upsert_installation(ctx)
    suite = await find_suite(ctx.installation_id, ref)
    if not suite:
        return automation_error(f"TestNinja has no test suite called {ref}.")
    async with db.pool.connection() as conn:
        busy = await (await conn.execute(
            """select id from runs where suite_id = %s and purpose = 'suite'
               and state in ('queued', 'running') limit 1""", (suite["id"],))).fetchone()
    groups = [g.strip() for g in re.split(r"[,;\n]", str(i.get("groups") or "")) if g.strip()]
    # "When it finishes, post to release": TestNinja writes the result onto the release itself
    # once the run is over, so the rule needs no delay and no second step.
    release = str(i.get("release") or "").strip()
    if release and not re.fullmatch(r"\d+", release):
        return automation_error("Give the release as its id, such as {{version.id}}.")
    try:
        run_id = await start_suite_run(
            ctx.installation_id, str(suite["id"]), triggered_by=ctx.account_id,
            trigger="automation", target_url=str(i.get("address") or "").strip() or None,
            groups=groups or None, screens=from_text(str(i.get("screens") or "")) or None,
            report_to={"release": release} if release else None)
    except CannotRun as err:
        return automation_error(f"TestNinja could not run {suite['name']}: {err}")
    return {"runId": run_id, "started": not busy,
            "message": ("Already running " if busy else "Running ") + f"the test suite "
                       f"{suite['name']}" + (" and will post the result to the release when it "
                                             "finishes" if release else "")}


@router.post("/forge/automation/suite-result")
async def automation_suite_result(request: Request,
                                  ctx: Annotated[ForgeContext, Depends(forge_context)],
                                  tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Automation action: a suite's latest run, for later steps of the rule. With a release
    (`release`, such as {{version.id}}), a finished run is also written onto that release's
    description, so the release page says how the suite went (Automation has no step that edits
    a release)."""
    from .bulk import automation_error
    i = _inputs(await request.json())
    ref = str(i.get("suite") or "").strip()
    suite = await find_suite(ctx.installation_id, ref) if ref else None
    if not suite:
        return automation_error(f"TestNinja has no test suite called {ref or '(empty)'}.")
    _text, data = await results_text(ctx.installation_id, suite)
    run = data.get("run") or {}
    c = run.get("counts") or {}
    failed = c.get("failed", 0)
    unsure = c.get("could_not_verify", 0)
    state = run.get("state")
    status = ("Not run" if not run else "Running" if state in ("queued", "running")
              else "Failed" if failed else "Not verified" if unsure
              else "Passed" if state == "finished" else "Did not finish")
    out = {"status": status, "passed": c.get("passed", 0) + c.get("overridden", 0),
           "failed": failed, "notVerified": unsure, "total": sum(c.values()) if c else 0,
           "summary": run.get("summary") or "The suite has not run yet.",
           "runId": run.get("id") or "", "suite": suite["name"]}
    extra = {"address": run.get("address") or "", "tests": run.get("tests") or [],
             "watchUrl": run.get("watchUrl") or "", "url": data.get("url") or ""}
    release = str(i.get("release") or "").strip()
    if release and status not in ("Not run", "Running"):
        try:
            await write_release(ctx.cloud_id, tokens.system or tokens.user, release,
                                {**out, **extra})
        except Exception as err:  # noqa: BLE001  (the result still goes to the rule)
            log.warning("posting suite result to release %s: %s", release, err)
            return automation_error(f"TestNinja read {suite['name']} but could not write to the "
                                    f"release: {err}")
    return out


def release_line(out: dict, when: datetime | None = None) -> str:
    """The release description's TestNinja part: the verdict, the counts, where it ran, which
    tests did not pass, when, and where to see it. A release description is plain text, so it
    is one readable line."""
    when = when or datetime.now(UTC)
    parts = [f"{out['passed']} of {out['total']} passed"]
    if out["failed"]:
        parts.append(f"{out['failed']} failed")
    if out["notVerified"]:
        parts.append(f"{out['notVerified']} not verified")
    word = {"Passed": "✅ Passed", "Failed": "❌ Failed", "Not verified": "⚠️ Needs a look",
            "Did not finish": "⚠️ Did not finish"}.get(out.get("status"), out.get("status") or "")
    line = f"TestNinja · {out['suite']}: {word + ', ' if word else ''}{', '.join(parts)}"
    address = (out.get("address") or "").replace("https://", "").rstrip("/")
    if address:
        line += f" on {address}"
    line += f" ({when.strftime('%-d %b %Y, %H:%M')} UTC)."
    bad = [t["name"] for t in out.get("tests") or [] if t["status"] in ("failed",
                                                                        "could_not_verify")]
    if bad:
        line += " Not passing: " + "; ".join(bad[:4]) + (f" and {len(bad) - 4} more" if
                                                         len(bad) > 4 else "") + "."
    if out.get("watchUrl"):
        line += f" Recording: {out['watchUrl']}"
    return line


async def write_release(cloud_id: str, token: str, release: str, out: dict) -> None:
    """Write the suite's result onto a release (fix version): its description keeps the team's
    own text and gets TestNinja's line in place of an earlier one, and the release's Related
    work gets a link to the run (replacing an earlier TestNinja link for the same suite)."""
    from .jira import JiraClient
    import httpx
    if not re.fullmatch(r"\d+", release):
        raise CannotRun("Give the release as its id, such as {{version.id}}.")
    jira = JiraClient(cloud_id, token)
    version = await jira.get(f"/rest/api/3/version/{release}")
    own = [ln for ln in (version.get("description") or "").split(" | ")
           if ln.strip() and not ln.startswith("TestNinja · ")]
    text = " | ".join(own + [release_line(out)])[:16000]
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.put(f"{jira.base}/rest/api/3/version/{release}", headers=jira.headers,
                           json={"description": text})
        if r.status_code >= 400:
            raise CannotRun(f"Jira answered {r.status_code}: {r.text[:200]}")
        link = out.get("watchUrl") or out.get("url")
        if not link:
            return
        word = {"Passed": "passed", "Failed": "failed", "Not verified": "needs a look"}.get(
            out.get("status"), (out.get("status") or "").lower())
        title = f"TestNinja · {out['suite']}: {word}, {out['passed']} of {out['total']}"[:255]
        try:
            got = await http.get(f"{jira.base}/rest/api/3/version/{release}/relatedwork",
                                 headers=jira.headers)
            for item in (got.json() if got.status_code < 300 else []) or []:
                if str(item.get("title") or "").startswith(f"TestNinja · {out['suite']}:"):
                    await http.delete(f"{jira.base}/rest/api/3/version/{release}/relatedwork/"
                                      f"{item['relatedWorkId']}", headers=jira.headers)
            for category in ("Testing", "Other"):
                w = await http.post(f"{jira.base}/rest/api/3/version/{release}/relatedwork",
                                    headers=jira.headers,
                                    json={"category": category, "title": title, "url": link})
                if w.status_code < 300:
                    break
            else:
                log.info("related work on release %s: %s %s", release, w.status_code,
                         w.text[:200])
        except httpx.HTTPError as err:  # the description is written; the link is extra
            log.info("related work on release %s: %s", release, err)


async def release_follow_up(installation_id: str, suite_id: str, release: str) -> None:
    """A suite run started by an Automation rule with "When it finishes, post to release" has
    finished: write the result onto the release with the app's own token."""
    from .reports import site
    cloud_id, token, _ = await site(installation_id)
    if not cloud_id or not token:
        return
    async with db.pool.connection() as conn:
        suite = await load_suite(conn, installation_id, suite_id)
    if not suite:
        return
    _text, data = await results_text(installation_id, suite)
    run = data.get("run") or {}
    c = run.get("counts") or {}
    out = {"status": {"Passed": "Passed", "Failed": "Failed", "Not fully verified": "Not verified"
                      }.get(run.get("verdict"), "Did not finish"),
           "passed": c.get("passed", 0) + c.get("overridden", 0), "failed": c.get("failed", 0),
           "notVerified": c.get("could_not_verify", 0), "total": sum(c.values()) if c else 0,
           "suite": suite["name"], "address": run.get("address") or "",
           "tests": run.get("tests") or [], "watchUrl": run.get("watchUrl") or "",
           "url": data.get("url") or ""}
    await write_release(cloud_id, token, release, out)
