"""The page log turns the tester's snapshots and actions into what the coverage map reads."""

from testninja_runner.coverage import PageLog, control_key, page_url, parse

TASKS = """\
- link "Home" [ref=e2, url=https://tasks.example.app/]
- link "Billing" [ref=e3, url=https://tasks.example.app/settings/billing]
- link "Help" [ref=e4, url=https://help.example.com/x]
- heading "Tasks" [level=1, ref=e1]
- searchbox "Search tasks" [ref=e17]
- textbox "Notes" [ref=e13]
- textbox "What needs to be done?" [ref=e14]
- checkbox "Done" [checked=false, ref=e5]
- combobox "Sort" [expanded=false, ref=e6]: Newest
  - option "Newest" [selected, ref=e15]
  - option "Oldest" [ref=e16]
- button "Attachment" [ref=e8]: No file chosen
- button "Add task" [ref=e9]
- button "Delete Buy milk" [ref=e10]
- button "Delete Walk the dog" [ref=e11]
- button "Delete Read" [ref=e12]
- button "Vercel Toolbar" [ref=e20]
- listbox [ref=e21]
"""
URL = "https://tasks.example.app/?filter=all"


def test_parse_keeps_values_attributes_and_parents():
    els = parse(TASKS)
    sort = next(e for e in els if e["name"] == "Sort")
    assert sort["value"] == "Newest" and sort["attrs"]["expanded"] == "false"
    oldest = next(e for e in els if e["name"] == "Oldest")
    assert oldest["parent"] is sort
    assert next(e for e in els if e["name"] == "Billing")["attrs"]["url"].endswith("/billing")


def test_page_url_drops_queries_but_keeps_hash_routes():
    assert page_url("https://a.app/list?x=1#top") == "https://a.app/list"
    assert page_url("https://a.app/#/settings/team") == "https://a.app/#/settings/team"
    assert page_url("https://a.app") == "https://a.app/"


def test_controls_links_and_rows():
    log = PageLog()
    log.on_snapshot(URL, TASKS, position=1, screen="desktop")
    [page] = log.export()
    assert page["url"] == "https://tasks.example.app/" and page["heading"] == "Tasks"
    controls = page["controls"]
    # Rows: three "Delete …" buttons are one control.
    assert controls[control_key("button", "Delete …")]["row"] is True
    assert control_key("button", "Delete Read") not in controls
    assert controls[control_key("button", "Attachment")]["kind"] == "upload"
    assert controls[control_key("link", "Help")]["kind"] == "external"
    # Same-site links lead to screens; the help site does not.
    assert page["links"] == ["https://tasks.example.app/", "https://tasks.example.app/settings/billing"]
    assert page["reached"] == [1] and page["screens"] == ["desktop"]


def test_interactions():
    log = PageLog()
    log.on_snapshot(URL, TASKS, position=1)
    log.on_action(["fill", "@e14", "Buy milk"], 1)
    log.on_action(["click", "@e5"], 1)              # on
    log.on_action(["click", "@e5"], 1)              # and off again, without a new snapshot
    log.on_action(["click", "@e16"], 1)             # option "Oldest" in the Sort dropdown
    log.on_action(["select", "@e6", "Newest"], 2)
    log.on_action(["click", "@e9"], 2)              # Add task: "Notes" was sent empty, not search
    log.on_result(2)
    used = log.export()[0]["used"]
    assert used[control_key("textbox", "What needs to be done?")]["i"] == ["filled"]
    assert used[control_key("checkbox", "Done")]["i"] == ["on", "off"]
    assert used[control_key("combobox", "Sort")]["i"] == ["pick:Oldest", "pick:Newest"]
    assert used[control_key("combobox", "Sort")]["p"] == [1, 2]
    assert used[control_key("button", "Add task")]["i"] == ["click"]
    assert used[control_key("textbox", "Notes")]["i"] == ["empty"]
    assert control_key("searchbox", "Search tasks") not in used
    assert log.export()[0]["checks"] == [2]


def test_new_page_and_errors():
    log = PageLog()
    log.on_snapshot("ERROR: no page", "", position=1)
    assert log.export() == []
    log.on_snapshot(URL, TASKS, position=1)
    log.on_action(["fill", "e14", "x"], 1)          # refs without the @ work too
    log.on_snapshot("https://tasks.example.app/settings/billing",
                    '- heading "Billing" [level=1, ref=e1]\n- textbox "Card name" [ref=e3]\n'
                    '- button "Save" [ref=e2]', position=1)
    log.on_action(["click", "@e2"], 1)              # Save with the card name empty
    pages = {p["url"]: p for p in log.export()}
    billing = pages["https://tasks.example.app/settings/billing"]
    assert billing["used"][control_key("textbox", "Card name")]["i"] == ["empty"]
    assert pages["https://tasks.example.app/"]["used"][control_key(
        "textbox", "What needs to be done?")]["i"] == ["filled"]


def test_numbers_do_not_split_controls():
    assert control_key("button", "Clear 3 completed") == control_key("button", "Clear 12 completed")


def test_hosting_widgets_popups_and_the_latest_heading():
    log = PageLog()
    log.on_snapshot(URL, '- heading "Sign in" [level=1, ref=e1]\n- textbox "Email" [ref=e2]', position=1)
    log.on_snapshot(URL, TASKS, position=1)
    [page] = log.export()
    assert page["heading"] == "Tasks"                        # after signing in
    assert control_key("button", "Vercel Toolbar") not in page["controls"]
    assert not any(k.startswith("listbox|") for k in page["controls"])


def test_a_form_runs_back_to_the_previous_button():
    tree = ('- button "Back" [ref=e1]\n- textbox "Postcode" [ref=e2]\n- radio "Express" [ref=e3]\n'
            '- textbox "Notes" [ref=e4]\n- button "Continue" [ref=e5]\n- textbox "Coupon" [ref=e6]')
    log = PageLog()
    log.on_snapshot("https://shop.test/checkout", tree, position=1)
    log.on_action(["click", "@e5"], 1)
    used = log.export()[0]["used"]
    assert {k for k, u in used.items() if "empty" in u["i"]} == {"textbox|postcode", "textbox|notes"}
