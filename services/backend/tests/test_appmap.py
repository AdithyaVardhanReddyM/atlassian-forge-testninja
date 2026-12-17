"""The app map, design drift and platforms side by side: the parts that need no database."""

from testninja_backend.appmap import (
    fingerprint, mobile_path, on_address, page_sections, problem_prompt, split_focus,
)
from testninja_backend.comment import design_lines, exploration_lines, platform_lines
from testninja_backend.coverage import merge_pages
from testninja_backend.design import figma_links, flatten, parse_figma_url
from testninja_backend.platforms import diff_fingerprint


def test_phone_screens_meet_on_one_path():
    assert mobile_path("Settings") == "/settings"
    assert mobile_path("  Add task ") == "/add-task"
    assert mobile_path("Privacy & Security") == "/privacy-security"
    assert mobile_path("") is None and mobile_path(None) is None


def test_the_same_problem_found_again_is_one_row():
    a = fingerprint("request", "", "GET /api/tasks/123 500")
    b = fingerprint("request", "", "GET /api/tasks/987 500")
    c = fingerprint("request", "", "GET /api/users/1 500")
    assert a == b and a != c
    assert fingerprint("error", "", "Cannot read 'x' of undefined at 3f2b8c1e-1a2b-4c3d-9e8f-0a1b2c3d4e5f") \
        == fingerprint("error", "", "Cannot read 'x' of undefined at 11111111-2222-3333-4444-555555555555")


def test_focus_is_shared_between_explorers():
    assert split_focus(None, 3) == [None, None, None]
    assert split_focus("Checkout", 3) == ["Checkout"] * 3
    assert split_focus("Checkout\nSettings\nSearch\nArchive", 3) == \
        ["Checkout, Archive", "Settings", "Search"]
    assert split_focus("Checkout, Settings", 1) == ["Checkout, Settings"]


def test_an_old_address_is_opened_on_the_exploration_address():
    assert on_address("https://pr-7.app.dev/tasks/42?x=1", "https://staging.app.dev") == \
        "https://staging.app.dev/tasks/42?x=1"
    assert on_address("https://a.dev/#/settings", "https://b.dev/") == "https://b.dev/#/settings"


def test_moves_between_screens_are_kept_from_the_pages():
    pages = [{"url": "https://app.test/tasks/12", "controls": {}, "entered": [
        {"from": "https://app.test/", "via": "Buy milk"},
        {"from": "https://app.test/", "via": "Buy milk"},
        {"from": "https://other.site/", "via": "x"},
        {"from": "https://app.test/tasks/13", "via": "Next"}]}]
    s = merge_pages(pages, "app.test")["/tasks/:id"]
    assert s["entered"] == {"/": {"Buy milk": 2}}


def test_figma_links():
    assert parse_figma_url("https://www.figma.com/design/AbC123/Ninja?node-id=12-34&t=x") \
        == ("AbC123", "12:34")
    assert parse_figma_url("https://figma.com/file/KEY9/Name?node-id=1%3A2") == ("KEY9", "1:2")
    assert parse_figma_url("https://www.figma.com/design/MAIN/branch/BR4NCH/y?node-id=5-6") \
        == ("BR4NCH", "5:6")
    assert parse_figma_url("https://www.figma.com/design/AbC123/Ninja") is None
    assert parse_figma_url("https://evil.com/design/AbC/x?node-id=1-2") is None
    text = ("Design: https://www.figma.com/design/AbC123/Ninja?node-id=12-34. Also "
            "(https://www.figma.com/file/K2/x?node-id=3-4) and https://figma.com/design/NOFRAME/x")
    assert figma_links(text) == ["https://www.figma.com/design/AbC123/Ninja?node-id=12-34",
                                 "https://www.figma.com/file/K2/x?node-id=3-4"]


