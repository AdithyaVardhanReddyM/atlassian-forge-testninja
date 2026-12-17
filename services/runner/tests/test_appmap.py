"""Explorers, design drift and platforms side by side: matching and reading, without a browser."""

import json

from testninja_runner.coverage import PageLog, screen_path, signin_wall
from testninja_runner.design import best_page, compare_texts
from testninja_runner.elements import compact, css_hex, parse_dom, parse_phone, scaled
from testninja_runner.platforms import candidates


def item(text, y, role="text", checked=None, x=20, w=300, h=40):
    return {"text": text, "role": role, "checked": checked, "box": {"x": x, "y": y, "w": w, "h": h}}


def test_iphone_and_android_differences():
    ios = {"w": 402, "h": 874, "items": [item("9:41", 10), item("Personal info", 130),
                                         item("Payment methods", 186), item("Notifications", 242),
                                         item("On", 242, x=320, w=40), item("Appearance", 298),
                                         item("Language", 354), item("Privacy & Security", 410)]}
    android = {"w": 1080, "h": 2348, "items": [item("Personal info", 322), item("Payment Methods", 516),
                                               item("Notifications", 709),
                                               item("", 709, role="switch", checked=True, x=900, w=120),
                                               item("Language", 903), item("Appearance", 1096)]}
    found = candidates(ios, android, "iPhone", "Android")
    kinds = [(c["kind"], c["what"]) for c in found]
    assert ("wording", "“Payment methods” on iPhone, “Payment Methods” on Android") in kinds
    assert any(k == "order" and "Appearance" in w for k, w in kinds)
    assert any(k == "missing" and "Privacy & Security" in w and "not on Android" in w for k, w in kinds)
    assert any(k == "missing" and "switch on the “Notifications” row on Android" in w for k, w in kinds)
    assert not any("9:41" in w for _, w in kinds)          # the status bar is not the app's
    assert all(0 <= (c["a"] or c["b"])["y"] <= 1 for c in found)   # boxes are fractions
    assert [c["n"] for c in found] == list(range(1, len(found) + 1))


def test_a_switch_on_one_platform_and_text_on_the_other():
    a = {"w": 400, "h": 800, "items": [item("Dark mode", 100, role="switch", checked=True)]}
    b = {"w": 400, "h": 800, "items": [item("Dark mode", 100, role="text")]}
    found = candidates(a, b, "iPhone", "Android")
    assert found[0]["kind"] == "control" and "switch on iPhone but text on Android" in found[0]["what"]
    d = {"w": 400, "h": 800, "items": [item("Dark mode", 100, role="other")]}
    assert "not announced as one on Android" in candidates(a, d, "iPhone", "Android")[0]["what"]
    c = {"w": 400, "h": 800, "items": [item("Dark mode", 100, role="switch", checked=False)]}
    assert candidates(a, c, "iPhone", "Android")[0]["kind"] == "state"


