"""Bitbucket pull request flow with fake Bitbucket and Jira APIs and the real database."""

import time
import asyncio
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
              # Valid for 15 minutes: these tests talk to a remote database and can take
              # longer than a real token's minute between creating and using one.
              "iat": now, "nbf": now, "exp": now + 900, "jti": uuid.uuid4().hex,
              "app": {"id": f"ari:cloud:ecosystem::app/{app}", "installationId": installation,
                      "environment": {"type": "DEVELOPMENT"}, "module": {"key": module}},
              "context": {"cloudId": "cloud-pr", "siteUrl": "https://example.atlassian.net"}
              if app == APP_UUID else {"workspaceId": workspace},
              "principal": account}
    return jwt.encode(claims, KEY, algorithm="RS256")


class FakeBitbucket:
    prs: dict = {}
    comments_posted: list = []
    replies: list = []
    status_urls: dict = {}   # commit -> preview address; default: a Vercel dashboard link
    status_lists: dict = {}  # commit -> the full list of build statuses, when a test sets one
    comment_list: list | None = None   # comments on every PR; default: a Vercel preview link

    def __init__(self, workspace, token, api_base=None):
        self.workspace = workspace

    async def pull_request(self, repo, number):
        return self.prs[(repo, number)]

    async def is_private(self, repo):
        return True

    async def statuses(self, repo, commit):
        if commit in self.status_lists:
            return self.status_lists[commit]
        return [{"state": "SUCCESSFUL",
                 "url": self.status_urls.get(commit, "https://vercel.com/team/ninja/dpl_123"),
                 "description": "Deployment has completed"}]

    async def reply(self, repo, number, parent_id, raw):
        self.replies.append((parent_id, raw))

    async def comments(self, repo, number):
        if self.comment_list is not None:
            return self.comment_list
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

    async def no_projects(jira_installation):   # Jira's project list: not checked here
        return None
    monkeypatch.setattr(pullrequests, "jira_projects", no_projects)
    monkeypatch.setattr(pullrequests, "in_background", lambda coro: pending.append(coro))
    FakeBitbucket.comments_posted = []
    FakeBitbucket.replies = []
    FakeBitbucket.status_urls = {}
    FakeBitbucket.status_lists = {}
    FakeBitbucket.comment_list = None
    with TestClient(main.app) as c:
        def drain():
            while pending:
                coro = pending.pop(0)

                async def go(coro=coro):
                    await coro
                c.portal.call(go)
        def drain_together():
            coros = list(pending)
            pending.clear()

            async def go():
                await asyncio.gather(*coros)
            c.portal.call(go)
        c.drain, c.drain_together, c.launched = drain, drain_together, launched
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
    assert last_id == "c-1" and "Awaiting approval" in body and "\n- ❌ " in body and "| ❌ |" not in body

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

    # Self-approval: refused by default, allowed once a Jira admin turns it on in settings,
    # and the merge check then says the author approved their own commit.
    run_id = c.launched[1]
    h = {"Authorization": f"Bearer {run_token(run_id)}"}
    c.post(f"/runner/runs/{run_id}/events", json={"type": "finished", "usage": {}}, headers=h)
    c.drain()
    by_author = {"pullRequestId": pr["id"], "decision": "approved", "reason": "Solo project"}
    author = tok(APP_UUID, jira_inst, "testninja-context", account="acct-author")
    assert post(c, "/forge/jira/review", by_author, author).status_code == 403
    settings = tok(APP_UUID, jira_inst, "testninja-settings")
    assert post(c, "/forge/settings/bitbucket/self-approval", {"allow": True},
                tok(APP_UUID, jira_inst, "testninja-context")).status_code == 403
    r = post(c, "/forge/settings/bitbucket/self-approval", {"allow": True}, settings)
    assert r.json()["allowSelfApproval"] is True
    r = post(c, "/forge/jira/review", by_author, author)
    assert r.status_code == 200 and r.json()["pullRequests"][0]["authorMayApprove"]
    mc = post(c, "/forge/bitbucket/merge-check",
              {"repository": {"uuid": repo}, "pullrequest": {"id": 7}},
              tok(BB_APP, bb_inst, "testninja-merge-check", workspace=ws)).json()
    assert mc == {"success": True, "message": "TestNinja: Approved by its author for commit fff999a"}
    post(c, "/forge/settings/bitbucket/self-approval", {"allow": False}, settings)

    # Merged: the work item shows it, and the review is closed.
    FakeBitbucket.prs[(repo, 7)]["state"] = "MERGED"
    post(c, "/forge/bitbucket/events", {**event, "eventType": "avi:bitbucket:fulfilled:pullrequest"},
         tok(BB_APP, bb_inst, "testninja-pr-events", workspace=ws))
    c.drain()
    prs = post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"},
               tok(APP_UUID, jira_inst, "testninja-context")).json()["pullRequests"]
    assert prs[0]["state"] == "merged" and prs[0]["mergeAllowed"] is True
    assert post(c, "/forge/jira/review", {**by_author, "decision": "changes_requested",
                                          "reason": "Too late"},
                tok(APP_UUID, jira_inst, "testninja-context")).status_code == 409


