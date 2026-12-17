"""The coverage map: screens, the rules for covered, gaps and their order."""

from datetime import UTC, datetime, timedelta

from testninja_backend.comment import coverage_lines
from testninja_backend.coverage import (
    app_label, area_pages, compute, gap_lines, judge, merge_controls, merge_pages, page_adf,
    screen_path, steering_text, task_adf,
)

NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)
SINCE = NOW - timedelta(days=30)
TODAY = "2026-12-17"


def test_screen_paths():
    assert screen_path("https://app.test/tasks/123?x=1") == "/tasks/:id"
    assert screen_path("https://app.test/orders/3f2b8c1e-1a2b-4c3d-9e8f-0a1b2c3d4e5f/edit") \
        == "/orders/:id/edit"
    assert screen_path("https://app.test/") == "/"
    assert screen_path("https://app.test/#/settings/team") == "#/settings/team"
    assert screen_path("https://app.test/docs/guide.pdf") is None
    assert screen_path("https://app.test/logout") is None
    assert screen_path("/projects/[id]/settings") == "/projects/:id/settings"
    assert screen_path("mailto:a@b.c") is None


def test_app_label():
    assert app_label("bitbucket:acme/ninja-tasks") == ("ninja-tasks", "bitbucket")
    assert app_label("web:staging.acme.app") == ("staging.acme.app", "web")


def test_rules():
    assert judge("action", {"click"})["state"] == "covered"
    field = judge("field", {"filled"})
    assert field["state"] == "partial" and field["missing"] == ["Never sent empty"]
    assert judge("field", {"filled", "empty"})["state"] == "covered"
    assert judge("toggle", {"on"})["missing"] == ["Never turned off"]
    one = judge("choice", {"pick:Newest"})
    assert one["state"] == "partial" and one["missing"] == ["Only “Newest” picked"]
    assert judge("choice", {"pick:Newest", "pick:Oldest"})["state"] == "covered"
    assert judge("upload", set())["measured"] is False
    assert judge("action", {"hover"})["state"] == "none"


def test_row_controls_fold_single_ones():
    old = {"button|delete buy milk": {"role": "button", "name": "Delete Buy milk",
                                      "kind": "action", "first": "2026-12-01", "seen": "2026-12-01"}}
    new = {"button|delete …": {"role": "button", "name": "Delete …", "kind": "action", "row": True}}
    out, folded = merge_controls(old, new, TODAY)
    assert list(out) == ["button|delete …"]
    assert out["button|delete …"]["first"] == "2026-12-01"
    assert folded == {"button|delete buy milk": "button|delete …"}


def test_merge_pages_per_screen():
    pages = [
        {"url": "https://app.test/tasks/1", "heading": "Task", "browser": "chrome",
         "controls": {"button|save": {"role": "button", "name": "Save", "kind": "action"}},
         "used": {"button|save": {"i": ["click"], "p": [1]}},
         "links": ["https://app.test/tasks/2", "https://app.test/settings", "https://x.test/a"],
         "reached": [1], "checks": [1]},
        {"url": "https://app.test/tasks/2", "browser": "firefox",
         "controls": {"textbox|title": {"role": "textbox", "name": "Title", "kind": "field"}},
         "used": {"textbox|title": {"i": ["filled"], "p": [2]}}, "reached": [2], "checks": []},
        {"url": "https://login.other.test/", "controls": {"button|x": {}}},
    ]
    screens = merge_pages(pages, "app.test")
    assert list(screens) == ["/tasks/:id"]
    s = screens["/tasks/:id"]
    assert set(s["controls"]) == {"button|save", "textbox|title"}
    assert s["links"] == ["/settings"]
    assert s["reached"] == {1, 2} and s["checks"] == {1}
    assert s["browsers"] == {"chrome", "firefox"}


def _screen(path, controls, links=(), title=None, found_by="test"):
    return {"path": path, "title": title, "example_url": f"https://app.test{path}",
            "controls": {k: {**c, "first": "2026-12-01", "seen": TODAY} for k, c in controls.items()},
            "links": list(links), "found_by": found_by, "last_seen_at": NOW}