def test_a_frame_flattens_to_texts_and_boxes():
    frame = {"type": "FRAME", "name": "Settings", "absoluteBoundingBox": {"x": 100, "y": 50, "width": 1440, "height": 900},
             "fills": [{"type": "SOLID", "color": {"r": 1, "g": 1, "b": 1, "a": 1}}],
             "children": [
                 {"type": "TEXT", "name": "Title", "characters": "Settings",
                  "absoluteBoundingBox": {"x": 180, "y": 154, "width": 140, "height": 40},
                  "style": {"fontFamily": "Inter", "fontSize": 34, "fontWeight": 700, "textCase": "ORIGINAL"},
                  "fills": [{"type": "SOLID", "color": {"r": 0.118, "g": 0.122, "b": 0.129, "a": 1}}]},
                 {"type": "TEXT", "characters": "Hidden", "visible": False,
                  "absoluteBoundingBox": {"x": 0, "y": 0, "width": 10, "height": 10}},
                 {"type": "INSTANCE", "name": "Button/Primary",
                  "absoluteBoundingBox": {"x": 180, "y": 700, "width": 120, "height": 40},
                  "fills": [{"type": "SOLID", "color": {"r": 0.769, "g": 0.259, "b": 0.039, "a": 1}}],
                  "cornerRadius": 10, "children": []}]}
    flat = flatten(frame)
    assert flat["width"] == 1440 and flat["height"] == 900 and flat["background"] == "#ffffff"
    assert [t["text"] for t in flat["texts"]] == ["Settings"]
    t = flat["texts"][0]
    assert t["box"] == {"x": 80, "y": 104, "w": 140, "h": 40}
    assert t["font"]["size"] == 34 and t["color"] == "#1e1f21"
    assert flat["boxes"][0]["fill"] == "#c4420a" and flat["boxes"][0]["radius"] == 10


def test_expected_differences_are_recognised_again():
    d1 = {"kind": "control", "what": "Notifications is a switch on Android", "labels": ["Notifications"]}
    d2 = {"kind": "control", "what": "Different words this time", "labels": ["Notifications"]}
    assert diff_fingerprint(d1) == diff_fingerprint(d2)
    assert diff_fingerprint(d1) != diff_fingerprint({**d1, "kind": "missing"})


def test_comment_lines():
    assert design_lines(None) == [] and platform_lines(None) == [] and exploration_lines(None, None) == []
    assert design_lines({"checked": 2, "drift": 0, "differences": 0, "accepted": 0, "rejected": [],
                         "frames": []})[0] == "🎨 **Design:** 2 screens follow the Figma design."
    lines = design_lines({"checked": 1, "drift": 1, "differences": 3, "accepted": 0,
                          "rejected": [], "frames": [{"frame": "Settings", "path": "/settings", "n": 3}]})
    assert "1 of 1 screen differs from Figma (3 differences)" in lines[0]
    assert lines[1] == "- Settings on `/settings`: 3 differences"
    p = platform_lines({"pair": "iPhone 17 and Pixel 9", "ios": True, "checks": 2, "different": 1,
                        "differences": 2, "top": ["Notifications is a switch on Android"]})
    assert p[0].startswith("📱 **iPhone and Android:** 2 differences on 1 of 2 checks")
    e = exploration_lines({"state": "finished", "screens": 9, "newScreens": [{"path": "/billing"}],
                           "problems": 1, "top": [{"title": "GET /api/invoices answered 500",
                                                   "path": "/billing"}]}, None)
    assert e[0] == "🧭 **Explored around this change:** 9 screens, 1 new (`/billing`), 1 problem found."
    assert exploration_lines({"state": "running"}, None)[0].startswith("🧭 **Exploring")


