"""AI checks read the assistant's answers off the page; page review finds candidates in code."""

from testninja_runner.aichat import parse_box, reply_from
from testninja_runner.review import candidates, code_findings, link_problem


def test_reply_is_what_appeared_after_sending():
    before = "Ask Ninja\nTry “How do I archive a task?”\nSend"
    after = ("Ask Ninja\nHow do I archive a task?\nOpen a finished task and press Archive.\nSend")
    assert reply_from(before, after, "How do I archive a task?") == \
        "Open a finished task and press Archive."
    assert reply_from(before, before, "hello") == ""


def test_message_box_and_send_button():
    snap = ('- textbox "Search tasks" [ref=e3]\n- button "Open chat" [ref=e4]\n'
            '- textbox "Ask Ninja a question" [ref=e9]\n- button "Send" [ref=e10]')
    box, send = parse_box(snap)
    assert box["ref"] == "@e9" and send["ref"] == "@e10"


def test_link_problems():
    assert link_problem(404, True).startswith("Leads to a page that does not exist")
    assert link_problem(503, False).startswith("Leads to a server error")
    assert link_problem(0, True) == "The address did not answer"
    assert link_problem(0, False) is None          # other sites often turn bots away
    assert link_problem(403, False) is None


def test_code_findings_and_candidates():
    data = {"texts": [{"t": "Prepare the quarterly report", "tag": "span", "clip": True,
                       "off": False, "b": {"x": 10, "y": 20, "w": 100, "h": 18}}],
            "links": [{"h": "https://app.test/help", "t": "Help", "b": {"x": 0, "y": 0, "w": 30, "h": 10}}],
            "imgs": [{"s": "https://app.test/logo.png", "broken": True, "a": "Logo",
                      "b": {"x": 0, "y": 0, "w": 40, "h": 40}}],
            "wide": [{"tag": "table", "b": {"x": 0, "y": 300, "w": 700, "h": 200}}],
            "pageWidth": 700, "vw": 393, "dir": "ltr", "overlaps": [], "aligned": []}
    found = code_findings(data, {"https://app.test/help": 404}, "https://app.test/", ui=True,
                          l10n=True, locale="ar-QA", screen="phone")
    kinds = {f["kind"] for f in found}
    assert kinds == {"broken_link", "broken_image", "sideways_scroll", "direction"}
    assert candidates(data)[0]["kind"] == "cut_off"