def test_helpers():
    from testninja_backend.previews import links_in, read_statuses
    from testninja_backend.pullrequests import find_issue_key, merge_status
    assert find_issue_key("feature/kan-3-search", None) == "KAN-3"
    assert find_issue_key("main", "KAN-12: fix login") == "KAN-12"
    assert find_issue_key("no-key-here") is None
    found = read_statuses([{"state": "SUCCESSFUL", "url": "https://app-git-x.vercel.app/"}], [])
    assert [c.url for c in found["candidates"]] == ["https://app-git-x.vercel.app/"]
    assert links_in("Deploy preview ready! https://deploy-preview-4--site.netlify.app.") == \
        ["https://deploy-preview-4--site.netlify.app"]
    assert read_statuses([{"state": "SUCCESSFUL", "url": "https://x.vercel.com/no"}],
                         [])["candidates"] == []
    assert merge_status({"draft": True}, None, None) == ("Pull request is a draft", False)
    assert merge_status({"preview_url": None}, None, None) == ("Waiting for preview", False)
    assert merge_status({"preview_url": None, "preview_state": "failed"}, None, None) == \
        ("Preview build failed", False)


def test_vercel_preview_from_dashboard_link(env, monkeypatch):
    """Vercel on Bitbucket: the status links to the dashboard, and Vercel's PR comment links the
    branch's address, which moves to each new build. The PR waits until Vercel is connected,
    then tests the deployment's own address, and several events at once start one run."""
    from testninja_backend import vercel
    c = env
    jira_inst, bb_inst = f"jira-{uuid.uuid4().hex[:6]}", f"bb-{uuid.uuid4().hex[:6]}"
    repo, ws = "{repo-" + uuid.uuid4().hex[:6] + "}", "{ws-2}"
    FakeBitbucket.prs[(repo, 3)] = {
        "id": 3, "title": "KAN-3: search tasks by title", "state": "OPEN", "draft": False,
        "author": {"account_id": "acct-author"},
        "source": {"branch": {"name": "feature/KAN-3-search"}, "commit": {"hash": "8caddcd00000"}},
        "destination": {"repository": {"name": "ninja-tasks", "full_name": "acme/ninja-tasks"}},
        "description": ""}

    async def dashboard_only(self, repo_, commit):
        return [{"state": "SUCCESSFUL", "description": "Deployment has completed",
                 "url": "https://vercel.com/acme-projects/ninja-tasks/BQcivPcETBJRpFEKc8EPr64W"}]

    async def no_comments(self, repo_, number):
        return [{"id": 9, "content": {"raw": "| ninja-tasks | [Ready](https://vercel.com/acme-"
                 "projects/ninja-tasks/BQcivPcETBJRpFEKc8EPr64W) | [Preview](https://ninja-tasks-"
                 "git-feature-k-f2c90a-acme-projects.vercel.app) |"}}]

    monkeypatch.setattr(FakeBitbucket, "statuses", dashboard_only)
    monkeypatch.setattr(FakeBitbucket, "comments", no_comments)
    asked = []

    async def fake_account(token):
        if token != "vercel-token-123":
            raise PermissionError("no")
        return "acme-dev"

    async def fake_deployment(token, team, deployment):
        asked.append((team, deployment))
        return "https://ninja-tasks-2k1d7scxl-acme-projects.vercel.app"

    monkeypatch.setattr(vercel, "account_name", fake_account)
    monkeypatch.setattr(vercel, "deployment_url", fake_deployment)

    post(c, "/forge/token-refresh", {}, tok(BB_APP, bb_inst, "testninja-token", workspace=ws))
    post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"},
         tok(APP_UUID, jira_inst, "testninja-context"))
    post(c, "/forge/settings/bitbucket/link", {"installationId": bb_inst},
         tok(APP_UUID, jira_inst, "testninja-settings"))
    event = {"eventType": "avi:bitbucket:created:pullrequest", "workspace": {"uuid": ws},
             "repository": {"uuid": repo}, "pullrequest": {"id": 3}}
    post(c, "/forge/bitbucket/events", event, tok(BB_APP, bb_inst, "testninja-pr-events"))
    c.drain()
    assert not c.launched
    assert "connect Vercel in TestNinja settings" in FakeBitbucket.comments_posted[-1][1]

    # A wrong token is refused; the right one is saved and the waiting PR starts its run.
    settings = tok(APP_UUID, jira_inst, "testninja-settings")
    assert post(c, "/forge/settings/vercel/connect", {"token": "wrong-token-1"},
                settings).status_code == 400
    r = post(c, "/forge/settings/vercel/connect", {"token": "vercel-token-123"}, settings)
    assert r.json()["connected"] and r.json()["account"] == "acme-dev"
    # Bitbucket sends several events for one push; handled together they start one run.
    status = {"eventType": "avi:bitbucket:updated:build-status", "repository": {"uuid": repo},
              "workspace": {"uuid": ws}, "buildStatus": {"commit": {"hash": "8caddcd00000"}}}
    for _ in range(2):
        post(c, "/forge/bitbucket/events", status, tok(BB_APP, bb_inst, "testninja-pr-events"))
    c.drain_together()
    assert asked == [("acme-projects", "dpl_BQcivPcETBJRpFEKc8EPr64W")]
    assert len(c.launched) == 1
    state = post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"},
                 tok(APP_UUID, jira_inst, "testninja-context")).json()
    assert state["pullRequests"][0]["previewUrl"] == \
        "https://ninja-tasks-2k1d7scxl-acme-projects.vercel.app"
    # The token never comes back to the page.
    got = post(c, "/forge/settings/vercel/get", {}, settings).json()
    assert "token" not in got and got["account"] == "acme-dev"
    post(c, "/forge/settings/vercel/disconnect", {}, settings)
    assert post(c, "/forge/settings/vercel/get", {}, settings).json() == {"connected": False}


