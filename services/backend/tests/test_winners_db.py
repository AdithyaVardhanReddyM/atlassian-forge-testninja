"""The winners round against the real database: questions (with the one-time sign-in form) and
checks for a person, through the API. Jira, the model and the launcher are fakes."""

import uuid

import pytest
from fastapi.testclient import TestClient

from test_api import APP_UUID, FakeJwks, make_token  # noqa: F401  (loads .env)

INSTALLATION = "inst-winners-test"


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("FORGE_APP_ID", APP_UUID)
    monkeypatch.setenv("TESTNINJA_RUNNER_SECRET", "test-secret")
    from testninja_backend import (forge_auth, launcher, main, notify, questions, reports,
                                   runs)
    monkeypatch.setattr(forge_auth, "_jwks_client", lambda: FakeJwks())
    posted, launched = [], []

    async def fake_launch(run_id):
        launched.append(run_id)
        return "local"

    async def fake_comment(installation_id, key, body):
        posted.append((key, body))
        return "c1"

    async def nothing(*_a, **_k):
        return None

    async def no_link(path, minutes=60):
        return None

    monkeypatch.setattr(launcher, "launch", fake_launch)
    monkeypatch.setattr(launcher, "signed_url", no_link)
    monkeypatch.setattr(reports, "post_comment", fake_comment)
    monkeypatch.setattr(notify, "send", nothing)
    with TestClient(main.app) as c:
        c.posted, c.launched = posted, launched
        c.questions, c.runs = questions, runs
        yield c


def forge(client, path, body):
    tok = make_token(app={"id": f"ari:cloud:ecosystem::app/{APP_UUID}",
                          "installationId": INSTALLATION,
                          "environment": {"type": "DEVELOPMENT"}})
    return client.post(path, json=body, headers={"Authorization": f"Bearer {tok}",
                                                 "x-forge-oauth-system": "sys-token",
                                                 "x-forge-oauth-user": "user-token"})


def ticket(key, criteria, by_hand=()):
    return {"id": "1", "key": key, "summary": "Settings", "type": "Story", "criteria": criteria,
            "byHand": list(by_hand), "source": "section" if criteria else "none",
            "previewUrl": "https://app.example.com", "outOfScope": [], "loomLinks": [],
            "guessed": False, "context": "", "assignee": {"accountId": "acc-assignee"},
            "reporter": {"accountId": "acc-reporter"}, "projectType": "software"}


def test_checks_for_a_person(client, monkeypatch):
    key = f"WIN-{uuid.uuid4().hex[:6]}"
    crit = ["Settings shows the name", "The confirmation email arrives"]

    async def fake_ticket(ctx, tokens, k):
        return ticket(k, crit, by_hand=["The confirmation email arrives"])
    monkeypatch.setattr(client.runs, "read_ticket", fake_ticket)

    run = forge(client, "/forge/jira/runs", {"issueKey": key}).json()["run"]
    by_hand = [r for r in run["results"] if r["byPerson"]]
    assert len(by_hand) == 1 and by_hand[0]["status"] == "could_not_verify"
    # The browser gets only its own check.
    from testninja_backend.launcher import run_token
    inputs = client.get(f"/runner/runs/{run['id']}",
                        headers={"Authorization": f"Bearer {run_token(run['id'])}"}).json()
    assert [c["text"] for c in inputs["criteria"]] == ["Settings shows the name"]
    client.post(f"/runner/runs/{run['id']}/events", json={
        "type": "result", "position": 1, "status": "passed", "observed": "ok"},
        headers={"Authorization": f"Bearer {run_token(run['id'])}"})
    client.post(f"/runner/runs/{run['id']}/events", json={"type": "finished", "usage": {}},
                headers={"Authorization": f"Bearer {run_token(run['id'])}"})
    state = forge(client, "/forge/jira/issue-state", {"issueKey": key}).json()["latestRun"]
    assert state["summary"] == "1 of 2 criteria passed, 1 waiting for a person to check by hand."
    # A problem needs a note; "it works" passes the check.
    pos = by_hand[0]["position"]
    bad = forge(client, "/forge/jira/person-checks/done",
                {"runId": run["id"], "position": pos, "outcome": "problem"})
    assert bad.status_code == 400
    ok = forge(client, "/forge/jira/person-checks/done",
               {"runId": run["id"], "position": pos, "outcome": "works"})
    assert ok.status_code == 200, ok.text
    state = forge(client, "/forge/jira/issue-state", {"issueKey": key}).json()["latestRun"]
    assert state["summary"] == "2 of 2 criteria passed."
    assert next(r for r in state["results"] if r["position"] == pos)["checkedBy"]


