"""Previews on any hosting: the TestNinja step, the team's addresses, address rules, preview
access, trust for test passwords, and the notes a pull request shows while it waits."""

import uuid

from test_api import APP_UUID
from test_pullrequests import BB_APP, FakeBitbucket, env, post, tok  # noqa: F401  (fixture)

from testninja_backend import previews as pv


# ---------------------------------------------------------------- pure helpers

def test_patterns():
    assert pv.normalise_pattern("https://*.Preview.acme.com/path?q=1") == "*.preview.acme.com"
    assert pv.normalise_pattern("staging.acme.com:8443") == "staging.acme.com"
    assert pv.normalise_pattern("localhost") is None
    assert pv.normalise_pattern("*") is None
    assert pv.pattern_problem("*.vercel.app").startswith("Anyone can publish a site on vercel.app")
    assert pv.pattern_problem("*.com")
    assert pv.pattern_problem("my-app-*.vercel.app") is None
    assert pv.pattern_problem("*.preview.acme.com") is None
    assert pv.host_matches("pr-4.preview.acme.com", "*.preview.acme.com")
    assert pv.host_matches("a.b.preview.acme.com", "*.preview.acme.com")
    assert not pv.host_matches("preview.acme.com", "*.preview.acme.com")
    assert not pv.host_matches("evil.com", "*.preview.acme.com")
    assert pv.host_matches("my-app-git-x-team.vercel.app", "my-app-*.vercel.app")
    assert pv.first_match("ninja-web-x.vercel.app", ["*.acme.com", "ninja-web-*.vercel.app"]) == 1


def test_templates():
    url = pv.render_template("https://pr-{pr}.{repo}.acme.com/{branch}?c={short}", pr=42,
                             branch="Feature/KAN-3 search", commit="abcdef1234", repo="ws/Web_App")
    assert url == "https://pr-42.web-app.acme.com/feature-kan-3-search?c=abcdef1"
    assert pv.render_template("https://pr-{pr}.acme.com", pr=None, branch="main",
                              commit="a" * 40, repo="ws/web") is None
    assert pv.template_problem("pr-{pr}.acme.com") == "The address must start with https://"
    assert "Unknown placeholder {number}" in pv.template_problem("https://pr-{number}.acme.com")
    assert pv.template_problem("https://pr-{pr}.preview.acme.com") is None


def test_statuses_and_choice():
    statuses = [
        {"state": "SUCCESSFUL", "name": "Storybook", "url": "https://ninja-storybook-x.vercel.app"},
        {"state": "SUCCESSFUL", "name": "Web", "url": "https://ninja-web-x.vercel.app"},
        {"state": "SUCCESSFUL", "name": "Pipeline #45",
         "url": "https://bitbucket.org/acme/web/pipelines/results/45"},
        {"state": "SUCCESSFUL", "name": "Deploy", "description": "Live at https://pr-4.acme.dev."},
        {"state": "INPROGRESS", "name": "E2E"},
        {"state": "FAILED", "name": "Lint"},
    ]
    found = pv.read_statuses(statuses, ["ninja-web-*.vercel.app"])
    assert found["building"] == ["E2E"] and found["failed"] == ["Lint"]
    assert found["unknown_links"] == [("Deploy", "https://pr-4.acme.dev")]
    ordered = pv.choose(found["candidates"], ["ninja-web-*.vercel.app"])
    assert ordered[0].url == "https://ninja-web-x.vercel.app"           # the team's own first
    untrusted = pv.Candidate("https://copy.vercel.app", "comment", trusted=False)
    assert pv.choose([untrusted, pv.Candidate("https://a.acme.com", "address_rule")],
                     [])[0].source == "address_rule"


