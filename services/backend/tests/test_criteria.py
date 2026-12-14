"""Acceptance criteria parser over the description shapes real tickets use."""

from testninja_backend.criteria import parse_description


def t(text, href=None):
    node = {"type": "text", "text": text}
    if href:
        node["marks"] = [{"type": "link", "attrs": {"href": href}}]
    return node


def p(*inline):
    return {"type": "paragraph", "content": list(inline)}


def h(text, level=2):
    return {"type": "heading", "attrs": {"level": level}, "content": [t(text)]}


def li(*children):
    return {"type": "listItem", "content": list(children)}


def doc(*content):
    return {"type": "doc", "version": 1, "content": list(content)}


# KAN-1 on the dev site: intro paragraph with a smart link, heading, ordered list.
KAN_1 = doc(
    p(t("Sample ticket for TestNinja development.")),
    p(t("Preview: "), {"type": "inlineCard", "attrs": {"url": "https://demo.playwright.dev/todomvc/"}}),
    h("Acceptance criteria"),
    {"type": "orderedList", "content": [
        li(p(t("A user can add a todo by typing it in the input and pressing Enter; it appears in the list."))),
        li(p(t("Marking a todo as complete lowers the \"items left\" counter by one."))),
        li(p(t("A completed todo is removed from the list automatically right after it is checked."))),
    ]},
)


def test_kan_1():
    r = parse_description(KAN_1)
    assert r.source == "section" and not r.guessed
    assert len(r.criteria) == 3
    assert r.criteria[0].startswith("A user can add a todo")
    assert r.preview_url == "https://demo.playwright.dev/todomvc/"


def test_bold_label_paragraph_and_bullets_with_nested_points():
    d = doc(
        p(t("Some context.")),
        p({"type": "text", "text": "AC:", "marks": [{"type": "strong"}]}),
        {"type": "bulletList", "content": [
            li(p(t("Search shows matching products")),
               {"type": "bulletList", "content": [li(p(t("by name"))), li(p(t("by SKU")))]}),
            li(p(t("Empty search shows a hint"))),
        ]},
        h("Notes"),
        {"type": "bulletList", "content": [li(p(t("Not a criterion")))]},
    )
    r = parse_description(d)
    assert r.criteria == ["Search shows matching products (by name; by SKU)",
                          "Empty search shows a hint"]


def test_checkboxes():
    d = doc(h("Acceptance Criteria"), {"type": "taskList", "content": [
        {"type": "taskItem", "attrs": {"state": "TODO"}, "content": [t("Logout button visible")]},
        {"type": "taskItem", "attrs": {"state": "DONE"}, "content": [t("Logout ends session")]},
    ]})
    assert parse_description(d).criteria == ["Logout button visible", "Logout ends session"]


def test_given_when_then_without_heading():
    d = doc(
        p(t("Scenario: login"), {"type": "hardBreak"}, t("Given I am on the login page"),
          {"type": "hardBreak"}, t("When I enter valid credentials"), {"type": "hardBreak"},
          t("Then I see my dashboard")),
        p(t("Given I am logged in"), {"type": "hardBreak"}, t("When I click logout"),
          {"type": "hardBreak"}, t("Then I am back on the login page")),
    )
    r = parse_description(d)
    assert r.source == "gwt"
    assert r.criteria == [
        "Given I am on the login page When I enter valid credentials Then I see my dashboard",
        "Given I am logged in When I click logout Then I am back on the login page",
    ]


def test_plain_text_description_and_out_of_scope():
    text = """Fix the cart.

Acceptance criteria:
- Adding an item updates the badge
- Removing the last item shows "Your cart is empty"

Out of scope:
- Checkout flow

Preview: https://shop-git-fix-cart.vercel.app
Loom: https://www.loom.com/share/0123456789abcdef0123456789abcdef"""
    r = parse_description(text)
    assert r.criteria == ["Adding an item updates the badge",
                          'Removing the last item shows "Your cart is empty"']
    assert r.out_of_scope == ["Checkout flow"]
    assert r.preview_url == "https://shop-git-fix-cart.vercel.app"
    assert r.loom_links == ["https://www.loom.com/share/0123456789abcdef0123456789abcdef"]


def test_fallback_to_all_lists_is_marked_as_guess():
    d = doc(p(t("Do these:")), {"type": "bulletList", "content": [li(p(t("A"))), li(p(t("B")))]})
    r = parse_description(d)
    assert r.criteria == ["A", "B"] and r.guessed and r.source == "all_lists"


def test_empty_description():
    r = parse_description(None)
    assert r.criteria == [] and r.source == "none" and r.preview_url is None


def test_preview_link_mark():
    d = doc(p(t("Preview here", href="https://app-pr-12.netlify.app")), h("AC"),
            {"type": "bulletList", "content": [li(p(t("Works")))]})
    assert parse_description(d).preview_url == "https://app-pr-12.netlify.app"
