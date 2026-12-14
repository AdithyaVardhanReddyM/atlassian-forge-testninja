"""Bitbucket pull request flow with fake Bitbucket and Jira APIs and the real database."""

import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from test_api import APP_UUID, KEY, FakeJwks  # noqa: F401  (loads .env)

BB_APP = "00000000-0000-4000-8000-0000000000bb"
TICKET = {"id": "1", "key": "KAN-3", "summary": "Search tasks", "type": "Story",
          "criteria": ["Typing release shows the release task", "Search ignores case"],
          "source": "section", "previewUrl": None, "outOfScope": [], "loomLinks": [],
          "guessed": False, "context": "Search box on the task list."}


def tok(app, installation, module, account="acct-reviewer", workspace=None):
    now = int(time.time())
    claims = {"iss": "forge/invocation-token", "aud": f"ari:cloud:ecosystem::app/{app}",
              "iat": now, "nbf": now, "exp": now + 60, "jti": uuid.uuid4().hex,
              "app": {"id": f"ari:cloud:ecosystem::app/{app}", "installationId": installation,
                      "environment": {"type": "DEVELOPMENT"}, "module": {"key": module}},
              "context": {"cloudId": "cloud-pr", "siteUrl": "https://example.atlassian.net"}
              if app == APP_UUID else {"workspaceId": workspace},
              "principal": account}
    return jwt.encode(claims, KEY, algorithm="RS256")


class FakeBitbucket:
    prs: dict = {}
    comments_posted: list = []

    def __init__(self, workspace, token):
        self.workspace = workspace

    async def pull_request(self, repo, number):
        return self.prs[(repo, number)]

    async def statuses(self, repo, commit):
        return [{"state": "SUCCESSFUL", "url": "https://vercel.com/team/ninja/dpl_123",
                 "description": "Deployment has completed"}]

    async def comments(self, repo, number):
        return [{"id": 1, "content": {"raw": "Preview: https://ninja-tasks-git-kan-3.vercel.app"}}]

    async def put_comment(self, repo, number, raw, comment_id):
        self.comments_posted.append((comment_id, raw))
        return comment_id or "c-1"


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("FORGE_APP_ID", APP_UUID)
    monkeypatch.setenv("FORGE_BITBUCKET_APP_ID", BB_APP)
    monkeypatch.setenv("TESTNINJA_RUNNER_SECRET", "test-secret")
    from testninja_backend import forge_auth, launcher, main, pullrequests, runs
    monkeypatch.setattr(forge_auth, "_jwks_client", lambda: FakeJwks())
    launched, pending = [], []

    async def fake_launch(run_id):
        launched.append(run_id)
        return "local-0"

    async def fake_ticket_with(cloud, token, key):
        return {**TICKET, "key": key}

    async def fake_ticket(ctx, tokens, key):
        return {**TICKET, "key": key}

    async def no_link(path, minutes=60):
        return None

    monkeypatch.setattr(launcher, "launch", fake_launch)
    monkeypatch.setattr(launcher, "signed_url", no_link)
    monkeypatch.setattr(runs, "read_ticket_with", fake_ticket_with)
    monkeypatch.setattr(runs, "read_ticket", fake_ticket)
    monkeypatch.setattr(pullrequests, "BitbucketClient", FakeBitbucket)
    monkeypatch.setattr(pullrequests, "in_background", lambda coro: pending.append(coro))
    FakeBitbucket.comments_posted = []
    with TestClient(main.app) as c:
        def drain():
            while pending:
                coro = pending.pop(0)

                async def go(coro=coro):
                    await coro
                c.portal.call(go)
        c.drain, c.launched = drain, launched
        yield c


def post(c, path, body, token, system="sys-token"):
    return c.post(path, json=body, headers={"Authorization": f"Bearer {token}",
                                            "x-forge-oauth-system": system})


