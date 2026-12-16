"""Phase 5 and Confluence: the logic that needs no network.

Work item status and the Done gate, several approvals per commit, bug and fix-prompt text,
share and export files, report page sections (people's sections kept, notes added once),
reading work item keys and page text out of Confluence pages.
"""

import asyncio
import csv
import io
import json
from datetime import UTC, datetime

from testninja_backend import (confluence, confluence_routes, devpanel, feedback, guidance,
                               pullrequests, report_pages, sharing, workitems)


# ---------------------------------------------------------------- work item status and gate

def test_result_status():
    run = {"state": "finished"}
    assert workitems.result_status(None, []) == "Not tested"
    assert workitems.result_status({"state": "running"}, []) == "Testing"
    assert workitems.result_status(run, [{"status": "passed"}, {"status": "failed"}]) == "Failed"
    assert workitems.result_status(run, [{"status": "passed"},
                                         {"status": "could_not_verify"}]) == "Not verified"
    assert workitems.result_status(run, [{"status": "overridden"}]) == "Passed"
    assert workitems.result_status(run, [{"status": "not_tested"}]) == "Not tested"
    assert workitems.result_status({"state": "error"}, []) == "Not verified"


def test_approval_and_gate():
    assert workitems.approval_status([]) == ("No pull request", None)
    merged = [{"state": "merged", "status": "merged", "passes": True, "number": 1}]
    assert workitems.approval_status(merged)[0] == "Merged"
    waiting = {"state": "open", "status": "Awaiting approval", "passes": False, "number": 4,
               "repo": "acme/app"}
    approval, blocking = workitems.approval_status([waiting])
    assert approval == "Awaiting approval" and blocking is waiting
    changes = {**waiting, "status": "Changes requested on commit abc1234"}
    assert workitems.approval_status([waiting, changes])[0] == "Changes requested"
    ok = {**waiting, "status": "Approved for commit abc1234", "passes": True}
    assert workitems.approval_status([ok]) == ("Approved", None)

    gate, why = workitems.gate("Passed", "Awaiting approval", waiting, 0)
    assert gate == "block" and "#4 in acme/app" in why
    assert workitems.gate("Failed", "No pull request", None, 2)[1].startswith(
        "TestNinja: 2 criteria failed")
    assert workitems.gate("Not tested", "No pull request", None, 0) == ("pass", None)
    assert workitems.gate("Passed", "Approved", None, 0) == ("pass", None)


def test_merge_status_with_several_approvals():
    pr = {"head_commit": "abc1234def", "preview_url": "https://p", "draft": False}
    run = {"state": "finished"}
    one = [{"account_id": "a", "decision": "approved"}]
    assert pullrequests.merge_status(pr, run, None, one, 2) == (
        "1 of 2 approvals for commit abc1234", False)
    assert pullrequests.merge_status(pr, run, one[0], one * 2, 2)[1] is True
    assert pullrequests.merge_status(pr, run, None, [], 1) == ("Awaiting approval", False)


def test_build_state():
    c = {"passed": 2, "failed": 0, "could_not_verify": 0, "overridden": 0, "not_tested": 0,
         "pending": 0}
    assert devpanel.build_state("finished", c) == "successful"
    assert devpanel.build_state("finished", {**c, "failed": 1}) == "failed"
    assert devpanel.build_state("running", c) == "in_progress"
    assert devpanel.build_state("finished", {**c, "passed": 0}) == "unknown"


# ---------------------------------------------------------------- bugs and fix prompts

CRIT = {"issue_key": "KAN-3", "preview_url": "https://preview.example.com",
        "commit_sha": "abc1234def", "pull_request": "7", "screen": "phone",
        "viewport": "desktop", "criterion": "Search ignores **letter case**",
        "steps": ["Type `MILK` in the search box"], "expected": "\"Buy milk\" is listed",
        "observed": "Nothing is listed", "console_errors": [{"text": "TypeError: x"}],
        "site_url": "https://acme.atlassian.net/"}


def test_bug_text():
    assert feedback.bug_summary(CRIT) == "Fails on a phone: Search ignores letter case"
    adf = feedback.bug_adf(CRIT)
    text = json.dumps(adf)
    assert "Steps to reproduce" in text and "Type MILK in the search box" in text
    assert "https://acme.atlassian.net/browse/KAN-3" in text
    assert "TypeError: x" in text
    assert feedback.keywords("Search ignores the letter case of a task title") == [
        "search", "ignores", "letter", "case", "task", "title"]


def test_fix_prompt():
    run = {"issue_key": "KAN-3", "repository": "acme/app", "commit_sha": "abc1234def",
           "ticket_summary": "Search", "preview_url": "https://p", "site_url": "https://s",
           "console_errors": [], "failed_requests": [{"method": "GET", "url": "/api/x",
                                                      "status": 500}]}
    items = [{**CRIT, "status": "failed"}]
    text = feedback.fix_prompt(run, items, {"source_branch": "kan-3-search"})
    assert text.startswith("Fix this failing acceptance check in `acme/app` on branch "
                           "`kan-3-search` (tested at commit `abc1234`).")
    assert "## Failed (on a phone screen): Search ignores letter case" in text
    assert "1. Type MILK in the search box" in text
    assert "GET /api/x → 500" in text


# ---------------------------------------------------------------- sharing and exports

