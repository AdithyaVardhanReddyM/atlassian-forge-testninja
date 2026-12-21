"""Offline regression checks for the install guide and first-run fixtures."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from testninja_backend import main, pullrequests
from testninja_backend.criteria import parse_description
from testninja_backend.forge_auth import ForgeContext
from testninja_backend.sample import SAMPLE_ACCOUNT, SAMPLE_URL, TICKETS, ticket_adf


def test_install_pages_are_public_and_keep_distribution_links_private():
    client = TestClient(main.app)
    for path in ("/", "/privacy", "/terms", "/support"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert "signature=" not in response.text
    guide = client.get("/").text
    assert SAMPLE_URL in guide
    assert SAMPLE_ACCOUNT["label"] in guide
    assert SAMPLE_ACCOUNT["password"] not in guide
    assert client.get("/assets/testninja-icon-64.png").status_code == 200


def test_sample_descriptions_round_trip_through_the_real_panel_parser():
    assert len(TICKETS) == 4
    for ticket in TICKETS:
        doc = ticket_adf(ticket)
        parsed = parse_description(doc)
        assert parsed.criteria == ticket["criteria"]
        assert parsed.preview_url == ticket.get("preview", SAMPLE_URL)
        assert not parsed.guessed
        assert "seeded bug" not in str(doc)
    search = next(t for t in TICKETS if t["summary"] == "Search tasks by title")
    assert search["preview"] != SAMPLE_URL
    assert "PLAN" in search["criteria"][1]
    assert SAMPLE_ACCOUNT["login_url"] is None  # Sign in on each build's own origin.


def test_unavailable_workspace_does_not_reassign_pull_requests(monkeypatch):
    conn = Mock()
    conn.execute = AsyncMock(return_value=Mock(rowcount=0))

    @asynccontextmanager
    async def connection():
        yield conn

    monkeypatch.setattr(pullrequests.db, "pool", Mock(connection=connection))
    ctx = ForgeContext("jira-test", "PRODUCTION", None, None, "user", "testninja-settings", {})
    with pytest.raises(HTTPException) as error:
        asyncio.run(pullrequests.bitbucket_link(
            pullrequests.LinkWorkspace(installationId="bb-test"), ctx))
    assert error.value.status_code == 409
    conn.execute.assert_awaited_once()
    assert "PRODUCTION" in conn.execute.await_args.args[1]