def test_pull_request_flow(env):
    c = env
    jira_inst, bb_inst = f"jira-{uuid.uuid4().hex[:6]}", f"bb-{uuid.uuid4().hex[:6]}"
    repo, ws = "{repo-" + uuid.uuid4().hex[:6] + "}", "{ws-1}"
    FakeBitbucket.prs[(repo, 7)] = {
        "id": 7, "title": "Make search work", "state": "OPEN", "draft": False,
        "author": {"account_id": "acct-author"},
        "source": {"branch": {"name": "feature/kan-3-search"}, "commit": {"hash": "abc123def456"}},
        "destination": {"repository": {"name": "ninja-tasks", "full_name": "acme/ninja-tasks"}},
        "description": ""}

    # The Bitbucket app is seen, then linked from Jira settings.
    post(c, "/forge/token-refresh", {}, tok(BB_APP, bb_inst, "testninja-token", workspace=ws))
    post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"},
         tok(APP_UUID, jira_inst, "testninja-context"))
    listed = post(c, "/forge/settings/bitbucket/list", {},
                  tok(APP_UUID, jira_inst, "testninja-settings")).json()["workspaces"]
    assert any(w["installationId"] == bb_inst for w in listed)
    post(c, "/forge/settings/bitbucket/link", {"installationId": bb_inst},
         tok(APP_UUID, jira_inst, "testninja-settings"))

    # Pull request opened: key from the lower-case branch, preview from the Vercel comment.
    event = {"eventType": "avi:bitbucket:created:pullrequest", "workspace": {"uuid": ws},
             "repository": {"uuid": repo}, "pullrequest": {"id": 7}}
    assert post(c, "/forge/bitbucket/events", event,
                tok(BB_APP, bb_inst, "testninja-pr-events", workspace=ws)).json()["ok"]
    c.drain()
    assert len(c.launched) == 1
    state = post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"},
                 tok(APP_UUID, jira_inst, "testninja-context")).json()
    pr = state["pullRequests"][0]
    assert pr["previewUrl"] == "https://ninja-tasks-git-kan-3.vercel.app"
    assert pr["status"] == "Testing" and not pr["mergeAllowed"]
    assert state["latestRun"]["previewUrl"] == pr["previewUrl"]
    assert "TestNinja: Testing" in FakeBitbucket.comments_posted[-1][1]

    # Merge check while testing: blocked.
    mc = post(c, "/forge/bitbucket/merge-check",
              {"workspace": {"uuid": ws}, "repository": {"uuid": repo}, "pullrequest": {"id": 7},
               "trigger": {"type": "on-merge"}},
              tok(BB_APP, bb_inst, "testninja-merge-check", workspace=ws)).json()
    assert mc == {"success": False, "message": "TestNinja: Testing"}

    # The run finishes with a failure; the comment is updated in place with the table.
    from testninja_backend.launcher import run_token
    run_id = c.launched[0]
    h = {"Authorization": f"Bearer {run_token(run_id)}"}
    c.post(f"/runner/runs/{run_id}/events", json={"type": "started"}, headers=h)
    c.post(f"/runner/runs/{run_id}/events", json={"type": "result", "position": 1,
                                                  "status": "passed"}, headers=h)
    c.post(f"/runner/runs/{run_id}/events", json={"type": "result", "position": 2,
                                                  "status": "failed", "observed": "case"}, headers=h)
    c.post(f"/runner/runs/{run_id}/events", json={"type": "finished", "usage": {}}, headers=h)
    c.drain()
    last_id, body = FakeBitbucket.comments_posted[-1]
    assert last_id == "c-1" and "Awaiting approval" in body and "| ❌ |" in body

    # The author cannot approve; approving with a failure needs a reason.
    r = post(c, "/forge/jira/review", {"pullRequestId": pr["id"], "decision": "approved"},
             tok(APP_UUID, jira_inst, "testninja-context", account="acct-author"))
    assert r.status_code == 403
    r = post(c, "/forge/jira/review", {"pullRequestId": pr["id"], "decision": "approved"},
             tok(APP_UUID, jira_inst, "testninja-context"))
    assert r.status_code == 400
    r = post(c, "/forge/jira/review", {"pullRequestId": pr["id"], "decision": "approved",
                                       "reason": "Known issue, fixed in KAN-9"},
             tok(APP_UUID, jira_inst, "testninja-context"))
    assert r.status_code == 200 and r.json()["pullRequests"][0]["mergeAllowed"]
    mc = post(c, "/forge/bitbucket/merge-check",
              {"repository": {"uuid": repo}, "pullrequest": {"id": 7}},
              tok(BB_APP, bb_inst, "testninja-merge-check", workspace=ws)).json()
    assert mc == {"success": True, "message": "TestNinja: Approved for commit abc123d"}

    # A new commit: earlier run outdated, approval no longer counts, a new run starts.
    FakeBitbucket.prs[(repo, 7)]["source"]["commit"]["hash"] = "fff999aaa000"
    post(c, "/forge/bitbucket/events", {**event, "eventType": "avi:bitbucket:updated:pullrequest"},
         tok(BB_APP, bb_inst, "testninja-pr-events", workspace=ws))
    c.drain()
    assert len(c.launched) == 2
    mc = post(c, "/forge/bitbucket/merge-check",
              {"repository": {"uuid": repo}, "pullrequest": {"id": 7}},
              tok(BB_APP, bb_inst, "testninja-merge-check", workspace=ws)).json()
    assert mc["success"] is False
    state = post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"},
                 tok(APP_UUID, jira_inst, "testninja-context")).json()
    assert state["history"][0]["outdated"] is True
    assert "Earlier rounds" in FakeBitbucket.comments_posted[-1][1]


def test_helpers():
    from testninja_backend.pullrequests import find_issue_key, find_preview, merge_status
    assert find_issue_key("feature/kan-3-search", None) == "KAN-3"
    assert find_issue_key("main", "KAN-12: fix login") == "KAN-12"
    assert find_issue_key("no-key-here") is None
    assert find_preview([{"state": "SUCCESSFUL", "url": "https://app-git-x.vercel.app/"}], [],
                        None) == "https://app-git-x.vercel.app/"
    assert find_preview([], ["Deploy preview ready! https://deploy-preview-4--site.netlify.app"],
                        None) == "https://deploy-preview-4--site.netlify.app"
    assert find_preview([], [], "Preview: https://x.vercel.com/no") is None
    assert merge_status({"draft": True}, None, None) == ("Pull request is a draft", False)
    assert merge_status({"preview_url": None}, None, None) == ("Waiting for preview", False)
