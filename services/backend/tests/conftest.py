"""Shared test setup.

After a run or a review the backend writes to Jira and Confluence in the background (work item
fields and property, development panel builds, bug comments, report pages). Tests use fake site
tokens, so those writes are switched off here unless a test calls them itself.
"""

import pytest


@pytest.fixture(autouse=True)
def no_background_writes(monkeypatch):
    from testninja_backend import devpanel, followups, workitems

    async def nothing(*_a, **_k):
        return None

    monkeypatch.setattr(workitems, "later", lambda *_a, **_k: None)
    monkeypatch.setattr(devpanel, "later", lambda *_a, **_k: None)
    monkeypatch.setattr(followups, "on_run_finished", nothing)