SCREENS = [
    _screen("/", {"link|settings": {"role": "link", "name": "Settings", "kind": "action"},
                  "textbox|new task": {"role": "textbox", "name": "New task", "kind": "field"},
                  "button|add": {"role": "button", "name": "Add", "kind": "action"},
                  "checkbox|done": {"role": "checkbox", "name": "Done", "kind": "toggle"}},
            links=["/settings", "/help"], title="Tasks"),
    _screen("/settings", {"button|delete account": {"role": "button", "name": "Delete account",
                                                    "kind": "action"},
                          "link|docs": {"role": "link", "name": "Docs", "kind": "external"}},
            title="Settings"),
    _screen("/settings/team", {"button|invite": {"role": "button", "name": "Invite",
                                                 "kind": "action"}},
            title="Team", found_by="explore"),
]
VISITS = [
    {"run_id": "r1", "path": "/", "created_at": NOW - timedelta(days=1), "browsers": ["chrome"],
     "used": {"textbox|new task": {"i": ["filled"], "p": [1]}, "button|add": {"i": ["click"], "p": [1]},
              "checkbox|done": {"i": ["on"], "p": [2]}},
     "reached": [1, 2], "checks": [1, 2], "test_ids": {1: "c:KAN-2:a", 2: "c:KAN-2:b"}},
    {"run_id": "r1", "path": "/settings", "created_at": NOW - timedelta(days=1), "used": {},
     "reached": [2], "checks": [], "test_ids": {1: "c:KAN-2:a", 2: "c:KAN-2:b"}},
]
TESTS = {"c:KAN-2:a": {"kind": "criterion", "title": "Add a task", "key": "KAN-2", "status": "passed"},
         "c:KAN-2:b": {"kind": "criterion", "title": "Complete it", "key": "KAN-2", "status": "failed"}}


def test_the_map():
    m = compute(SCREENS, VISITS, SINCE, tests=TESTS, bugs={"/settings": ["KAN-9"]},
                failed={"/": 1}, changes={"/settings": 2})
    by = {s["path"]: s for s in m["screens"]}
    home = by["/"]
    # Settings link: not clicked (0/1); New task: filled only (1/2); Add: clicked (1/1);
    # Done: on only (1/2) -> 3 of 6.
    assert (home["done"], home["need"], home["pct"]) == (3, 6, 50)
    assert home["counts"] == {"covered": 1, "partial": 2, "none": 1, "not_measured": 0}
    assert home["controls"][0]["name"] == "Settings"         # not covered first
    assert home["tests"] == ["c:KAN-2:a", "c:KAN-2:b"]
    # The external docs link is not measured; delete account never clicked.
    assert by["/settings"]["pct"] == 0 and by["/settings"]["counts"]["not_measured"] == 1
    assert by["/settings"]["checked"] == []
    # Linked from a tested screen, and known from exploring: both unvisited screens.
    assert by["/help"]["state"] == "unvisited" and by["/help"]["parent"] == "/"
    assert by["/settings/team"]["known"] and by["/settings/team"]["foundBy"] == "explore"
    s = m["summary"]
    assert (s["pct"], s["reached"], s["known"], s["unchecked"], s["runs"]) == (43, 2, 4, 1, 1)
    # Delete account: key action, on a screen with a bug and two changing pull requests.
    top = m["gaps"][0]
    assert top["name"] == "Delete account" and top["high"]
    assert "Key action" in top["reasons"] and "1 bug filed from this screen" in top["reasons"]
    # Settings and team share an area; the home page stands alone under the app.
    areas = {a["id"]: a for a in m["areas"]}
    assert areas["settings"]["screens"] == ["/settings", "/settings/team"]
    assert by["/"]["area"] is None and by["/settings"]["area"] == "settings"
    assert set(m["tests"]) == {"c:KAN-2:a", "c:KAN-2:b"}