def test_response_problems_and_access_headers():
    assert pv.describe_response({"status": 200}) == (True, None)
    assert "Vercel Authentication" in pv.describe_response(
        {"status": 401, "headers": {"Server": "Vercel"}})[1]
    assert "Cloudflare Access" in pv.describe_response(
        {"status": 302, "location": "https://acme.cloudflareaccess.com/cdn-cgi/access/login"})[1]
    assert "username and password" in pv.describe_response(
        {"status": 401, "headers": {"WWW-Authenticate": 'Basic realm="preview"'}})[1]
    assert pv.describe_response({"status": 302, "location": "https://app.acme.com/login"})[0]
    rows = [{"addresses": "*.preview.acme.com", "kind": "vercel", "name": None, "secret": "s1"},
            {"addresses": "*.preview.acme.com", "kind": "basic", "name": "qa", "secret": "pw"},
            {"addresses": "other.acme.com", "kind": "header", "name": "X-Key", "secret": "k"}]
    headers = pv.access_headers_from(rows, "https://pr-1.preview.acme.com/x")
    assert headers["x-vercel-protection-bypass"] == "s1"
    assert headers["Authorization"] == "Basic cWE6cHc="
    assert "X-Key" not in headers
    assert pv.access_headers_from(rows, "https://evil.com") == {}


# ---------------------------------------------------------------- flows against the database

def setup_site(c, ws):
    jira_inst, bb_inst = f"jira-{uuid.uuid4().hex[:6]}", f"bb-{uuid.uuid4().hex[:6]}"
    post(c, "/forge/token-refresh", {}, tok(BB_APP, bb_inst, "testninja-token", workspace=ws))
    post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"},
         tok(APP_UUID, jira_inst, "testninja-context"))
    post(c, "/forge/settings/bitbucket/link", {"installationId": bb_inst},
         tok(APP_UUID, jira_inst, "testninja-settings"))
    return jira_inst, bb_inst


def open_pr(c, bb_inst, ws, repo, number, head, title="KAN-3 search"):
    FakeBitbucket.prs[(repo, number)] = {
        "id": number, "title": title, "state": "OPEN", "draft": False,
        "author": {"account_id": "acct-author"},
        "source": {"branch": {"name": f"feature/kan-3-{number}"}, "commit": {"hash": head}},
        "destination": {"branch": {"name": "main"}, "commit": {"hash": "0" * 12},
                        "repository": {"name": "web", "full_name": "acme/web"}},
        "description": ""}
    post(c, "/forge/bitbucket/events", {"eventType": "avi:bitbucket:created:pullrequest",
                                        "workspace": {"uuid": ws}, "repository": {"uuid": repo},
                                        "pullrequest": {"id": number}},
         tok(BB_APP, bb_inst, "testninja-pr-events", workspace=ws))
    c.drain()


def runner_inputs(c, run_id):
    from testninja_backend.launcher import run_token
    return c.get(f"/runner/runs/{run_id}",
                 headers={"Authorization": f"Bearer {run_token(run_id)}"}).json()


