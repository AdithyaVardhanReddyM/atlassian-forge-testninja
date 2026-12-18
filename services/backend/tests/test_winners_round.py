"""Ideas from the Codegeist 2025 winners: the pure parts (no database, no model)."""

from testninja_backend import charts, questions, specdrift
from testninja_backend.criteria import by_hand, parse_description
from testninja_backend.summary import summary_sentence

WAIT = "Waiting for a person to check this by hand"


def _doc(*items: str) -> dict:
    return {"type": "doc", "version": 1, "content": [
        {"type": "heading", "attrs": {"level": 3},
         "content": [{"type": "text", "text": "Acceptance criteria"}]},
        {"type": "bulletList", "content": [
            {"type": "listItem", "content": [{"type": "paragraph", "content": [
                {"type": "text", "text": t}]}]} for t in items]}]}


def test_by_hand_mark_is_read_and_removed():
    assert by_hand("[by hand] The confirmation email arrives") == (
        "The confirmation email arrives", True)
    assert by_hand("(manual): Payment shows in Stripe") == ("Payment shows in Stripe", True)
    assert by_hand("Search finds Milk") == ("Search finds Milk", False)
    parsed = parse_description(_doc("Search finds Milk", "[By hand] The email arrives"))
    assert parsed.criteria == ["Search finds Milk", "The email arrives"]
    assert parsed.by_hand == ["The email arrives"]
    assert parsed.to_dict()["byHand"] == ["The email arrives"]


def test_summary_counts_checks_waiting_for_a_person():
    assert summary_sentence([{"status": "passed"}, {"status": "could_not_verify",
                                                     "blocker": WAIT}]) == \
        "1 of 2 criteria passed, 1 waiting for a person to check by hand."
    assert summary_sentence([{"status": "could_not_verify", "blocker": WAIT}]) == \
        "1 waiting for a person to check by hand."
    # Other unverified checks still name their blocker.
    out = summary_sentence([{"status": "passed"}, {"status": "could_not_verify",
                                                   "blocker": "Feature flag off"},
                            {"status": "could_not_verify", "blocker": WAIT}])
    assert "1 could not be verified (Feature flag off)" in out
    assert out.endswith("1 waiting for a person to check by hand.")


def test_replies_to_a_question():
    assert questions.YES.match("yes")
    assert questions.YES.match("Looks good, go ahead")
    assert questions.YES.match("@TestNinja sure")
    assert not questions.YES.match("no, the second one is wrong")
    lines = "Use these:\n- Search finds Milk\n2. Sorting keeps High first"
    found = [m.group(1) for ln in lines.splitlines() if (m := questions.LIST_LINE.match(ln))]
    assert found == ["Search finds Milk", "Sorting keeps High first"]
    assert questions.SECRETISH.search("password: hunter2")
    assert questions.SIGN_IN.search("Redirected to the sign-in page")
    assert not questions.SIGN_IN.search("The button is grey")


def test_who_is_asked():
    ticket = {"assignee": {"accountId": "a1"}, "reporter": {"accountId": "r1"}}
    assert questions.who_to_ask(ticket, "u9") == "u9"
    assert questions.who_to_ask(ticket, None) == "a1"
    assert questions.who_to_ask({"reporter": {"accountId": "r1"}}, None) == "r1"
    # An app or automation started it: ask a person on the work item instead.
    assert questions.who_to_ask(ticket, "557058:f58131cb") == "a1"


def test_question_comment_mentions_and_lists_the_draft():
    adf = questions.question_adf({"issue_key": "KAN-9", "kind": "criteria", "asked_of": "a1",
                                  "draft": {"criteria": ["One", "Two"]}})
    first = adf["content"][0]["content"]
    assert first[0] == {"type": "mention", "attrs": {"id": "a1"}}
    assert adf["content"][1]["type"] == "orderedList"
    sign = questions.question_adf({"issue_key": "KAN-9", "kind": "sign_in", "asked_of": None,
                                   "draft": {"role": "an admin"}, "detail": "Sign-in page"},
                                  form_url="https://x/provide/t")
    text = str(sign)
    assert "https://x/provide/t" in text and "Don't post passwords" in text
    assert "Sign-in page" in text  # the run's own words, when they add something
    plain = str(questions.question_adf(
        {"issue_key": "KAN-9", "kind": "sign_in", "asked_of": None,
         "draft": {"blocked": "5 checks"}, "detail": "needs a signed-in test account"}))
    assert "I couldn't do 5 checks on KAN-9" in plain and "needs a signed-in" not in plain
    wrong = str(questions.question_adf(
        {"issue_key": "KAN-9", "kind": "sign_in", "asked_of": None,
         "draft": {"blocked": "2 checks", "accountId": "x", "accountLabel": "Riley"},
         "detail": "sign-in rejects test account"}, form_url="https://x/provide/t"))
    assert "did not accept the sign-in for Riley" in wrong and "correct the username" in wrong
    assert questions.UNTRUSTED.search("Preview sign-in host is not a trusted address")
    assert not questions.UNTRUSTED.search("sign-in rejects the test account")


def test_inline_comment_anchor_must_be_page_text():
    adf = {"type": "doc", "content": [
        {"type": "paragraph", "content": [
            {"type": "text", "text": "Search is case-sensitive, so "},
            {"type": "text", "text": "Milk", "marks": [{"type": "strong"}]},
            {"type": "text", "text": " and milk are different tasks."}]},
        {"type": "paragraph", "content": [
            {"type": "text", "text": "Archived tasks never appear in search results."}]}]}
    assert specdrift.selection(adf, "Archived tasks never appear in search results.") == (
        "Archived tasks never appear in search results.", 1)
    # Spans bold text: cut to the longest plain part that is in the quote.
    sel = specdrift.selection(adf, "Search is case-sensitive, so Milk and milk are different tasks.")
    assert sel == ("and milk are different tasks.", 1)
    assert specdrift.selection(adf, "Nothing like this is on the page") is None


def test_chart_link_round_trip(monkeypatch):
    monkeypatch.setenv("TESTNINJA_PUBLIC_URL", "https://tn.example")
    monkeypatch.setenv("TESTNINJA_CREDENTIALS_KEY", "a-test-key-for-signing-links-only")
    from testninja_backend import sharing
    sharing._key.cache_clear()
    url = charts.chart_url("stack", {"title": "Checks", "labels": ["12/01"], "passed": [3],
                                     "failed": [1]})
    assert url.startswith("https://tn.example/chart/stack.png?d=")
    png = charts.draw({"k": "stack", "title": "Checks", "labels": ["12/01", "12/02"],
                       "passed": [3, 4], "failed": [1, 0]})
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    png = charts.draw({"k": "bars", "title": "Pass rate", "labels": ["a"], "values": [80],
                       "unit": "%"})
    assert png[:4] == b"\x89PNG"


def test_reply_sign_off_gets_its_own_line():
    from testninja_backend.customers import signed
    assert signed("It is fixed. You'll see it soon. The support team") == \
        "It is fixed. You'll see it soon.\n\nThe support team"
    assert signed("Fixed.\n\nThe support team") == "Fixed.\n\nThe support team"
    assert signed("No sign-off.") == "No sign-off."
    assert signed("  ") is None
