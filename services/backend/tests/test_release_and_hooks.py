"""Release write-ups, the Jira Automation webhook kind, and what agents read about a suite run."""

from datetime import UTC, datetime

from testninja_backend import notify
from testninja_backend.suites import release_line


def test_release_line_says_what_where_and_what_did_not_pass():
    out = {"suite": "Release smoke test", "status": "Failed", "passed": 3, "failed": 1,
           "notVerified": 1, "total": 5, "address": "https://staging.movelark.app/",
           "tests": [{"name": "Book a class", "status": "passed"},
                     {"name": "Cancel 12 hours ahead", "status": "failed"},
                     {"name": "Join a waitlist", "status": "could_not_verify"}],
           "watchUrl": "https://svc/watch/r1?k=x"}
    line = release_line(out, datetime(2026, 12, 20, 20, 17, tzinfo=UTC))
    assert line.startswith("TestNinja · Release smoke test: ❌ Failed, 3 of 5 passed, 1 failed, "
                           "1 not verified on staging.movelark.app (20 Dec 2026, 20:17 UTC).")
    assert "Not passing: Cancel 12 hours ahead; Join a waitlist." in line
    assert line.endswith("Recording: https://svc/watch/r1?k=x")


def test_release_line_passing():
    out = {"suite": "Smoke", "status": "Passed", "passed": 5, "failed": 0, "notVerified": 0,
           "total": 5}
    assert release_line(out, datetime(2026, 12, 20, 9, 5, tzinfo=UTC)) == \
        "TestNinja · Smoke: ✅ Passed, 5 of 5 passed (20 Dec 2026, 09:05 UTC)."


def test_automation_webhooks_are_their_own_kind():
    assert notify.kind_of("https://api-private.atlassian.com/automation/webhooks/jira/a/1/2") \
        == "automation"
    assert notify.kind_of("https://automation.atlassian.com/pro/hooks/abc") == "automation"
    # Only the Automation webhook path on those hosts, never anything else there.
    assert notify.kind_of("https://api-private.atlassian.com/graphql") is None
    assert notify.kind_of("https://hooks.slack.com/services/T/B/x") == "slack"
    assert notify.sealed_parts("https://a/b\nsecret") == ("https://a/b", "secret")
    assert notify.sealed_parts("https://hooks.slack.com/x") == ("https://hooks.slack.com/x", None)
    sample = notify.sample_finished("https://acme.atlassian.net")
    assert sample["data"]["status"] == "Passed" and sample["issues"] == []