RUN = {"issue_key": "KAN-3", "ticket_summary": "Search", "commit_sha": "abc1234def",
       "preview_url": "https://p", "state": "finished", "summary": "1 of 2 criteria passed.",
       "created_at": datetime(2026, 12, 16, tzinfo=UTC), "finished_at": None,
       "repository": "acme/app", "pull_request": "7", "screens": ["desktop"],
       "viewport": "desktop", "preset_name": None, "site_url": "https://s",
       "recording_path": None, "console_errors": [],
       "results": [{"position": 1, "criterion": "Typing filters", "status": "passed",
                    "expected": None, "observed": "Filtered", "blocker": None, "screen": None,
                    "steps": None, "screenshot_path": None, "started_at_s": 1.0,
                    "override_reason": None},
                   {"position": 2, "criterion": "Case — ignored", "status": "failed",
                    "expected": "“Buy milk” shows", "observed": "- nothing\n- `0` items",
                    "blocker": None, "screen": None, "steps": ["Type `MILK`"],
                    "screenshot_path": None, "started_at_s": 5.0, "override_reason": None}]}


def test_share_page_and_csv():
    page = sharing.render_page(RUN, "https://video", {}, pdf="https://pdf")
    assert "KAN-3: Search" in page and "<details class=row open>" in page
    assert "<li>nothing</li>" in page and "<code>0</code>" in page
    assert "Download PDF" in page and 'data-at="5.0"' in page
    rows = list(csv.reader(io.StringIO(sharing.to_csv(RUN))))
    assert rows[0][:4] == ["Work item", "Criterion number", "Criterion", "Result"]
    assert rows[2][3] == "Failed" and rows[2][8] == "Type MILK"


def test_pdf_export():
    data = asyncio.run(sharing.to_pdf(RUN))
    assert data[:4] == b"%PDF" and len(data) > 1000


def test_export_link_is_signed(monkeypatch):
    monkeypatch.setenv("TESTNINJA_RUNNER_SECRET", "test-secret")
    sharing._key.cache_clear()
    monkeypatch.setattr(sharing, "public_url", lambda: "https://backend")
    url = sharing.export_url("run-1", "csv")
    assert url.startswith("https://backend/export/run-1.csv?e=")
    until = int(url.split("e=")[1].split("&")[0])
    assert sharing._sign(f"run-1.csv.{until}") == url.split("k=")[1]


# ---------------------------------------------------------------- Confluence pages

def test_adf_text_and_sections():
    doc = {"type": "doc", "content": [
        report_pages.p(report_pages.t("Intro")),
        report_pages.h("Testing notes"),
        report_pages.bullets([[report_pages.t("Archive is in the menu")]]),
        report_pages.h("Known issues"),
        report_pages.p(report_pages.t("Dates show in UTC"))]}
    text = confluence.adf_text(doc)
    assert "## Testing notes" in text and "- Archive is in the menu" in text
    names = [name for name, _ in confluence.sections(doc)]
    assert names == [None, "Testing notes", "Known issues"]


def test_report_merge_keeps_people_and_adds_notes_once():
    owned = {name: [report_pages.p(report_pages.t(f"{name} by TestNinja"))]
             for name in report_pages.OWNED}
    first, added = report_pages.merge(None, owned, ["Archive is under the list menu"], "run 1")
    assert added == 1
    names = [n for n, _ in confluence.sections(first)]
    assert names == [None, "Summary", "Results", "Failures", "Sign-off", "Testing notes",
                     "Known issues"]
    # A person adds a section and edits the known issues; TestNinja's sections change.
    first["content"].append(report_pages.h("Questions for product"))
    first["content"].append(report_pages.p(report_pages.t("Should archived tasks count?")))
    owned2 = {**owned, "Summary": [report_pages.p(report_pages.t("New summary"))]}
    second, added = report_pages.merge(first, owned2, ["archive is under the list menu.",
                                                       "Sign in takes 5 seconds"], "run 2")
    assert added == 1                                  # the repeated note is not added again
    text = confluence.adf_text(second)
    assert "New summary" in text and "Summary by TestNinja" not in text
    assert "Should archived tasks count?" in text and "Sign in takes 5 seconds" in text
    assert text.count("Archive is under the list menu") == 1


def test_keys_on_a_page():
    doc = {"type": "doc", "content": [
        {"type": "paragraph", "content": [
            {"type": "inlineCard", "attrs": {"url": "https://acme.atlassian.net/browse/KAN-12"}},
            {"type": "text", "text": "see", "marks": [{"type": "link", "attrs": {
                "href": "https://acme.atlassian.net/browse/KAN-14?focused=1"}}]}]},
        {"type": "extension", "attrs": {"extensionKey": "jira", "parameters": {
            "macroParams": {"key": {"value": "WEB-3"}}}}}]}
    assert confluence_routes.keys_in(doc) == ["KAN-12", "KAN-14", "WEB-3"]


def test_page_ids_from_links():
    assert guidance.page_id_from(
        "https://acme.atlassian.net/wiki/spaces/ENG/pages/98305/Archive+spec") == "98305"
    assert guidance.page_id_from(
        "https://acme.atlassian.net/wiki/pages/viewpage.action?pageId=42") == "42"
    assert guidance.page_id_from("https://example.com") is None