def test_design_drift():
    design = {"width": 1440, "height": 900, "texts": [
        {"text": "Settings", "box": {"x": 80, "y": 104, "w": 140, "h": 40}, "font": {"size": 34, "weight": 700}, "color": "#1e1f21"},
        {"text": "Personal info", "box": {"x": 110, "y": 198, "w": 120, "h": 22}, "font": {"size": 19, "weight": 400}, "color": "#1e1f21"},
        {"text": "Notifications", "box": {"x": 110, "y": 366, "w": 120, "h": 22}, "font": {"size": 19, "weight": 400}, "color": "#1e1f21"},
        {"text": "Appearance", "box": {"x": 110, "y": 450, "w": 110, "h": 22}, "font": {"size": 19, "weight": 400}, "color": "#1e1f21"},
        {"text": "en-US", "box": {"x": 1230, "y": 536, "w": 60, "h": 22}, "font": {"size": 17, "weight": 400}, "color": "#6d6e6f"},
        {"text": "Delete account", "box": {"x": 110, "y": 700, "w": 140, "h": 22}, "font": {"size": 19, "weight": 400}, "color": "#d94b62"},
        {"text": "Jane Doe", "box": {"x": 900, "y": 198, "w": 80, "h": 22}, "font": {"size": 17, "weight": 400}, "color": "#6d6e6f",
         }]}
    built = {"items": [
        {"text": "Settings", "box": {"x": 80, "y": 104, "w": 125, "h": 36}, "font": {"size": 30, "weight": 700}, "color": "#1e1f21"},
        {"text": "Personal info", "box": {"x": 110, "y": 198, "w": 120, "h": 22}, "font": {"size": 19, "weight": 400}, "color": "#1e1f21"},
        {"text": "Notifications", "box": {"x": 110, "y": 378, "w": 120, "h": 22}, "font": {"size": 19, "weight": 400}, "color": "#1e1f21"},
        {"text": "Appearance", "box": {"x": 110, "y": 462, "w": 110, "h": 22}, "font": {"size": 19, "weight": 400}, "color": "#787878"},
        {"text": "En-US", "box": {"x": 1230, "y": 548, "w": 60, "h": 22}, "font": {"size": 17, "weight": 400}, "color": "#6d6e6f"},
        {"text": "Adithya", "box": {"x": 900, "y": 198, "w": 80, "h": 22}, "font": {"size": 17, "weight": 400}, "color": "#6d6e6f"}]}
    diffs = compare_texts(design, built)
    whats = [d["what"] for d in diffs]
    assert "“Settings” is 30 px, designed at 34 px" in whats
    assert "“Appearance” is #787878, designed in #1e1f21" in whats
    assert "“en-US” is written “En-US”" in whats
    assert any(w.startswith("Gap above “Notifications” is") for w in whats)
    # One change high up moves everything below it, but only one gap changed.
    assert not any(w.startswith("Gap above “Appearance”") for w in whats)
    missing = next(d for d in diffs if "Delete account" in d["what"])
    assert missing["kind"] == "missing" and missing["severity"] == "high" and not missing["content"]
    assert diffs[0]["severity"] == "high"                    # the most serious first
    assert [d["n"] for d in diffs] == list(range(1, len(diffs) + 1))
    assert all(d["design"] or d["built"] for d in diffs)


def test_upper_case_in_the_design_matches_the_page():
    design = {"width": 400, "height": 200, "texts": [
        {"text": "save", "box": {"x": 10, "y": 10, "w": 60, "h": 20}, "font": {"size": 14, "case": "UPPER"}}]}
    built = {"items": [{"text": "SAVE", "box": {"x": 10, "y": 10, "w": 60, "h": 20}, "font": {"size": 14}}]}
    assert compare_texts(design, built) == []


def test_reading_the_page_and_the_phone():
    raw = json.dumps({"success": True, "data": {"result": json.dumps({"w": 1440, "h": 900, "sw": 1440, "sh": 2000, "items": [
        {"text": "Save", "role": "button", "box": {"x": 1, "y": 2, "w": 3, "h": 4}, "font": {"size": 14}, "color": "rgb(10, 20, 30)", "bg": "rgba(0, 0, 0, 0)", "transform": "uppercase"}]})}})
    dom = parse_dom(raw)
    assert dom["items"][0]["text"] == "SAVE" and dom["items"][0]["color"] == "#0a141e" and dom["items"][0]["bg"] is None
    assert css_hex("rgb(255, 255, 255)") == "#ffffff"
    snap = parse_phone(json.dumps({"data": {"viewport": {"width": 402, "height": 874}, "nodes": [
        {"index": 0, "label": "Settings", "kind": "heading", "rect": {"x": 10, "y": 50, "width": 100, "height": 30}},
        {"index": 1, "label": "", "kind": "switch", "checked": True, "rect": {"x": 300, "y": 100, "width": 60, "height": 30}},
        {"index": 2, "label": "", "kind": "group", "rect": {"x": 0, "y": 0, "width": 402, "height": 874}}]}}))
    assert [i["role"] for i in snap["items"]] == ["heading", "switch"]
    big = scaled(snap, 1206, 2622)
    assert big["items"][0]["box"]["x"] == 30 and big["w"] == 1206
    assert compact(big)[1] == {"t": "", "r": "switch", "b": [900, 300, 180, 90], "c": True}