def test_pipeline_step_access_and_trust(env):
    c = env
    ws = "{ws-" + uuid.uuid4().hex[:6] + "}"
    repo = "{repo-" + uuid.uuid4().hex[:6] + "}"
    jira_inst, bb_inst = setup_site(c, ws)
    settings = lambda: tok(APP_UUID, jira_inst, "testninja-settings")  # noqa: E731
    head = "a1b2c3d4e5f6a7b8c9d0a1b2c3d4e5f6a7b8c9d0"
    FakeBitbucket.comment_list = []
    FakeBitbucket.status_lists = {head: [{"state": "SUCCESSFUL", "name": "Pipeline #45",
                                          "url": "https://bitbucket.org/acme/web/pipelines/45"}]}

    # The pipeline passed but said nothing about a preview: the PR says so, and how to fix it.
    open_pr(c, bb_inst, ws, repo, 11, head)
    assert c.launched == []
    body = FakeBitbucket.comments_posted[-1][1]
    assert "TestNinja: Waiting for preview" in body
    assert "**Pipeline #45** passed on commit `a1b2c3d` but did not say where" in body

    # The settings page: no key yet; creating one shows it once.
    view = post(c, "/forge/settings/previews/get", {}, settings()).json()
    assert view["key"] is None and view["reportUrl"].endswith("/report/deployment")
    assert post(c, "/forge/settings/previews/key", {},
                tok(APP_UUID, jira_inst, "testninja-context")).status_code == 403
    made = post(c, "/forge/settings/previews/key", {}, settings()).json()
    key = made["newKey"]
    assert key.startswith("tnk_") and made["key"]["hint"] == key[-4:]

    # The TestNinja step: a wrong key and an unconnected repository are refused.
    report = {"url": "https://pr-11.preview.acme.com", "commit": head,
              "repository": "acme/web", "workspaceUuid": ws, "environment": "preview"}
    assert c.post("/report/deployment", json=report,
                  headers={"Authorization": "Bearer tnk_wrong"}).status_code == 401
    r = c.post("/report/deployment", json={**report, "repository": "strangers/app",
                                           "workspaceUuid": "{other}"},
               headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 400 and "not in a Bitbucket workspace" in r.json()["detail"]["error"]

    # A good report: the PR is tested at that address, which is trusted for sign-in.
    r = c.post("/report/deployment", json=report, headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 200 and r.json()["pullRequests"] == [11]
    assert "will test commit a1b2c3d at https://pr-11.preview.acme.com" in r.json()["message"]
    c.drain()
    assert len(c.launched) == 1
    inputs = runner_inputs(c, c.launched[0])
    assert inputs["previewUrl"] == "https://pr-11.preview.acme.com"
    assert "pr-11.preview.acme.com" in inputs["passwordHosts"]
    assert "[Preview](https://pr-11.preview.acme.com) reported by your pipeline" in \
        FakeBitbucket.comments_posted[-1][1]

    # Preview access: the secret reaches the runner for this address only, never the page.
    assert post(c, "/forge/settings/previews/access/save",
                {"addresses": "*.preview.acme.com", "kind": "vercel", "secret": "bypass-123"},
                settings()).status_code == 200
    view = post(c, "/forge/settings/previews/get", {}, settings()).json()
    assert view["access"][0]["kind"] == "vercel" and "bypass-123" not in str(view)
    from testninja_backend.launcher import run_token
    access = c.get(f"/runner/runs/{c.launched[0]}/access",
                   headers={"Authorization": f"Bearer {run_token(c.launched[0])}"}).json()
    assert access["headers"]["x-vercel-protection-bypass"] == "bypass-123"

    # A later report of another commit at the same address supersedes this one.
    other = "f" * 40
    c.post("/report/deployment", json={**report, "commit": other},
           headers={"Authorization": f"Bearer {key}"})

    async def live():
        from testninja_backend import db
        async with db.pool.connection() as conn:
            return await pv.reported(conn, jira=jira_inst, host="bitbucket", repo_uuid=None,
                                     repo_full_name="acme/web", commit=head)
    assert c.portal.call(live) == []

    # A link in a comment on a shared host is used, but no password is typed there.
    head2 = "b" * 40
    FakeBitbucket.status_lists[head2] = []
    FakeBitbucket.comment_list = [{"id": 5, "content": {"raw": "Try https://copy-of-app.vercel.app"}}]
    open_pr(c, bb_inst, ws, repo, 12, head2)
    assert len(c.launched) == 2
    inputs = runner_inputs(c, c.launched[1])
    assert inputs["previewUrl"] == "https://copy-of-app.vercel.app"
    assert "copy-of-app.vercel.app" not in inputs["passwordHosts"]
    assert "will not type a test password on `copy-of-app.vercel.app`" in \
        FakeBitbucket.comments_posted[-1][1]


def test_waiting_reasons_addresses_and_rules(env, monkeypatch):
    c = env
    ws = "{ws-" + uuid.uuid4().hex[:6] + "}"
    repo = "{repo-" + uuid.uuid4().hex[:6] + "}"
    jira_inst, bb_inst = setup_site(c, ws)
    settings = lambda: tok(APP_UUID, jira_inst, "testninja-settings")  # noqa: E731
    FakeBitbucket.comment_list = []

    # A failed build: the merge check and the comment say so.
    head = "c" * 40
    FakeBitbucket.status_lists[head] = [{"state": "FAILED", "name": "Deploy preview"}]
    open_pr(c, bb_inst, ws, repo, 21, head)
    assert "**Deploy preview** failed on commit `ccccccc`" in FakeBitbucket.comments_posted[-1][1]
    mc = post(c, "/forge/bitbucket/merge-check",
              {"repository": {"uuid": repo}, "pullrequest": {"id": 21}},
              tok(BB_APP, bb_inst, "testninja-merge-check", workspace=ws)).json()
    assert mc == {"success": False, "message": "TestNinja: Preview build failed"}

    # A preview on the team's own domain is not trusted until it is one of their addresses.
    head = "d" * 40
    FakeBitbucket.status_lists[head] = [{"state": "SUCCESSFUL", "name": "Deploy preview",
                                         "url": "https://pr-22.acme.dev"}]
    open_pr(c, bb_inst, ws, repo, 22, head)
    assert c.launched == []
    assert "add `*.acme.dev` under **Previews**" in FakeBitbucket.comments_posted[-1][1]
    r = post(c, "/forge/settings/previews/addresses", {"addresses": ["*.vercel.app"]}, settings())
    assert r.status_code == 400 and "Anyone can publish" in r.json()["detail"]["error"]
    r = post(c, "/forge/settings/previews/addresses", {"addresses": ["https://*.acme.dev/"]},
             settings())
    assert r.json()["addresses"] == ["*.acme.dev"]
    c.drain()
    assert len(c.launched) == 1
    assert runner_inputs(c, c.launched[0])["previewUrl"] == "https://pr-22.acme.dev"

    # An address rule with a version page: the PR waits until the page shows the commit.
    page = {"body": "version: 0000000"}

    async def fake_fetch(url, headers=None, **kw):
        return {"status": 200, "headers": {}, "body": page["body"], "url": url}
    monkeypatch.setattr(pv, "fetch", fake_fetch)
    r = post(c, "/forge/settings/previews/rules/save",
             {"template": "https://pr-{pr}.preview.acme.com", "versionPath": "/version.json",
              "repository": "acme/web"}, settings())
    assert r.json()["rules"][0]["template"] == "https://pr-{pr}.preview.acme.com"
    assert post(c, "/forge/settings/previews/rules/save", {"template": "pr-{pr}.acme.com"},
                settings()).status_code == 400
    head = "e" * 40
    FakeBitbucket.status_lists[head] = [{"state": "SUCCESSFUL", "name": "Pipeline #7"}]
    open_pr(c, bb_inst, ws, repo, 23, head)
    assert len(c.launched) == 1
    assert "Waiting for `https://pr-23.preview.acme.com/version.json` to show commit `eeeeeee`" \
        in FakeBitbucket.comments_posted[-1][1]

    # The page updates; the scheduled check every few minutes finds it and starts the run.
    page["body"] = '{"commit": "eeeeeeeeee"}'
    post(c, "/forge/token-refresh", {}, tok(APP_UUID, jira_inst, "testninja-token-refresh"))
    c.drain()
    assert len(c.launched) == 2
    assert runner_inputs(c, c.launched[1])["previewUrl"] == "https://pr-23.preview.acme.com"

    # Check my setup reports each open pull request without changing anything.
    async def reachable(url, headers=None, **kw):
        return {"status": 401, "headers": {"server": "Vercel"}, "body": "", "url": url}
    monkeypatch.setattr(pv, "fetch", reachable)
    checked = post(c, "/forge/settings/previews/check", {}, settings()).json()["pullRequests"]
    by_number = {p["number"]: p for p in checked}
    assert "failed on commit" in by_number[21]["note"]
    assert by_number[22]["preview"] == "https://pr-22.acme.dev"
    assert by_number[22]["reachable"] is False and "Vercel" in by_number[22]["problem"]
    assert len(c.launched) == 2