def test_no_criteria_asks_and_the_panel_answer_starts_the_run(client, monkeypatch):
    key = f"WIN-{uuid.uuid4().hex[:6]}"
    have = {"criteria": []}

    async def site_ticket(installation_id, k):
        return ticket(k, have["criteria"])

    async def draft(installation_id, t):
        return ["Opening Settings shows the name", "Saving keeps the change"]

    async def written(installation_id, k, criteria, token=None):
        have["criteria"] = criteria
        return True
    monkeypatch.setattr(client.runs, "site_ticket", site_ticket)
    monkeypatch.setattr(client.questions, "draft_criteria", draft)
    monkeypatch.setattr(client.questions, "write_criteria", written)

    from testninja_backend.asks import Ask
    from testninja_backend.jira_agent import AskedInstead, start_for_work_item
    with pytest.raises(AskedInstead):
        client.portal.call(lambda: start_for_work_item(
            INSTALLATION, key, Ask(), asked_by="acc-human", asked="Asked by ",
            trigger="comment"))
    assert client.posted and client.posted[-1][0] == key
    mention = client.posted[-1][1]["content"][0]["content"][0]
    assert mention == {"type": "mention", "attrs": {"id": "acc-human"}}

    q = forge(client, "/forge/jira/issue-state", {"issueKey": key})
    question = q.json()["question"] if q.status_code == 200 else None
    if question is None:          # issue-state reads the ticket through Forge; ask the table
        async def find():
            from testninja_backend import db
            async with db.pool.connection() as conn:
                return await client.questions.for_issue(conn, INSTALLATION, key)
        question = client.portal.call(find)
    assert question["kind"] == "criteria" and len(question["draft"]["criteria"]) == 2
    res = forge(client, "/forge/jira/questions/answer",
                {"questionId": question["id"], "criteria": question["draft"]["criteria"]})
    assert res.status_code == 200, res.text
    assert have["criteria"] == question["draft"]["criteria"]
    assert client.launched, "answering starts the run"
    again = forge(client, "/forge/jira/questions/answer",
                  {"questionId": question["id"], "criteria": ["x"]})
    assert again.status_code == 409


def test_one_time_sign_in_form(client, monkeypatch):
    key = f"WIN-{uuid.uuid4().hex[:6]}"
    resumed = []

    async def fake_resume(q, *, test_account_id=None, preview=None):
        resumed.append(test_account_id)
        return "Testing the blocked checks again."
    monkeypatch.setattr(client.questions, "resume", fake_resume)
    # Make the site exist (the form joins installations).
    forge(client, "/forge/jira/welcome", {})
    q = client.portal.call(lambda: client.questions.ask(
        INSTALLATION, key, "sign_in", ticket=ticket(key, ["x"]), detail="Sign-in page",
        draft={"role": "an admin", "blocked": "2 checks"}, resume={"via": "work_item"}))
    body = str(client.posted[-1][1])
    token = body.split("/provide/")[1].split("'")[0].split('"')[0]
    page = client.get(f"/provide/{token}")
    assert page.status_code == 200 and "Add a sign-in for TestNinja" in page.text
    assert "an admin" in page.text and q["kind"] == "sign_in"
    saved = client.post(f"/provide/{token}", data={
        "label": "Admin", "username": "admin@example.com", "password": "not-a-real-one",
        "login_url": "", "notes": ""})
    assert saved.status_code == 200 and "Saved" in saved.text
    assert resumed and resumed[0]
    # The link works once.
    assert client.get(f"/provide/{token}").status_code == 404
    assert client.post(f"/provide/{token}", data={"username": "a", "password": "b"}
                       ).status_code == 404
    # The app rejected that account: the next question's form corrects it, no second account.
    account = resumed[0]
    q2 = client.portal.call(lambda: client.questions.ask(
        INSTALLATION, key, "sign_in", ticket=ticket(key, ["x"]), detail="Wrong password",
        draft={"role": "an admin", "blocked": "2 checks", "accountId": account,
               "accountLabel": "Admin"}, resume={"via": "work_item"}))
    assert q2["id"] != q["id"]
    assert "did not accept the sign-in for Admin" in str(client.posted[-1][1])
    token2 = str(client.posted[-1][1]).split("/provide/")[1].split("'")[0].split('"')[0]
    page = client.get(f"/provide/{token2}")
    assert "Correct a sign-in" in page.text and 'value="admin@example.com"' in page.text
    before = forge(client, "/forge/settings/accounts/list", {}).json()["accounts"]
    fixed = client.post(f"/provide/{token2}", data={
        "label": "Admin", "username": "admin2@example.com", "password": "another-fake",
        "login_url": "", "notes": ""})
    assert fixed.status_code == 200 and resumed[-1] == account
    after = forge(client, "/forge/settings/accounts/list", {}).json()["accounts"]
    assert len(after) == len(before)
    assert any(a["id"] == account and a["username"] == "admin2@example.com" for a in after)
    assert "was corrected through the secure form" in str(client.posted[-1][1])


def test_a_run_that_gets_past_sign_in_closes_the_sign_in_question(client):
    key = f"WIN-{uuid.uuid4().hex[:6]}"
    forge(client, "/forge/jira/welcome", {})
    q = client.portal.call(lambda: client.questions.ask(
        INSTALLATION, key, "sign_in", ticket=ticket(key, ["x"]), detail="Sign-in page",
        draft={"role": "a guest", "blocked": "3 checks"}, resume={"via": "work_item"}))

    async def finished_run():
        from testninja_backend import db
        async with db.pool.connection() as conn:
            row = await (await conn.execute(
                """insert into runs (installation_id, issue_key, state, purpose)
                   values (%s, %s, 'finished', 'test') returning id""",
                (INSTALLATION, key))).fetchone()
        return str(row[0])

    run_id = client.portal.call(finished_run)
    client.portal.call(lambda: client.questions.after_run(run_id))

    async def state():
        from testninja_backend import db
        async with db.pool.connection() as conn:
            return (await (await conn.execute(
                "select state from questions where id = %s", (q["id"],))).fetchone())[0]
    assert client.portal.call(state) == "answered"
