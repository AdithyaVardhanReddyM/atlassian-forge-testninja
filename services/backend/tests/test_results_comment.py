"""The comment TestNinja leaves on a work item: a verdict panel, a table of results, a panel per
failure, and the plain version Jira gets if it turns the rich one down."""

import json

from testninja_backend import reports

RUN = {
    "id": "0f8b3c2e-1d2c-4a5b-9c8d-7e6f5a4b3c2d", "issueKey": "PAY-93", "state": "finished",
    "summary": "3 of 4 criteria passed.", "previewUrl": "https://brindlepay.vercel.app",
    "screens": ["ios", "android"], "testAccount": "Maya (test)",
    "startedAt": "2026-12-20T10:00:00+00:00", "finishedAt": "2026-12-20T10:05:02+00:00",
    "createdAt": "2026-12-20T09:59:50+00:00",
    "evidence": {"deviceRecordings": [{"screen": "ios", "device": "iPhone 16 Pro (iOS 26)"},
                                      {"screen": "android", "device": "Pixel 9 (Android 15)"}]},
    "results": [
        {"position": 1, "criterion": "Profile shows the Freeze card switch", "status": "passed",
         "observed": "The switch is under the card.", "startedAt": 4.0, "screen": "ios"},
        {"position": 2, "criterion": "Freezing marks the card as frozen.", "status": "failed",
         "expected": "The card says Frozen", "observed": "It still says **Active**",
         "startedAt": 42.5, "screen": "ios"},
    ],
}


def _all(node, kind):
    found = [node] if isinstance(node, dict) and node.get("type") == kind else []
    for child in node.get("content", []) if isinstance(node, dict) else []:
        found += _all(child, kind)
    return found


def test_rich_comment(monkeypatch):
    monkeypatch.setenv("TESTNINJA_CREDENTIALS_KEY", "a-test-key-for-signing-links-only")
    monkeypatch.setattr("testninja_backend.previews.public_url", lambda: "https://svc")
    doc = reports.adf(RUN, watch="https://svc/watch/x?k=y", asked_by="acc-1")
    panels = _all(doc, "panel")
    assert panels[0]["attrs"]["panelType"] == "error"          # the verdict
    assert panels[1]["attrs"]["panelType"] == "error"          # the failure
    lozenges = [s["attrs"]["text"] for s in _all(doc, "status")]
    assert lozenges == ["FAILED", "PASSED", "FAILED"]
    table = _all(doc, "table")[0]
    assert len(table["content"]) == 3                          # header and two rows
    text = json.dumps(doc, ensure_ascii=False)
    assert "iPhone 16 Pro (iOS 26) and Pixel 9 (Android 15)" in text
    assert "5 min 2 s" in text and "1 of 2 criteria passed" in text
    assert "▶ 0:42" in text and "&c=2" in text
    assert "**" not in text                                    # Markdown marks are dropped
    assert _all(doc, "mention")[0]["attrs"]["id"] == "acc-1"


def test_plain_fallback_keeps_the_old_shape():
    doc = reports.simple_adf(RUN, watch="https://svc/watch/x?k=y")
    assert not _all(doc, "panel") and not _all(doc, "table")
    assert "Watch the recording" in json.dumps(doc)