def test_vercel_dashboard_link():
    from testninja_backend.vercel import deployment_ref
    assert deployment_ref("https://vercel.com/acme/ninja-tasks/BQcivPcETBJRpFEKc8EPr64WDNfZ") == \
        ("acme", "dpl_BQcivPcETBJRpFEKc8EPr64WDNfZ")
    assert deployment_ref("https://vercel.com/docs/concepts/deployments/comments") is None
    assert deployment_ref("https://ninja.vercel.app") is None


def test_vercel_project_token(monkeypatch):
    """A token limited to one project cannot read the user; it is checked through deployments,
    and deployments are read without naming the team."""
    import asyncio
    from testninja_backend import vercel
    calls = []

    async def fake_get(token, path, **params):
        calls.append((path, params))
        if path == "/v2/user":
            raise vercel.VercelError(403, "forbidden")
        if path == "/v7/deployments":
            return {"deployments": [{"name": "ninja-tasks"}]}
        if params.get("slug"):
            raise vercel.VercelError(403, "forbidden")
        return {"readyState": "READY", "url": "ninja-tasks-abc-acme.vercel.app"}

    monkeypatch.setattr(vercel, "_get", fake_get)
    assert asyncio.run(vercel.account_name("t")) == "ninja-tasks project"
    assert asyncio.run(vercel.deployment_url("t", "acme", "dpl_1")) == \
        "https://ninja-tasks-abc-acme.vercel.app"

    async def refused(token, path, **params):
        raise PermissionError("no")
    monkeypatch.setattr(vercel, "_get", refused)
    try:
        asyncio.run(vercel.account_name("bad"))
        raise AssertionError("a refused token must not connect")
    except PermissionError:
        pass