def test_the_explorer_knows_where_it_came_from():
    log = PageLog()
    log.on_snapshot("https://x.app/", '- link "Settings" [ref=e1, url=https://x.app/settings]')
    log.on_action(["click", "@e1"], None)
    log.on_snapshot("https://x.app/settings", '- heading "Settings" [level=1, ref=e2]')
    assert log.last_move == {"from": "https://x.app/", "via": "Settings"}
    assert log.pages["https://x.app/settings"]["entered"] == [{"from": "https://x.app/", "via": "Settings"}]
    log.on_snapshot("https://x.app/settings", '- heading "Settings" [level=1, ref=e2]')
    assert log.last_move is None                              # the same page again: no move
    assert screen_path("https://x.app/tasks/42/edit") == "/tasks/:id/edit"


def test_a_work_item_design_finds_its_page():
    design = {"texts": [{"text": "Notifications"}, {"text": "Appearance"}, {"text": "Language"}]}
    pages = {"/": "https://x.app/", "/settings": "https://x.app/settings"}
    texts = {"/": "Tasks Add task Buy milk", "/settings": "Settings Notifications Appearance Language"}
    assert best_page(design, texts, pages) == "https://x.app/settings"
    assert best_page(design, {"/": "Tasks"}, pages) is None


def test_phone_chrome_and_repeats_are_not_differences():
    a = {"w": 1206, "h": 2622, "items": [
        item("9:41", 20, w=80, h=40), item("Ninja Tasks", 220, w=500, h=100),
        item("Ninja Tasks", 222, w=500, h=98), item("Vertical scroll bar, 1 page", 600, w=60, h=1800),
        item("Ninja Tasks", 0, role="application", w=1206, h=2622), item("Add task", 450, role="button", w=200, h=120)]}
    b = {"w": 1080, "h": 2400, "items": [
        item("Android System notification:", 10, w=60, h=50), item("Wifi signal full.", 20, x=900, w=40, h=40),
        item("Ninja Tasks", 200, w=450, h=90), item("Add task", 410, role="button", w=180, h=110),
        item("Add", 420, x=30, w=100, h=60)]}
    assert candidates(a, b, "iPhone", "Android") == []


SIGN_IN = ('- heading "Sign in" [level=1, ref=e1]\n- textbox "Email" [ref=e2]\n'
           '- textbox "Password" [ref=e3]\n- button "Sign in" [ref=e4]')
SETTINGS = '- heading "Settings" [level=1, ref=e1]\n- link "Billing" [ref=e2]\n- button "Sign out" [ref=e3]'


def test_a_sign_in_form_is_a_wall_unless_it_is_the_sign_in_page():
    assert signin_wall(SIGN_IN, "/") and signin_wall(SIGN_IN, "/settings")
    assert not signin_wall(SIGN_IN, "/login") and not signin_wall(SETTINGS, "/settings")
    change = ('- heading "Security" [level=1, ref=e1]\n- textbox "New password" [ref=e2]\n'
              '- button "Update password" [ref=e3]')
    assert not signin_wall(change, "/settings/security")


def test_signing_out_does_not_rename_a_screen_and_typed_addresses_are_not_links():
    log = PageLog()
    log.on_snapshot("https://app.test/", SIGN_IN)
    log.on_snapshot("https://app.test/", '- heading "Tasks" [level=1, ref=e1]\n- link "Settings" [ref=e2]')
    assert log.pages["https://app.test/"]["heading"] == "Tasks"       # signed in: the app's name
    assert log.pages["https://app.test/"]["wall"] is False
    log.on_action(["click", "@e2"], None)
    log.on_snapshot("https://app.test/settings", SETTINGS)
    assert log.last_move == {"from": "https://app.test/", "via": "Settings"}
    log.on_snapshot("https://app.test/settings", SIGN_IN)              # signed out, same address
    assert log.pages["https://app.test/settings"]["heading"] == "Settings"
    log.on_action(["click", "@e2"], None)
    log.on_action(["open", "https://app.test/nowhere"], None)          # typed, after a click
    log.on_snapshot("https://app.test/nowhere", '- heading "Page not found" [level=1, ref=e1]')
    assert log.last_move == {"from": "https://app.test/settings", "via": ""}


