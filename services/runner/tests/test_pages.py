"""Visual comparison and accessibility helpers (pages.py), on made-up screenshots."""

import json

from PIL import Image, ImageDraw

from testninja_runner.pages import (audit, compare_images, mark_new, on_address, page_key,
                                    visited_pages, wcag_refs)

BG = (246, 244, 240)


def page(path, *, banner=False, label="Archive", extra_block=True, height=1400):
    """A fake app page: a header, cards with text, a button; optional banner on top."""
    img = Image.new("RGB", (1000, height), BG)
    d = ImageDraw.Draw(img)
    y = 0
    if banner:
        d.rectangle((0, 0, 1000, 59), fill=(196, 66, 10))
        d.text((20, 22), "New: bulk archive is here", fill=(255, 255, 255))
        y = 60
    d.rectangle((0, y, 1000, y + 63), fill=(255, 255, 255))
    d.text((24, y + 24), "Ninja Tasks", fill=(20, 20, 20))
    for i in range(6):
        top = y + 100 + i * 150
        d.rounded_rectangle((40, top, 960, top + 120), radius=10, fill=(255, 255, 255),
                            outline=(220, 216, 214))
        d.text((64, top + 30), f"Task number {i + 1}: write the report", fill=(30, 30, 30))
    d.rounded_rectangle((40, y + 1020, 200, y + 1060), radius=8, fill=(45, 115, 95))
    d.text((70, y + 1032), label, fill=(255, 255, 255))
    if extra_block:
        d.rectangle((600, y + 1020, 960, y + 1060), fill=(230, 230, 250))
    img.save(path)


def test_identical_pages_have_no_changes(tmp_path):
    page(tmp_path / "a.png")
    page(tmp_path / "b.png")
    out = compare_images(tmp_path / "a.png", tmp_path / "b.png")
    assert out["percent"] == 0 and out["regions"] == []


def test_inserted_banner_is_one_region_and_shifted_content_is_not_changed(tmp_path):
    page(tmp_path / "a.png", height=1400)
    page(tmp_path / "b.png", banner=True, height=1460)
    out = compare_images(tmp_path / "a.png", tmp_path / "b.png")
    captured = [r for r in out["regions"] if r["side"] == "captured"]
    assert len(captured) == 1, out["regions"]
    banner = captured[0]
    assert banner["y"] == 0 and banner["h"] <= 64 and banner["w"] >= 990
    assert out["percent"] < 6


def test_changed_label_and_removed_block(tmp_path):
    page(tmp_path / "a.png")
    page(tmp_path / "b.png", label="Archive all", extra_block=False)
    out = compare_images(tmp_path / "a.png", tmp_path / "b.png")
    boxes = out["regions"]
    assert 1 <= len(boxes) <= 3, boxes
    # The button's text gained " all" (from about x 104, y 1032), and the block on the right is
    # gone.
    assert any(r["x"] < 200 and 1010 <= r["y"] <= 1040 for r in boxes)
    assert any(r["x"] >= 590 for r in boxes)
    assert all(r["n"] == i for i, r in enumerate(boxes, 1))


def test_addresses():
    assert page_key("https://a.vercel.app/tasks/?q=1#/edit") == "/tasks?q=1#/edit"
    assert page_key("https://a.vercel.app/#top") == "/"
    assert on_address("https://pr-4.vercel.app/tasks?q=1", "https://main.vercel.app") == \
        "https://main.vercel.app/tasks?q=1"
    pages = visited_pages(["https://p.app/tasks", "https://p.app/tasks/", "https://pay.com/x",
                           "https://p.app/settings"], "https://p.app/")
    assert pages == ["https://p.app/", "https://p.app/tasks", "https://p.app/settings"]


AXE = {"success": True, "data": {"axeVersion": "4.12.1", "counts": {"passes": 18, "violations": 2,
       "incomplete": 1}, "violations": [
    {"id": "button-name", "impact": "critical", "help": "Buttons must have discernible text",
     "helpUrl": "https://dequeuniversity.com/rules/axe/4.12/button-name",
     "tags": ["cat.name-role-value", "wcag2a", "wcag412"], "nodeCount": 1,
     "nodes": [{"target": [".icon-archive"], "html": "<button class=\"icon-archive\"></button>",
                "failureSummary": "Fix any of the following: Element does not have inner text"}]},
    {"id": "color-contrast", "impact": "serious", "help": "Elements must meet minimum color contrast",
     "tags": ["wcag2aa", "wcag143"], "nodeCount": 2,
     "nodes": [{"target": [".muted"], "html": "<p class=\"muted\">x</p>", "failureSummary": "x"},
               {"target": [["#host", ".inner"]], "html": "<span>y</span>",
                "failureSummary": "y"}]}]}}


def test_audit_and_new_issues():
    now = audit(json.dumps(AXE))
    assert [r["id"] for r in now["rules"]] == ["button-name", "color-contrast"]
    assert now["rules"][0]["wcag"] == ["4.1.2"] and now["rules"][0]["level"] == "A"
    assert now["rules"][1]["nodes"][1]["target"] == "#host >>> .inner"
    assert now["score"] == 90
    before_raw = json.loads(json.dumps(AXE))
    before_raw["data"]["violations"] = before_raw["data"]["violations"][1:]
    before = audit(json.dumps(before_raw))
    mark_new(now, before)
    assert now["newElements"] == 1
    assert now["rules"][0]["newElements"] == 1 and now["rules"][1]["newElements"] == 0
    assert wcag_refs(["wcag1410", "wcag2aa", "best-practice"]) == ["1.4.10"]
