"""GitHub: webhooks, connecting a GitHub account through GitHub sign-in, the TestNinja check run,
deployment records as the preview, commands, and approvals by linked GitHub users. Fake GitHub,
real database."""

import hashlib
import hmac
import json
import random
import uuid
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.hazmat.primitives import serialization

from test_api import APP_UUID, KEY
from test_pullrequests import env, post, tok  # noqa: F401  (env is a fixture)

SECRET = "hook-secret"
APP_ID = "424242"


class FakeGitHub:
    prs: dict = {}
    heads: dict = {}
    statuses_by_sha: dict = {}
    deployments_by_sha: dict = {}
    comment_list: list = []
    posted: list = []
    reactions: list = []
    checks: dict = {}
    check_calls: list = []

    def __init__(self, installation_id):
        self.installation_id = installation_id

    async def pull_request(self, repo, number):
        return self.prs[(repo, number)]

    async def branch_head(self, repo, branch):
        return self.heads.get(branch)

    async def statuses(self, repo, commit):
        return self.statuses_by_sha.get(commit, [])

    async def deployments(self, repo, commit, limit=10):
        return self.deployments_by_sha.get(commit, [])

    async def comments(self, repo, number):
        return self.comment_list

    async def put_comment(self, repo, number, body, comment_id):
        self.posted.append((comment_id, body))
        return comment_id or f"gc-{len(self.posted)}"

    async def react(self, repo, comment_id, content="eyes"):
        self.reactions.append(comment_id)

    async def create_check(self, repo, fields):
        cid = len(self.checks) + 1
        self.checks[cid] = dict(fields)
        self.check_calls.append(("create", cid, fields))
        return cid

    async def update_check(self, repo, cid, fields):
        self.checks[cid] = {**self.checks[cid], **fields}
        self.check_calls.append(("update", cid, fields))