class FakeBrowser:
    def __init__(self):
        self.titles = []

    async def browser_many(self, cmds, separator=None, timeout=None):
        return ["", "", "{}", self.titles.pop(0) if self.titles else "", "{}", "", "{}", "", "{}"]

    async def download(self, remote, local):
        raise OSError("no picture in tests")


class FakeBackend:
    def __init__(self):
        self.items = []

    async def event(self, **kw):
        self.items.append(kw["item"])


def watch_for(tmp_path):
    from testninja_runner.mapper import WebWatch
    log = PageLog()
    w = WebWatch(FakeBackend(), FakeBrowser(), None, tmp_path, "desktop", lambda s: s, False,
                 None, log, "https://app.test/")
    return w, log


def test_the_explorer_maps_a_screen_again_once_signed_in(tmp_path):
    import asyncio
    w, log = watch_for(tmp_path)

    async def go():
        for url, tree in [("https://app.test/", SIGN_IN), ("https://app.test/", SIGN_IN),
                          ("https://app.test/", '- heading "Tasks" [level=1, ref=e1]'),
                          ("https://app.test/", '- heading "Tasks" [level=1, ref=e1]')]:
            log.on_snapshot(url, tree)
            await w.on_page(url, tree)
        await w.drain()
    asyncio.run(go())
    assert [i["title"] for i in w.backend.items if i["kind"] == "screen"] == ["Sign in", "Tasks"]
    assert w.titles["/"] == "Tasks" and not w.walls


def test_a_typed_address_to_a_missing_page_is_not_a_broken_link(tmp_path):
    import asyncio
    w, log = watch_for(tmp_path)
    nf = '- heading "Page not found" [level=1, ref=e1]\n- link "Back to tasks" [ref=e2]'
    home = '- heading "Tasks" [level=1, ref=e1]\n- link "Old report" [ref=e2]'

    async def go():
        log.on_snapshot("https://app.test/", home)
        await w.on_page("https://app.test/", home)
        log.on_action(["open", "https://app.test/does-not-exist"], None)
        log.on_snapshot("https://app.test/does-not-exist", nf)
        await w.on_page("https://app.test/does-not-exist", nf)
        log.on_snapshot("https://app.test/", home)
        await w.on_page("https://app.test/", home)
        log.on_action(["click", "@e2"], None)
        log.on_snapshot("https://app.test/reports/old", nf)
        await w.on_page("https://app.test/reports/old", nf)
        await w.drain()
    asyncio.run(go())
    broken = [i for i in w.backend.items if i.get("problemKind") == "broken_link"]
    assert [b["title"] for b in broken] == ["“Old report” leads to a page that does not exist"]
    # The typed address is not a screen of the app; the page a link leads to is on the map.
    assert "/does-not-exist" not in w.seen and "/reports/old" in w.seen


def test_a_problem_goes_on_the_screen_it_describes(tmp_path):
    w, _ = watch_for(tmp_path)
    w.seen = {"/": "https://app.test/", "/archive": "https://app.test/archive",
              "/tasks/:id": "https://app.test/tasks/2", "/does-not-exist": "https://app.test/does-not-exist"}
    w.titles = {"/archive": "Archive"}
    w.current = "/does-not-exist"
    said = 'The Archive page (/archive) says "Nothing archived yet." and nothing can archive.'
    assert w.screen_for("", said) == "https://app.test/archive"
    assert w.screen_for("/archive", "") == "https://app.test/archive"
    assert w.screen_for("Archive", "") == "https://app.test/archive"
    assert w.screen_for("/tasks/7", "") == "https://app.test/tasks/2"
    assert w.screen_for("", "Opened /does-not-exist and /archive") is None   # names where it is
    assert w.screen_for("", "Nothing happens") is None