def test_commands_parse():
    from testninja_backend.pullrequests import comment_text, parse_command
    html = {"html": {"content": {"value": "<p>Looks odd.</p><p>/testninja re-run on a phone, "
                                          "check the empty state &amp; the header</p>"}}}
    assert comment_text(html).splitlines()[1].startswith("/testninja re-run")
    assert parse_command(comment_text(html)) == {
        "action": "rerun", "steering": "on a phone, check the empty state & the header",
        "viewport": "phone", "screens": ["phone"], "places": []}
    assert parse_command("/testninja") == {"action": "rerun", "steering": None,
                                           "viewport": "desktop", "screens": ["desktop"],
                                           "places": []}
    assert parse_command("/TestNinja help")["action"] == "help"
    assert parse_command("/testninja try the iPad layout")["viewport"] == "tablet"
    assert parse_command("/testninja re-run on a phone") == {"action": "rerun", "steering": None,
                                                             "viewport": "phone",
                                                             "screens": ["phone"], "places": []}
    # A country alone picks the places; it is not an instruction for the tester.
    assert parse_command("/testninja re-run from Germany and Japan") == {
        "action": "rerun", "steering": None, "viewport": "desktop", "screens": ["desktop"],
        "places": ["de", "jp"]}
    assert parse_command("/testninja on a tablet-sized screen.")["steering"] is None
    # Browsers and screen sizes alone are screens too, not instructions.
    every = parse_command("/testninja re-run on every browser and every screen size")
    assert every["steering"] is None and "safari" in every["screens"]
    assert parse_command("/testninja re-run in Firefox and Safari")["steering"] is None
    assert parse_command("/testninja re-run check the coupon field")["steering"] == \
        "check the coupon field"
    # Only at the start of a line: mentioning the command in a sentence does nothing.
    assert parse_command("Comment /testninja re-run to test again") is None
    assert parse_command("no command here") is None


def finish(c, run_id, statuses):
    from testninja_backend.launcher import run_token
    h = {"Authorization": f"Bearer {run_token(run_id)}"}
    c.post(f"/runner/runs/{run_id}/events", json={"type": "started"}, headers=h)
    for pos, st in enumerate(statuses, 1):
        c.post(f"/runner/runs/{run_id}/events",
               json={"type": "result", "position": pos, "status": st}, headers=h)
    c.post(f"/runner/runs/{run_id}/events", json={"type": "finished", "usage": {}}, headers=h)
    c.drain()
    return h