@pytest.fixture()
def gh(env, monkeypatch):  # noqa: F811
    from testninja_backend import github
    pem = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    for k, v in {"GITHUB_APP_ID": APP_ID, "GITHUB_APP_SLUG": "testninja",
                 "GITHUB_WEBHOOK_SECRET": SECRET, "GITHUB_APP_PRIVATE_KEY": pem,
                 "GITHUB_CLIENT_ID": "Iv1.test", "GITHUB_CLIENT_SECRET": "client-secret"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(github, "GitHubClient", FakeGitHub)
    FakeGitHub.prs, FakeGitHub.heads = {}, {}
    FakeGitHub.statuses_by_sha, FakeGitHub.deployments_by_sha = {}, {}
    FakeGitHub.comment_list, FakeGitHub.posted, FakeGitHub.reactions = [], [], []
    FakeGitHub.checks, FakeGitHub.check_calls = {}, []
    users = {}

    async def user_token(code):
        return code

    async def user_get(token, path, **params):
        if path == "/user":
            return users[token]
        return {"installations": [{"id": i} for i in users[token].get("installs", [])]}

    async def app_get(path):
        inst = int(path.rsplit("/", 1)[1])
        return {"id": inst, "account": {"login": "acme", "id": 7, "type": "Organization"},
                "repository_selection": "all"}

    monkeypatch.setattr(github, "_user_token", user_token)
    monkeypatch.setattr(github, "_user_get", user_get)
    monkeypatch.setattr(github, "app_get", app_get)
    from testninja_backend import pullrequests

    async def projects(jira_installation):
        return {"KAN"}
    monkeypatch.setattr(pullrequests, "jira_projects", projects)
    env.users = users
    return env


def latest(sha):
    """The newest TestNinja check run on a commit, as GitHub would show it."""
    return [f for f in FakeGitHub.checks.values() if f.get("head_sha") == sha][-1]


def hook(c, event, payload, secret=SECRET):
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return c.post("/github/webhook", content=body,
                  headers={"x-github-event": event, "x-hub-signature-256": sig,
                           "content-type": "application/json"})


def state_of(url):
    return parse_qs(urlparse(url).query)["state"][0]


def gh_pr(repo, number, head, *, title="KAN-3: search by title", user_id=555, fork=False):
    return {"number": number, "title": title, "state": "open", "draft": False, "merged": False,
            "html_url": f"https://github.com/{repo['full_name']}/pull/{number}",
            "user": {"id": user_id, "login": "dev"}, "body": "",
            "head": {"ref": "feature/KAN-3-search", "sha": head,
                     "repo": {"id": repo["id"] + (1 if fork else 0)}},
            "base": {"ref": "main", "sha": "base0000", "repo": {"id": repo["id"]}}}


def test_pure_helpers(monkeypatch):
    from testninja_backend import github
    monkeypatch.setenv("GITHUB_APP_ID", APP_ID)
    assert github.check_state("in_progress", None) == "IN_PROGRESS"
    assert github.check_state("completed", "success") == "SUCCESS"
    assert github.check_state("completed", "cancelled") == "STOPPED"
    assert github.check_state("completed", "skipped") is None
    assert github.ours({"performed_via_github_app": {"id": int(APP_ID)}})
    assert github.ours({"user": {"login": "testninja[bot]"}})
    assert not github.ours({"user": {"login": "vercel[bot]"}})
    pr = {"issue_key": "KAN-3", "jira_installation": "j", "repo_full_name": "acme/app"}
    site = "https://acme.atlassian.net"

    def fields(status, passes=False, **kw):
        return github.check_fields({**pr, **kw}, {"status": status, "passes": passes}, site, "x")
    assert fields("Approved for commit abc1234", True)["conclusion"] == "success"
    assert fields("Testing")["status"] == "in_progress"
    assert fields("Waiting for preview")["status"] == "queued"
    assert "conclusion" not in fields("Waiting for preview")
    assert fields("Awaiting approval")["conclusion"] == "action_required"
    assert fields("Changes requested on commit abc1234")["conclusion"] == "failure"
    assert fields("Preview build failed")["conclusion"] == "failure"
    unlinked = fields("Workspace not connected", jira_installation=None)
    assert unlinked["conclusion"] == "neutral" and "does not block" in unlinked["output"]["title"]
    assert fields("x", issue_key=None)["conclusion"] == "neutral"
    assert fields("Testing")["details_url"] == f"{site}/browse/KAN-3"


def test_issue_keys_only_from_real_projects():
    from testninja_backend.pullrequests import find_issue_key
    assert find_issue_key("dependabot/npm/vite-6.1", "Bump vite to 6.1") == "VITE-6"
    assert find_issue_key("dependabot/npm/vite-6.1", "Bump vite", projects={"KAN"}) is None
    assert find_issue_key("fix/vite-6-and-kan-3", None, projects={"KAN"}) == "KAN-3"
    assert find_issue_key("feature/x", "KAN-12: title", projects={"KAN", "WEB"}) == "KAN-12"


def test_comment_names_one_blocker():
    from testninja_backend.pullrequests import render_comment
    wall = "Vercel asks for a login before the preview loads (Vercel Authentication)."
    st = {"status": "Awaiting approval", "current": {"state": "finished", "trigger": "pr"},
          "results": [{"position": i, "criterion": f"c{i}", "status": "could_not_verify",
                       "main_status": None, "blocker": wall} for i in (1, 2)],
          "approval": None, "baseline": None, "earlier": []}
    body = render_comment({"issue_key": "KAN-3", "state": "open", "head_commit": "abc1234"}, st,
                          "https://acme.atlassian.net")
    assert wall in body and body.count(wall) == 1


def test_deployment_records_choose_the_preview():
    from testninja_backend import previews
    found = previews.Discovery()
    # Unit-level: discover() needs a database, so check the ranking and the note on their own.
    a = previews.Candidate("https://app-pr-3.onrender.com", "deployment", "Render (pr-3)")
    b = previews.Candidate("https://app-git-x.vercel.app", "build_status", "Vercel")
    assert previews.choose([b, a], [])[0] is a
    previews.compose_note(found, commit="abc1234def", sts={"building": [], "failed": [],
                                                          "passed": [], "unknown_links": []},
                          reported_failed=[], reported_building=["Preview – app"],
                          waiting_on=None, unknown_comment_links=[], patterns=[])
    assert found.state == "waiting" and "**Preview – app**" in found.note


def test_github_flow(gh):
    c = gh
    jira_inst = f"jira-{uuid.uuid4().hex[:6]}"
    inst = random.randint(10**8, 10**9)
    repo = {"id": random.randint(10**8, 10**9), "name": "ninja-tasks",
            "full_name": "acme/ninja-tasks", "owner": {"login": "acme"}}
    full = repo["full_name"]
    settings = tok(APP_UUID, jira_inst, "testninja-settings", account="acct-admin")
    jira = lambda account="acct-reviewer": tok(APP_UUID, jira_inst, "testninja-context",  # noqa: E731
                                               account=account)
    post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"}, jira())

    # Signatures are checked; the installation arrives before anyone connects it.
    assert hook(c, "ping", {}, secret="wrong").status_code == 401
    assert hook(c, "installation", {"action": "created", "installation": {
        "id": inst, "account": {"login": "acme", "id": 7, "type": "Organization"}}}).status_code == 200

    # Connect GitHub: only a Jira admin gets the install link; GitHub's callback links the
    # installation only when the signed-in user can manage it.
    assert post(c, "/forge/settings/github/connect", {}, jira()).status_code == 403
    url = post(c, "/forge/settings/github/connect", {}, settings).json()["url"]
    assert url.startswith("https://github.com/apps/testninja/installations/new?state=")
    c.users["stranger"] = {"id": 1, "login": "stranger", "installs": [123]}
    r = c.get("/github/callback", params={"code": "stranger", "state": state_of(url),
                                          "installation_id": str(inst), "setup_action": "install"})
    assert r.status_code == 400 and "cannot manage" in r.text
    c.users["admin"] = {"id": 2, "login": "acme-admin", "installs": [inst]}
    r = c.get("/github/callback", params={"code": "admin", "state": "forged",
                                          "installation_id": str(inst)})
    assert "Connect GitHub" in r.text      # no valid state: links nothing
    r = c.get("/github/callback", params={"code": "admin", "state": state_of(url),
                                          "installation_id": str(inst), "setup_action": "install"})
    assert r.status_code == 200 and "GitHub is connected" in r.text
    view = post(c, "/forge/settings/github/get", {}, settings).json()
    assert view["configured"] and view["installations"][0]["account"] == "acme"
    assert view["myLogin"] == "acme-admin"

    # A pull request while Vercel is still deploying: waiting, with a queued check.
    head = "abc1234" + uuid.uuid4().hex[:9]
    FakeGitHub.deployments_by_sha[head] = [
        {"id": 1, "environment": "Preview – ninja-tasks-gh", "state": "in_progress", "url": None,
         "by": "Vercel", "production": False}]
    FakeGitHub.prs[(full, 5)] = gh_pr(repo, 5, head)
    assert hook(c, "pull_request", {"action": "opened", "installation": {"id": inst},
                                    "repository": repo, "pull_request": FakeGitHub.prs[(full, 5)]}
                ).json()["ok"]
    c.drain()
    assert not c.launched
    first_check = FakeGitHub.check_calls[-1]
    assert first_check[0] == "create" and first_check[2]["status"] == "queued"
    assert first_check[2]["head_sha"] == head and first_check[2]["name"] == "TestNinja"
    assert "Waiting for **Preview – ninja-tasks-gh** to finish" in FakeGitHub.posted[-1][1]

    # The deployment succeeds: its address is the preview, and testing starts.
    preview = "https://ninja-tasks-gh-abc123-acme.vercel.app"
    FakeGitHub.deployments_by_sha[head] = [{**FakeGitHub.deployments_by_sha[head][0],
                                            "state": "success", "url": preview}]
    hook(c, "deployment_status", {"action": "created", "installation": {"id": inst},
                                  "repository": repo, "deployment": {"sha": head}})
    c.drain()
    assert len(c.launched) == 1
    prs = post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"}, jira()).json()["pullRequests"]
    gpr = next(p for p in prs if p["host"] == "github")
    assert gpr["previewUrl"] == preview and gpr["previewSource"] == "deployment"
    assert gpr["url"] == f"https://github.com/{full}/pull/5" and gpr["authorAccountId"] is None
    assert latest(head)["status"] == "in_progress"
    assert "from the commit's GitHub deployment" in FakeGitHub.posted[-1][1]
    calls = len(FakeGitHub.check_calls)
    hook(c, "status", {"installation": {"id": inst}, "repository": repo, "sha": head})
    c.drain()
    assert len(FakeGitHub.check_calls) == calls      # nothing changed: no update sent

    # Our own check run's events never loop back; another app's finished check re-syncs.
    hook(c, "check_run", {"action": "completed", "installation": {"id": inst}, "repository": repo,
                          "check_run": {"app": {"id": int(APP_ID)}, "head_sha": head}})
    c.drain()
    assert len(FakeGitHub.check_calls) == calls

    # A failure: the check asks for action, and approving needs a linked GitHub account.
    from test_pullrequests import finish
    finish(c, c.launched[0], ["passed", "failed"])
    assert latest(head)["conclusion"] == "action_required"
    assert latest(head)["output"]["title"] == "Awaiting approval"
    decision = {"pullRequestId": gpr["id"], "decision": "approved", "reason": "Known issue"}
    r = post(c, "/forge/jira/review", decision, jira("acct-dev"))
    assert r.status_code == 403 and r.json()["detail"]["action"] == "github_sign_in"
    link = post(c, "/forge/jira/github/sign-in", {}, jira("acct-dev")).json()["url"]
    assert link.startswith("https://github.com/login/oauth/authorize?")
    c.users["dev"] = {"id": 555, "login": "dev"}
    assert "Signed in as dev" in c.get("/github/callback",
                                       params={"code": "dev", "state": state_of(link)}).text
    r = post(c, "/forge/jira/review", decision, jira("acct-dev"))
    assert r.status_code == 403 and "You opened this pull request" in r.json()["detail"]["error"]

    # A comment command: quoted reply, a reaction, a new run on a phone-sized screen.
    hook(c, "issue_comment", {"action": "created", "installation": {"id": inst},
                              "repository": repo, "issue": {"number": 5, "pull_request": {}},
                              "comment": {"id": 9001, "body": "/testninja re-run on a phone",
                                          "user": {"login": "dev"}}})
    c.drain()
    assert FakeGitHub.reactions == [9001] and len(c.launched) == 2
    # The finished check cannot go back to "in progress": the re-run gets a new one.
    assert latest(head)["status"] == "in_progress" and len(FakeGitHub.checks) == 2
    assert FakeGitHub.posted[-2][1].startswith("> /testninja re-run on a phone\n\nTesting commit")
    # TestNinja's own comments are never commands.
    hook(c, "issue_comment", {"action": "created", "installation": {"id": inst},
                              "repository": repo, "issue": {"number": 5, "pull_request": {}},
                              "comment": {"id": 9002, "body": "/testninja re-run",
                                          "performed_via_github_app": {"id": int(APP_ID)}}})
    c.drain()
    assert len(c.launched) == 2

    # Re-run from the check in GitHub, once the phone run is done.
    finish(c, c.launched[1], ["passed", "passed"])
    hook(c, "check_run", {"action": "rerequested", "installation": {"id": inst},
                          "repository": repo, "sender": {"login": "dev"},
                          "check_run": {"app": {"id": int(APP_ID)}, "head_sha": head}})
    c.drain()
    assert len(c.launched) == 3
    finish(c, c.launched[2], ["passed", "passed"])

    # Another reviewer signs in with GitHub and approves: the check passes.
    link = post(c, "/forge/jira/github/sign-in", {}, jira()).json()["url"]
    c.users["rev"] = {"id": 777, "login": "reviewer"}
    c.get("/github/callback", params={"code": "rev", "state": state_of(link)})
    r = post(c, "/forge/jira/review", {"pullRequestId": gpr["id"], "decision": "approved"}, jira())
    assert r.status_code == 200
    assert latest(head)["conclusion"] == "success"

    # A new commit: a new check on it, and the old one is closed as outdated.
    new_head = "fed9876" + uuid.uuid4().hex[:9]
    FakeGitHub.deployments_by_sha[new_head] = [{"id": 2, "environment": "Preview – ninja-tasks-gh",
                                                "state": "queued", "url": None, "by": "Vercel"}]
    hook(c, "pull_request", {"action": "synchronize", "installation": {"id": inst},
                             "repository": repo, "pull_request": gh_pr(repo, 5, new_head)})
    c.drain()
    assert FakeGitHub.check_calls[-1][0] == "create" and latest(new_head)["status"] == "queued"
    # The old check was already complete (approved), so it is left as it was.
    assert latest(head)["conclusion"] == "success"

    # A fork's pull request: tested without the site's test account.
    assert post(c, "/forge/settings/accounts/save", {"label": "Reviewer", "username": "rev@acme.dev",
                                                     "password": "pw", "loginUrl": preview},
                settings).status_code == 200
    fork_head = "0f0f0f0" + uuid.uuid4().hex[:9]
    FakeGitHub.deployments_by_sha[fork_head] = [{"id": 3, "environment": "Preview", "state":
                                                 "success", "url": preview.replace("abc", "f0f")}]
    hook(c, "pull_request", {"action": "opened", "installation": {"id": inst}, "repository": repo,
                             "pull_request": gh_pr(repo, 6, fork_head, fork=True)})
    c.drain()
    assert "comes from a fork" in FakeGitHub.posted[-1][1]
    from testninja_backend.launcher import run_token
    run_id = c.launched[-1]
    inputs = c.get(f"/runner/runs/{run_id}",
                   headers={"Authorization": f"Bearer {run_token(run_id)}"}).json()
    assert inputs["account"] is None

    # Nothing to test (a dependency update without a work item key): no comment, and a neutral
    # check that does not block the merge.
    posted = len(FakeGitHub.posted)
    bump = {**gh_pr(repo, 7, "1a2b3c4" + uuid.uuid4().hex[:9], title="Bump vite to 6.1"),
            "head": {"ref": "dependabot/npm/vite-6.1", "sha": "1a2b3c4d5e6f7a8b",
                     "repo": {"id": repo["id"]}}}
    hook(c, "pull_request", {"action": "opened", "installation": {"id": inst}, "repository": repo,
                             "pull_request": bump})
    c.drain()
    assert len(FakeGitHub.posted) == posted
    last = FakeGitHub.check_calls[-1][2]
    assert last["head_sha"] == "1a2b3c4d5e6f7a8b" and last["conclusion"] == "neutral"

    # Disconnecting: pull requests in that account no longer report to this site.
    view = post(c, "/forge/settings/github/disconnect", {"installationId": str(inst)},
                settings).json()
    assert view["installations"] == []


def test_comment_layout(monkeypatch):
    """The comment's parts on both hosts, and tester text made safe to post."""
    from testninja_backend import comment, media
    monkeypatch.setenv("TESTNINJA_RUNNER_SECRET", "test-secret")
    monkeypatch.setenv("TESTNINJA_PUBLIC_URL", "https://backend.example")
    assert media.allowed("private", True) and not media.allowed("private", False)
    assert not media.allowed("private", None) and media.allowed("always", False)
    assert not media.allowed("never", True)
    assert media.sign("r1", "criterion-2.gif") != media.sign("r2", "criterion-2.gif")
    raw = ('Typing into (`@e41`) showed "x" ![img](https://evil.test/a.png) and '
           '[click](https://evil.test) for @octocat <script>alert(1)</script>')
    safe = comment.clean(raw)
    assert "@e41" not in safe and "evil.test" not in safe and "@​octocat" in safe
    assert "\\<script>" in safe and "click" in safe

    run = {"id": "11111111-1111-1111-1111-111111111111", "state": "finished",
           "trigger": "push", "steering": None, "viewport": "desktop"}
    results = [{"position": 1, "criterion": "Search finds tasks", "status": "passed",
                "main_status": None, "blocker": None},
               {"position": 2, "criterion": "Search ignores case", "status": "failed",
                "main_status": "passed", "blocker": None}]
    st = {"status": "Awaiting approval", "current": run, "results": results, "approval": None,
          "baseline": {"state": "finished", "branch": "main", "commit": "3e5b9f9aaaa",
                       "note": None},
          "earlier": [{"commit_sha": "0123456789", "summary": "1 of 2 criteria passed, 1 failed.",
                       "state": "finished"}]}
    pr = {"host": "github", "issue_key": "KAN-3", "state": "open", "head_commit": "abc1234def",
          "preview_url": "https://p.example", "preview_source": "deployment"}
    ctx = {"site": "https://acme.atlassian.net", "flavor": "github", "media": True,
           "run_id": run["id"], "account": "Riley",
           "ticket": {"summary": "Search tasks by title",
                      "links": [{"url": "https://acme.atlassian.net/wiki/x", "title": "Search spec",
                                 "confluence": True}]},
           "details": {2: {"position": 2, "expected": "Shows the task.",
                           "observed": "- Typed `PLAN` (`@e6`)\n- Saw nothing", "started": 93.7,
                           "shot": True, "clip": True}},
           "evidence": {"recording": True, "console": 2, "requests": 0}}
    gh = comment.render(pr, st, ctx)
    assert gh.startswith("### 👀 TestNinja: Awaiting approval")
    assert "**[KAN-3](https://acme.atlassian.net/browse/KAN-3): Search tasks by title**" in gh
    assert "📄 [Search spec](https://acme.atlassian.net/wiki/x)" in gh
    assert "> [!CAUTION]" in gh and "1 failure is new in this pull request" in gh
    assert "| ❌ | Search ignores case | **Failed**, passes on `main` |" in gh
    assert "#### ❌ 2. Search ignores case" in gh and "**Expected:** Shows the task." in gh
    assert "@e6" not in gh and "/media/" in gh and "criterion-2.gif" in gh
    assert "Watch this step in the recording from 1:33" in gh and "&c=2" in gh
    assert "2 console errors" in gh and "<details><summary>Earlier rounds (1)</summary>" in gh
    bb = comment.render(pr, st, {**ctx, "flavor": "bitbucket"})
    assert "> **Failed:** **1 of 2 criteria passed, 1 failed.**" in bb
    assert "<details>" not in bb and "<img" not in bb and "[![Criterion 2" in bb
    # Bitbucket gives table columns equal widths, so the criteria are a list there.
    assert "- ❌ Search ignores case · **Failed**, passes on `main`" in bb and "| ❌ |" not in bb
    # Pictures off: no picture addresses, a pointer to Jira instead.
    off = comment.render(pr, st, {**ctx, "media": False})
    assert "/media/" not in off and "/watch/" not in off
    assert "Screenshots and the recording are on [KAN-3]" in off
