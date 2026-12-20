"""Saved test accounts: write-only passwords, runner-only secret access, login check outcome."""

import uuid

from test_api import APP_UUID, make_token  # noqa: F401  (loads .env)
from test_runs import client, runner  # noqa: F401  (fixture and helper)


def forge(client, path, body, installation, module="testninja-settings"):
    tok = make_token(app={"id": f"ari:cloud:ecosystem::app/{APP_UUID}",
                          "installationId": installation, "environment": {"type": "DEVELOPMENT"},
                          "module": {"key": module}})
    return client.post(path, json=body, headers={"Authorization": f"Bearer {tok}",
                                                 "x-forge-oauth-system": "sys"})


def test_accounts_lifecycle(client):  # noqa: F811
    inst = f"inst-acc-{uuid.uuid4().hex[:6]}"
    saved = forge(client, "/forge/settings/accounts/save", {
        "label": "Reviewer", "username": "reviewer@ninjatasks.test", "password": "shuriken-42",
        "loginUrl": "https://ninja-tasks.example/"}, inst)
    assert saved.status_code == 200, saved.text
    acc = saved.json()["accounts"][0]
    assert acc["hasPassword"] and acc["isDefault"]           # first account becomes the default
    assert "shuriken-42" not in saved.text                    # never returned

    # Only the settings page may change accounts.
    denied = forge(client, "/forge/settings/accounts/save", {"label": "X", "username": "x"},
                   inst, module="testninja-issue-panel")
    assert denied.status_code == 403

    # Editing without a password keeps the stored one.
    forge(client, "/forge/settings/accounts/save", {"id": acc["id"], "label": "Reviewer 2",
                                                    "username": acc["username"],
                                                    "loginUrl": acc["loginUrl"]}, inst)

    # A run on a ticket uses the default account; its runner can read the password, once active.
    key = f"TN-{uuid.uuid4().hex[:6]}"
    run = forge(client, "/forge/jira/runs", {"issueKey": key}, inst,
                module="testninja-issue-panel").json()["run"]
    assert run["testAccountId"] == acc["id"] and run["testAccount"] == "Reviewer 2"
    inputs = runner(client, run["id"]).json()
    assert inputs["account"]["username"] == "reviewer@ninjatasks.test"
    assert "password" not in inputs["account"]
    assert runner(client, run["id"], "/secret").json() == {"password": "shuriken-42"}
    assert runner(client, run["id"], "/secret", token="nope").status_code == 401
    forge(client, "/forge/jira/runs/cancel", {"runId": run["id"]}, inst, module="x")
    assert runner(client, run["id"], "/secret").status_code == 404   # not after the run

    # Test my login: a one-criterion run whose outcome lands on the account.
    check = forge(client, "/forge/settings/accounts/check", {"id": acc["id"]}, inst).json()
    assert check["accounts"][0]["checking"]
    runner(client, check["runId"], "/events", {"type": "started"})
    runner(client, check["runId"], "/events", {"type": "result", "position": 1, "status": "failed",
                                               "observed": "Wrong password message"})
    runner(client, check["runId"], "/events", {"type": "finished", "usage": {}})
    after = forge(client, "/forge/settings/accounts/list", {}, inst).json()["accounts"][0]
    assert not after["checking"] and after["lastLoginError"] == "Wrong password message"

    # Login checks do not appear as test runs on tickets.
    state = forge(client, "/forge/jira/issue-state", {"issueKey": "__login_check__"}, inst,
                  module="testninja-issue-panel").json()
    assert state["latestRun"] is None

    forge(client, "/forge/settings/accounts/delete", {"id": acc["id"]}, inst)
    assert forge(client, "/forge/settings/accounts/list", {}, inst).json()["accounts"] == []



def test_a_site_with_two_apps_uses_each_apps_own_account(client):  # noqa: F811
    """A pull request of the second app does not sign in with the first app's account."""
    from testninja_backend import db
    from testninja_backend.accounts import account_for_app
    inst = f"inst-acc-{uuid.uuid4().hex[:6]}"
    for label, url, user in (("First app", "https://first-app.example/", "a@first.test"),
                             ("Second app", "https://second-app.example/", "b@second.test")):
        r = forge(client, "/forge/settings/accounts/save", {
            "label": label, "username": user, "password": "pw-1234", "loginUrl": url}, inst)
        assert r.status_code == 200, r.text
    ids = {a["label"]: a["id"] for a in r.json()["accounts"]}
    first, second = ids["First app"], ids["Second app"]

    async def check():
        async with db.pool.connection() as conn:
            await conn.execute(
                """insert into deployments (jira_installation, host, repo_full_name, commit_sha,
                                            url, environment, source, state)
                   values (%s, 'bitbucket', 'ws/second', 'abc1234',
                           'https://second-app.example', 'production', 'pipeline', 'ready')""",
                (inst,))
            # The preview is another address, but the repository is deployed to the second app.
            got = [await account_for_app(conn, inst, preview="https://second-git-x.vercel.app",
                                         repo_full_name="ws/second", last_used=first)]
            # Nothing matches: not the second app's account, even if it was used last (it signs
            # in where ws/second deploys), so the site's default (the first).
            got.append(await account_for_app(conn, inst, preview="https://other.example",
                                             repo_full_name="ws/other", last_used=second))
            got.append(await account_for_app(conn, inst, preview="https://other.example",
                                             repo_full_name="ws/other"))
            # A run on phones only gets no web account at all.
            got.append(await account_for_app(conn, inst, preview=None,
                                             repo_full_name="ws/phone-app", last_used=first))
            return got
    assert client.portal.call(check) == [second, first, first, None]