def test_problem_prompt_and_page_sections():
    p = {"path": "/billing", "kind": "request", "title": "GET /api/invoices answered 500",
         "detail": "{\"error\": \"down\"}", "seen": 2, "device": "desktop",
         "evidence": {"url": "https://a.dev/api/invoices", "method": "GET", "status": 500,
                      "steps": ["Open Settings", "Click “Payment methods”"]}}
    text = problem_prompt(p, "bitbucket:acme/ninja-tasks")
    assert "ninja-tasks" in text and "GET https://a.dev/api/invoices answered 500" in text
    assert "- Click “Payment methods”" in text
    data = {"screens": [{"path": "/billing", "title": "Billing", "state": "unvisited", "explored": True,
                         "problems": {"high": 1}},
                        {"path": "/", "title": "Tasks", "state": "visited", "pct": 60, "tests": ["a"]}]}
    pics = {"/billing": {"fileId": "f1", "collection": "contentId-9", "width": 960, "height": 600},
            "/": {"fileId": "f2", "collection": "contentId-9", "width": 960, "height": 600}}
    nodes = page_sections(data, pics, [{"title": "GET /api/invoices answered 500", "path": "/billing",
                                        "severity": "high", "seen": 2, "bug_key": None}])
    media = [n for n in nodes if n["type"] == "mediaSingle"]
    assert len(media) == 2 and media[0]["content"][0]["attrs"]["id"] == "f2"   # tested screens first
    assert any(n["type"] == "table" for n in nodes)


def test_two_explorers_describing_one_problem():
    from testninja_backend.appmap import similar
    a = "Add task silently does nothing when title is empty. Clicked Add task with an empty title; nothing happened"
    b = "Add task silently ignores empty or blank title. With the title field empty, Add task did nothing"
    c = "Show archived checkbox has no visible effect. Ticked it and the list stayed the same"
    assert similar(a, b) >= 0.42 and similar(a, c) < 0.42


def test_explorers_without_a_focus_start_in_different_places():
    from testninja_backend.appmap import DEFAULT_PARTS, default_parts
    web = {"screens": ["desktop"], "focus": None}
    plan = [{"focus": None}, {"focus": None}]
    # Nothing known yet: a different direction each.
    assert default_parts(web, plan, []) == list(DEFAULT_PARTS[:2])
    # Known areas are shared out; a "not found" page is not an area to explore.
    known = [{"path": "/", "title": "Tasks"}, {"path": "/tasks/:id", "title": "Task"},
             {"path": "/settings", "title": "Settings"}, {"path": "/settings/billing", "title": "Billing"},
             {"path": "/archive", "title": "Archive"}, {"path": "/does-not-exist", "title": "Page not found"}]
    a, b = default_parts(web, plan, known)
    paths = lambda part: {x.split(" ")[0] for x in part.split(": ")[1].split(", ")}  # noqa: E731
    assert paths(a) == {"/settings", "/settings/billing", "/archive"}
    assert paths(b) == {"/", "/tasks/:id"}
    # A team focus wins; one explorer needs no split; the phones' explorer gets none.
    assert default_parts({**web, "focus": "Checkout"}, plan, known) == [None, None]
    assert default_parts(web, plan[:1], known) == [None]
    both = default_parts({"screens": ["desktop", "ios", "android"], "focus": None},
                         plan + [{"focus": None}], [])
    assert both[:2] == list(DEFAULT_PARTS[:2]) and both[2] is None


def test_a_screen_is_not_named_after_the_sign_in_form_in_front_of_it():
    from testninja_backend.coverage import merge_pages
    h = "app.test"
    pages = [{"url": f"https://{h}/tasks/1", "heading": "Sign in", "wall": True},
             {"url": f"https://{h}/tasks/2", "heading": "Fix login", "wall": False},
             {"url": f"https://{h}/settings", "heading": "Settings"},
             {"url": f"https://{h}/settings", "heading": "Sign in", "wall": True}]
    got = merge_pages(pages, h)
    assert got["/tasks/:id"]["title"] == "Fix login" and got["/settings"]["title"] == "Settings"
    only = merge_pages([{"url": f"https://{h}/", "heading": "Sign in", "wall": True}], h)
    assert only["/"]["title"] == "Sign in"            # nothing better seen: keep what there is