def test_trend_against_the_period_before():
    old = [{**VISITS[0], "used": {"button|add": {"i": ["click"], "p": [1]}}}]
    m = compute(SCREENS, VISITS, SINCE, prev_visits=old, prev_since=SINCE - timedelta(days=30))
    assert m["summary"]["previous"] == 17              # 1 of 6, on the only screen then visited
    assert m["summary"]["pct"] == 43


def test_gap_text_task_and_page():
    m = compute(SCREENS, VISITS, SINCE, tests=TESTS)
    ids = [g["id"] for g in m["gaps"] if g["path"] in ("/", "/help")]
    lines = gap_lines(m, ids)
    text = steering_text(lines)
    assert "/ (Tasks): Text field “New task”: never sent empty" in text
    assert "/help: No test opens this screen (linked from /)" in text
    adf = task_adf("bitbucket:acme/ninja-tasks", lines, "https://site/jira/apps/a/e")
    assert adf["content"][-1]["content"][0]["marks"][0]["attrs"]["href"].endswith("/coverage")
    page = page_adf({**m, "app": "bitbucket:acme/ninja-tasks", "period": {"days": 30}},
                    "https://site", None)
    assert [n["content"][0]["text"] for n in page["content"] if n["type"] == "heading"] == \
        ["Summary", "Coverage per screen", "Gaps, weakest first", "Screens no test opened"]


def test_blast_radius_pages():
    graph = {"nodes": [{"kind": "area", "label": "Billing",
                        "pages": ["/settings/billing", "app/settings/[id]/page.tsx", "https://a.b/x/1"]},
                       {"kind": "file", "pages": ["/nope"]}]}
    assert area_pages(graph) == ["/settings/billing", "/app/settings/:id/page.tsx", "/x/:id"]


def test_comment_line():
    assert coverage_lines(None) == []
    cov = {"pct": 31, "screens": [{"path": "/"}, {"path": "/tasks/:id"}],
           "notReached": [{"path": "/settings/billing", "title": "Billing"}]}
    [line, _] = coverage_lines(cov)
    assert line == ("🧭 **Coverage:** reached 2 screens and tried 31% of what can be done on them."
                    " Not opened, though this change reaches it: `/settings/billing` (Billing).")


def test_controls_on_most_screens_count_once():
    nav = {"link|cart": {"role": "link", "name": "Cart", "kind": "action"}}
    screens = [_screen(p, {**nav, f"button|{p}": {"role": "button", "name": f"Go {p}", "kind": "action"}})
               for p in ("/a", "/b", "/c")]
    visits = [{"run_id": "r", "path": p, "created_at": NOW, "reached": [], "checks": [],
               "used": {"link|cart": {"i": ["click"], "p": []}} if p == "/b" else {}} for p in ("/a", "/b", "/c")]
    m = compute(screens, visits, SINCE)
    assert [c["name"] for c in m["shared"]] == ["Cart"] and m["shared"][0]["state"] == "covered"
    by = {s["path"]: s for s in m["screens"]}
    assert by["/a"]["need"] == 1 and by["/a"]["shared"] == 1      # its own button only
    assert m["summary"]["need"] == 4 and m["summary"]["done"] == 1  # 3 buttons + the shared link
    assert not any(g["path"] == "*" for g in m["gaps"])


def test_hosting_widgets_and_popups_are_not_the_apps():
    screens = [_screen("/", {"button|vercel toolbar": {"role": "button", "name": "Vercel Toolbar", "kind": "action"},
                             "listbox|listbox": {"role": "listbox", "name": "listbox", "kind": "choice"},
                             "button|add": {"role": "button", "name": "Add", "kind": "action"}})]
    visits = [{"run_id": "r", "path": "/", "created_at": NOW, "reached": [], "checks": [],
               "used": {"button|add": {"i": ["click"], "p": []}, "listbox|listbox": {"i": ["pick:High"], "p": []}}}]
    m = compute(screens, visits, SINCE)
    assert [c["name"] for c in m["screens"][0]["controls"]] == ["Add"] and m["summary"]["pct"] == 100


def test_a_search_box_only_needs_a_search():
    assert judge("field", {"filled"}, "searchbox")["state"] == "covered"
    assert judge("field", set(), "searchbox")["missing"] == ["Never searched"]
