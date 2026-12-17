"""The polish round: chat notifications, the section added to Confluence pages, the Bitbucket
pull request card's target, and pasted TestNinja links in Confluence."""

import pytest

from testninja_backend import bbcard, notify, pageadd
from testninja_backend.confluence_routes import SHARE_LINK, WATCH_LINK
from testninja_backend.forge_auth import ForgeContext


def test_only_known_chat_hosts():
    assert notify.kind_of("https://hooks.slack.com/services/T0/B0/xyz") == "slack"
    assert notify.kind_of("https://chat.googleapis.com/v1/spaces/A/messages?key=k&token=t") == "google_chat"
    assert notify.kind_of("https://acme.webhook.office.com/webhookb2/abc") == "teams"
    assert notify.kind_of("https://prod-12.westus.logic.azure.com:443/workflows/1") == "teams"
    # Anything else is refused, so the setting cannot point the service at another address.
    assert notify.kind_of("http://hooks.slack.com/services/x") is None
    assert notify.kind_of("https://hooks.slack.com.evil.example/x") is None
    assert notify.kind_of("https://evil.example/hooks.slack.com") is None
    assert notify.kind_of("https://user:pw@hooks.slack.com/services/x") is None
    assert notify.kind_of("https://hooks.slack.com:8443/services/x") is None
    assert notify.hint("https://hooks.slack.com/services/T0/B0/abcdef123456") == "hooks.slack.com/…123456"


def test_one_message_per_change():
    failed = {"status": "Failed", "approval": "Awaiting approval"}
    passed = {"status": "Passed", "approval": "Awaiting approval"}
    approved = {"status": "Passed", "approval": "Approved"}
    assert notify.event_of(None, failed) == "failed"
    assert notify.event_of(failed, failed) is None              # still failing: no new message
    assert notify.event_of(failed, passed) == "awaiting"
    assert notify.event_of(passed, passed) is None
    assert notify.event_of(passed, approved) == "approved"
    assert notify.event_of(approved, approved) is None
    assert notify.event_of(approved, {"status": "Passed", "approval": "Changes requested"}) == "changes"
    assert notify.event_of(None, {"status": "Passed", "approval": "No pull request"}) is None
    assert notify.event_of(None, {"status": "Testing", "approval": "Awaiting approval"}) is None


ITEM = {"key": "KAN-2", "summary": "Add tasks with a priority", "sentence": "2 of 3 passed, 1 failed.",
        "reason": "TestNinja: 1 criterion failed.", "url": "https://x.atlassian.net/browse/KAN-2",
        "prUrl": "https://bitbucket.org/a/b/pull-requests/2", "watchUrl": None}


def test_messages_per_service():
    slack = notify.message("slack", "failed", ITEM)
    assert slack["text"].endswith("KAN-2 failed testing")
    assert [b["text"]["text"] for b in slack["blocks"][1]["elements"]] == ["Open in Jira", "Open the pull request"]
    teams = notify.message("teams", "approved", ITEM)
    card = teams["attachments"][0]["content"]
    assert card["type"] == "AdaptiveCard" and card["actions"][0]["url"] == ITEM["url"]
    chat = notify.message("google_chat", "changes", ITEM)
    assert chat["cardsV2"][0]["card"]["header"]["title"].endswith("Changes requested on KAN-2")
    # Slack's own markup characters are escaped.
    assert "&lt;b&gt;" in notify.message("slack", "failed", {**ITEM, "summary": "<b>"})["blocks"][0]["text"]["text"]


def test_section_added_to_a_page():
    run = {"issueKey": "KAN-2", "createdAt": "2026-12-17T10:00:00+00:00", "screens": ["desktop", "phone"],
           "commit": "9f2c1ab7e1", "summary": "2 of 3 criteria passed, 1 failed.",
           "watchUrl": "https://svc/watch/r1?k=x",
           "results": [{"position": 1, "number": 1, "criterion": "Adds a task", "status": "passed", "screen": "desktop"},
                       {"position": 2, "number": 2, "criterion": "Counts open tasks", "status": "failed",
                        "screen": "phone", "observed": "Still said 4 open"}]}
    shots = {2: {"fileId": "f1", "collection": "contentId-9", "width": 800, "height": 600}}
    adf = pageadd.build_section(run, "https://x.atlassian.net", shots, (4, "ws/repo"))
    kinds = [n["type"] for n in adf]
    assert kinds[:2] == ["rule", "heading"] and "table" in kinds and "mediaSingle" in kinds
    text = str(adf)
    assert "pull request #4 in ws/repo" in text and "commit 9f2c1ab" in text
    assert "Still said 4 open" in text and "Watch the recording" in text
    table = next(n for n in adf if n["type"] == "table")
    assert len(table["content"][0]["content"]) == 5   # several screens: a Screen column


def _ctx(product="bitbucket", extension=None):
    return ForgeContext(installation_id="bb-1", environment_type="DEVELOPMENT", cloud_id=None,
                        site_url=None, account_id="acc", module_key="testninja-bb-card",
                        claims={"context": {"extension": extension or {}}}, product=product)


def test_card_reads_the_signed_pull_request():
    ctx = _ctx(extension={"repository": {"uuid": "{abc}"}, "pullRequest": {"id": 4}})
    assert bbcard._signed_target(ctx) == ("{abc}", 4)
    assert bbcard._norm("abc") == "{abc}" and bbcard._norm("{abc}") == "{abc}"


def test_card_refuses_other_products_and_repositories():
    import asyncio

    from fastapi import HTTPException
    with pytest.raises(HTTPException) as err:
        asyncio.run(bbcard._find(None, _ctx(product="jira"),
                                 bbcard.CardRequest(repository="{a}", pullRequest=1)))
    assert err.value.status_code == 403
    ctx = _ctx(extension={"repository": {"uuid": "{abc}"}, "pullRequest": {"id": 4}})
    with pytest.raises(HTTPException) as err:
        asyncio.run(bbcard._find(None, ctx, bbcard.CardRequest(repository="{other}", pullRequest=4)))
    assert err.value.status_code == 403


def test_pasted_links():
    assert SHARE_LINK.search("https://svc/share/AbC_123-xyzXYZ0123456789").group(1) == "AbC_123-xyzXYZ0123456789"
    assert WATCH_LINK.search("https://svc/watch/0f8b3c2e-1d2c-4a5b-9c8d-7e6f5a4b3c2d?k=x&c=2").group(1) \
        == "0f8b3c2e-1d2c-4a5b-9c8d-7e6f5a4b3c2d"
    assert SHARE_LINK.search("https://svc/share/short") is None