def test_comment_commands_and_main_branch(env):
    c = env
    jira_inst, bb_inst = f"jira-{uuid.uuid4().hex[:6]}", f"bb-{uuid.uuid4().hex[:6]}"
    repo, ws = "{repo-" + uuid.uuid4().hex[:6] + "}", "{ws-1}"
    FakeBitbucket.prs[(repo, 8)] = {
        "id": 8, "title": "KAN-3 search", "state": "OPEN", "draft": False,
        "author": {"account_id": "acct-author"},
        "source": {"branch": {"name": "feature/KAN-3"}, "commit": {"hash": "aaa111bbb222"}},
        "destination": {"branch": {"name": "main"}, "commit": {"hash": "mmm000mmm000"},
                        "repository": {"name": "ninja-tasks", "full_name": "acme/ninja-tasks"}},
        "description": ""}
    FakeBitbucket.status_urls = {"aaa111bbb222": "https://ninja-tasks-git-kan-3.vercel.app",
                                 "mmm000mmm000": "https://ninja-tasks.vercel.app"}
    post(c, "/forge/token-refresh", {}, tok(BB_APP, bb_inst, "testninja-token", workspace=ws))
    post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"},
         tok(APP_UUID, jira_inst, "testninja-context"))
    post(c, "/forge/settings/bitbucket/link", {"installationId": bb_inst},
         tok(APP_UUID, jira_inst, "testninja-settings"))
    bb = tok(BB_APP, bb_inst, "testninja-pr-events", workspace=ws)
    jira = lambda: tok(APP_UUID, jira_inst, "testninja-context")  # noqa: E731
    post(c, "/forge/bitbucket/events", {"eventType": "avi:bitbucket:created:pullrequest",
                                        "workspace": {"uuid": ws}, "repository": {"uuid": repo},
                                        "pullrequest": {"id": 8}}, bb)
    c.drain()
    assert len(c.launched) == 1

    # Criterion 2 fails: the failure is tried again on main, and only that criterion.
    finish(c, c.launched[0], ["passed", "failed"])
    assert len(c.launched) == 2
    base_id = c.launched[1]
    from testninja_backend.launcher import run_token
    inputs = c.get(f"/runner/runs/{base_id}",
                   headers={"Authorization": f"Bearer {run_token(base_id)}"}).json()
    assert inputs["previewUrl"] == "https://ninja-tasks.vercel.app"
    assert [x["text"] for x in inputs["criteria"]] == ["Search ignores case"]
    assert "main branch" in inputs["steering"]
    assert "Checking whether 1 failure also happens on `main`" in FakeBitbucket.comments_posted[-1][1]
    state = post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"}, jira()).json()
    assert state["latestRun"]["id"] == c.launched[0]          # the baseline is not a test run
    assert state["latestRun"]["mainCheck"]["state"] in ("queued", "running")

    # It fails on main too: not caused by this pull request, so approving needs no reason.
    finish(c, base_id, ["failed"])
    body = FakeBitbucket.comments_posted[-1][1]
    assert "Failed, also on `main`" in body and "did not cause it" in body
    state = post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"}, jira()).json()
    assert state["latestRun"]["results"][1]["mainStatus"] == "failed"
    assert state["latestRun"]["mainCheck"] == {"state": "finished", "branch": "main",
                                               "commit": "mmm000mmm000", "note": None}
    pr_id = state["pullRequests"][0]["id"]
    assert post(c, "/forge/jira/review", {"pullRequestId": pr_id, "decision": "approved"},
                jira()).status_code == 200

    # main lacks the feature (the pull request adds it): the failure is new, not excused.
    from testninja_backend.pullrequests import baseline_status, new_failures
    assert baseline_status("could_not_verify", "Not on this branch") == "absent"
    assert baseline_status("could_not_verify", "Login wall") == "could_not_verify"
    assert baseline_status("failed", None) == "failed"
    assert new_failures([{"status": "failed", "main_status": "absent"}])
    assert "not on this branch" in inputs["steering"]

    # A command in a comment re-runs the commit with the instructions and screen size.
    def command(text, comment_id, self_generated=False):
        post(c, "/forge/bitbucket/events", {
            "eventType": "avi:bitbucket:created:pullrequest-comment", "selfGenerated": self_generated,
            "workspace": {"uuid": ws}, "repository": {"uuid": repo}, "pullrequest": {"id": 8},
            "actor": {"accountId": "acct-dev"},
            "comment": {"id": comment_id, "html": {"content": {"value": f"<p>{text}</p>"}}}}, bb)
        c.drain()

    command("/testninja re-run on a phone, check the empty state", 501)
    assert len(c.launched) == 3
    rerun = post(c, "/forge/jira/runs/get", {"runId": c.launched[2]}, jira()).json()["run"]
    assert (rerun["trigger"], rerun["triggeredBy"], rerun["viewport"]) == ("comment", "acct-dev", "phone")
    assert rerun["steering"] == "on a phone, check the empty state"
    assert FakeBitbucket.replies[-1][0] == 501
    assert "Testing commit `aaa111b` again on a phone" in FakeBitbucket.replies[-1][1]
    assert "Re-run requested in a comment on a phone" in FakeBitbucket.comments_posted[-1][1]

    # While it runs, another re-run is refused; TestNinja's own comments are ignored.
    command("/testninja re-run", 502)
    assert len(c.launched) == 3 and "already testing" in FakeBitbucket.replies[-1][1]
    replies = len(FakeBitbucket.replies)
    command("/testninja re-run", 503, self_generated=True)
    assert len(c.launched) == 3 and len(FakeBitbucket.replies) == replies
    command("/testninja help", 504)
    assert "TestNinja commands" in FakeBitbucket.replies[-1][1]

    # The re-run passes: no check on main, and the first run is listed as replaced.
    finish(c, c.launched[2], ["passed", "passed"])
    assert len(c.launched) == 3
    body = FakeBitbucket.comments_posted[-1][1]
    assert "(replaced by a re-run)" in body and "`/testninja re-run`" in body
