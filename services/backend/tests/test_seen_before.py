"""Seen before matches on the analysis's cause event, which stays the same across runs while
the written headline changes."""
from testninja_backend.analysis import _cause


def ev(kind, title, role="cause"):
    return {"events": [{"kind": "note", "title": "looked around", "role": "effect"},
                       {"kind": kind, "title": title, "role": role}]}


def test_cause_ignores_host_and_keeps_status():
    a = _cause(ev("request", "POST /api/invoices/preview answered 500"))
    b = _cause(ev("request", "POST https://app-git-x.vercel.app/api/invoices/preview answered 500"))
    c = _cause(ev("request", "POST /api/invoices/preview answered 404"))
    assert a == b == "request: post /api/invoices/preview answered 500"
    assert a != c


def test_cause_skips_notes_and_unmarked_events():
    assert _cause(ev("note", "The app crashed")) == ""
    assert _cause(ev("request", "GET /api/x answered 500", role="effect")) == ""
    assert _cause({}) == ""
