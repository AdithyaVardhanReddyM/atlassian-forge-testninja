"""Run lifecycle through the API: start from Jira, runner reports, panel reads, re-run, cancel.

Jira and the Cloud Run launcher are replaced with fakes; the database is the real Neon one.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from test_api import APP_UUID, FakeJwks, make_token  # noqa: F401  (loads .env)

TICKET = {
    "id": "10001", "key": "TN-1", "summary": "Todo list", "type": "Story",
    "criteria": ["Adding a todo shows it", "Completing lowers the counter", "Completed todos vanish"],
    "source": "section", "previewUrl": "https://demo.playwright.dev/todomvc/",
    "outOfScope": ["Editing todos"], "loomLinks": [], "guessed": False,
}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("FORGE_APP_ID", APP_UUID)
    monkeypatch.setenv("TESTNINJA_RUNNER_SECRET", "test-secret")
    from testninja_backend import forge_auth, launcher, main, runs
    monkeypatch.setattr(forge_auth, "_jwks_client", lambda: FakeJwks())
    launched = []

    async def fake_launch(run_id):
        launched.append(run_id)
        return f"local-0-{run_id[:4]}"

    async def fake_ticket(ctx, tokens, key):
        return {**TICKET, "key": key}

    async def no_link(path, minutes=60):
        return f"https://signed.example/{path}" if path else None

    monkeypatch.setattr(launcher, "launch", fake_launch)
    monkeypatch.setattr(launcher, "cancel", lambda e: _noop())
    monkeypatch.setattr(launcher, "signed_url", no_link)
    monkeypatch.setattr(runs, "read_ticket", fake_ticket)
    with TestClient(main.app) as c:
        c.launched = launched
        yield c


async def _noop():
    return None


def forge(client, path, body, installation="inst-runs-test"):
    tok = make_token(app={"id": f"ari:cloud:ecosystem::app/{APP_UUID}",
                          "installationId": installation,
                          "environment": {"type": "DEVELOPMENT"}})
    return client.post(path, json=body, headers={"Authorization": f"Bearer {tok}",
                                                 "x-forge-oauth-system": "sys-token"})


def runner(client, run_id, path="", body=None, token=None):
    from testninja_backend.launcher import run_token
    headers = {"Authorization": f"Bearer {token or run_token(run_id)}"}
    url = f"/runner/runs/{run_id}{path}"
    return client.post(url, json=body, headers=headers) if body is not None else \
        client.get(url, headers=headers)


def test_full_run_lifecycle(client):
    key = f"TN-{uuid.uuid4().hex[:6]}"
    state = forge(client, "/forge/jira/issue-state", {"issueKey": key}).json()
    assert state["latestRun"] is None and len(state["ticket"]["criteria"]) == 3

    r = forge(client, "/forge/jira/runs", {"issueKey": key})
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    assert run["state"] == "queued" and len(run["results"]) == 3
    assert client.launched[-1] == run["id"]

    # A second start while one is active returns the active run.
    again = forge(client, "/forge/jira/runs", {"issueKey": key}).json()
    assert again["alreadyRunning"] and again["run"]["id"] == run["id"]

    # The runner reads its inputs, including the out-of-scope list, and reports.
    assert runner(client, run["id"], token="wrong").status_code == 401
    inputs = runner(client, run["id"]).json()
    assert [c["text"] for c in inputs["criteria"]] == TICKET["criteria"]
    assert inputs["outOfScope"] == ["Editing todos"]
    assert runner(client, run["id"], "/events", {"type": "started", "model": "m"}).json()["ok"]
    runner(client, run["id"], "/events", {
        "type": "result", "position": 1, "status": "passed", "expected": "shows",
        "observed": "Saw 'Buy milk'", "attempts": 1, "startedAt": 0, "judgedAt": 12.5,
        "screenshotPath": "x/criterion-1.png"})

    live = forge(client, "/forge/jira/issue-state", {"issueKey": key}).json()["latestRun"]
    assert live["state"] == "running" and live["statusLine"] == "Testing 1/3"
    assert live["results"][0]["screenshotUrl"] == "https://signed.example/x/criterion-1.png"

    runner(client, run["id"], "/events", {
        "type": "result", "position": 2, "status": "failed", "expected": "2 left",
        "observed": "Still 3 items left", "attempts": 2, "startedAt": 12.5, "judgedAt": 30})
    runner(client, run["id"], "/events", {
        "type": "finished", "usage": {"modelCalls": 9, "costUsd": 0.04, "browserActions": 21},
        "evidence": {"recordingPath": "x/recording.webm", "recordingSeconds": 44.0,
                     "consoleErrors": [{"kind": "console.error", "text": "boom"}],
                     "notTested": [{"what": "Settings page", "why": "not in scope"}]}})

    done = forge(client, "/forge/jira/issue-state", {"issueKey": key}).json()["latestRun"]
    assert done["state"] == "finished"
    assert [r["status"] for r in done["results"]] == ["passed", "failed", "could_not_verify"]
    assert done["summary"].startswith("1 of 3 criteria passed, 1 failed, 1 could not be verified")
    assert done["evidence"]["recordingUrl"].endswith("x/recording.webm")
    whats = [n["what"] for n in done["evidence"]["notTested"]]
    assert whats == ["Editing todos", "Settings page"]
    assert done["costUsd"] == 0.04

    # Re-run failed only tests just the failed and unverified criteria.
    rerun = forge(client, "/forge/jira/runs", {"issueKey": key, "mode": "rerun_failed"}).json()
    assert [r["criterion"] for r in rerun["run"]["results"]] == TICKET["criteria"][1:]

    cancelled = forge(client, "/forge/jira/runs/cancel", {"runId": rerun["run"]["id"]}).json()
    assert cancelled["run"]["state"] == "cancelled"
    assert {r["status"] for r in cancelled["run"]["results"]} == {"not_tested"}
    # A runner still going after cancel is told to stop.
    assert runner(client, rerun["run"]["id"], "/events",
                  {"type": "started"}).json() == {"cancelled": True}

    history = forge(client, "/forge/jira/issue-state", {"issueKey": key}).json()["history"]
    assert len(history) == 1 and history[0]["id"] == run["id"]


def test_other_installation_cannot_read_run(client):
    key = f"TN-{uuid.uuid4().hex[:6]}"
    run = forge(client, "/forge/jira/runs", {"issueKey": key}).json()["run"]
    r = forge(client, "/forge/jira/runs/get", {"runId": run["id"]}, installation="inst-other")
    assert r.status_code == 404
    forge(client, "/forge/jira/runs/cancel", {"runId": run["id"]})


def test_missing_preview_is_a_clear_error(client, monkeypatch):
    from testninja_backend import runs

    async def no_preview(ctx, tokens, key):
        return {**TICKET, "key": key, "previewUrl": None}

    monkeypatch.setattr(runs, "read_ticket", no_preview)
    r = forge(client, "/forge/jira/runs", {"issueKey": f"TN-{uuid.uuid4().hex[:6]}"})
    assert r.status_code == 400 and "preview" in r.text.lower()


def test_summary_sentences():
    from testninja_backend.summary import summary_sentence
    assert summary_sentence([]) == "Nothing tested."
    assert summary_sentence([{"status": "passed"}] * 3) == "3 of 3 criteria passed."
    assert summary_sentence([{"status": "could_not_verify", "blocker": "Feature flag off. More"}]) \
        == "Nothing could be verified (Feature flag off)."
    mixed = [{"status": "passed"}] * 4 + [{"status": "failed"},
                                          {"status": "could_not_verify", "blocker": "login failed"}]
    assert summary_sentence(mixed) == \
        "4 of 6 criteria passed, 1 failed, 1 could not be verified (login failed)."
