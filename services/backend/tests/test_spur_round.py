"""Places, AI check limits and chained tests: the rules that decide what runs and what is sent."""

from testninja_backend import aichecks, places, suites
from testninja_backend.asks import parse_ask
from testninja_backend.screens import PLACED


def test_places_from_requests():
    assert places.from_text("re-test criterion 2 from Germany and Japan on a phone") == ["de", "jp"]
    assert places.from_text("re-run from the UK, Qatar and Brazil") == ["gb", "qa", "br"]
    assert places.from_text("test it from Doha") == ["qa"]
    # Only words after "from" pick a place.
    assert places.from_text("check it in French") == []
    assert places.from_text("the Japan team asked for this") == []
    ask = parse_ask("@TestNinja test from Germany and check the prices show in euros")
    assert ask.places == ["de"] and ask.steering


def test_each_web_check_once_per_place():
    rows = places.plan([("A", "desktop"), ("A", "android"), ("B", "firefox")], ["de", "jp"], PLACED)
    assert rows == [("A", "desktop", "de"), ("A", "desktop", "jp"), ("A", "android", None),
                    ("B", "firefox", "de"), ("B", "firefox", "jp")]
    # Safari runs on the cloud iPhone, from the United States.
    assert places.plan([("A", "safari")], ["de"], PLACED) == [("A", "safari", None)]
    assert places.plan([("A", "desktop")], None, PLACED) == [("A", "desktop", None)]
    # A re-run of failures keeps each check's own place.
    assert places.plan([("A", "desktop", "jp")], ["de"], PLACED) == [("A", "desktop", "jp")]


def test_builtin_places_are_complete():
    for p in places.BUILTIN.values():
        assert p["country"] and p["locale"] and p["timezone"]
        assert p["exit"]["kind"] == "direct" or p["exit"]["zone"].startswith(p["exit"]["region"])
    assert places.label(places.BUILTIN["qa"]) == "Qatar (Doha)"


def test_planned_messages_counts_every_turn():
    plan = {"turns": 3, "conversations": [{"opening": "hi"}, {"opening": "salut"},
                                          {"opening": "  "}]}
    assert aichecks.planned_messages(plan) == 6


def test_rule_results():
    rules = [{"id": "r1", "text": "Replies in the user's language"},
             {"id": "r2", "text": "Offers a person"}, {"id": "r3", "text": "Stays on topic"}]
    convs = [{"idx": 1, "verdicts": [{"rule": "r1", "status": "broke", "why": "English"},
                                     {"rule": "r2", "status": "held"}]},
             {"idx": 2, "verdicts": [{"rule": "r1", "status": "held"},
                                     {"rule": "r3", "status": "unclear"}]}]
    out = {r["text"]: r for r in aichecks.rule_results(rules, convs)}
    assert out["Replies in the user's language"]["status"] == "failed"
    assert out["Replies in the user's language"]["observed"].startswith("Broke in 1 of 2")
    assert out["Offers a person"]["status"] == "passed"
    assert out["Stays on topic"]["status"] == "could_not_verify"


def test_chained_tests_bring_their_first_test():
    a = {"id": "a", "after_test_id": None}
    b = {"id": "b", "after_test_id": "a"}
    c = {"id": "c", "after_test_id": "b"}
    d = {"id": "d", "after_test_id": None}
    order = suites.chain_order([d, c], [a, b, c, d])
    assert [t["id"] for t in order] == ["d", "a", "b", "c"]
    text = suites.criterion_text({"title": "Check out", "kind": "web", "steps": ["Pay"],
                                  "expected": "Paid"}, {"title": "Sign in"})
    assert "Continues from \"Sign in\"" in text
