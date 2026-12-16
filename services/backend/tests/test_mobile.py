"""Mobile apps against the database: a pipeline hands over an app build, the pull request is
tested on a cloud phone, the runner gets the build and device, and the results carry the
phone's recording. Storage signing and the build file reading are faked."""

import uuid

from test_api import APP_UUID
from test_previews import open_pr, runner_inputs, setup_site
from test_pullrequests import FakeBitbucket, env, post, tok  # noqa: F401  (fixture)


def fake_storage(monkeypatch):
    from testninja_backend import builds, launcher
    signed = []

    async def upload_link(path, content_type, minutes=60):
        signed.append((path, content_type))
        return f"https://storage.example/put/{path}"

    async def get_link(path, minutes=60):
        return f"https://storage.example/get/{path}" if path else None

    async def inspect(path, platform):
        if path.endswith("broken.apk"):
            return {"size": 10, "problem": "The .apk has no AndroidManifest.xml."}
        return {"size": 5_000_000, "appId": "com.acme.tasks", "appName": "Tasks",
                "version": "1.4", "buildNumber": "12"}

    monkeypatch.setattr(launcher, "signed_upload_url", upload_link)
    monkeypatch.setattr(launcher, "signed_url", get_link)
    monkeypatch.setattr(builds, "inspect_stored", inspect)
    return signed


def test_mobile_pull_request_flow(env, monkeypatch):
    c = env
    signed = fake_storage(monkeypatch)
    ws = "{ws-" + uuid.uuid4().hex[:6] + "}"
    repo = "{repo-" + uuid.uuid4().hex[:6] + "}"
    jira_inst, bb_inst = setup_site(c, ws)
    settings = lambda: tok(APP_UUID, jira_inst, "testninja-settings")  # noqa: E731
    key = post(c, "/forge/settings/previews/key", {}, settings()).json()["newKey"]
    auth = {"Authorization": f"Bearer {key}"}
    head = "b1c2d3e4f5a6b7c8d9e0b1c2d3e4f5a6b7c8d9e0"
    # A mobile app: no preview anywhere.
    FakeBitbucket.comment_list = []
    FakeBitbucket.status_lists = {head: []}
    open_pr(c, bb_inst, ws, repo, 21, head)
    assert c.launched == []

    # The TestNinja step: an .aab and an .ipa are turned away with what to do instead.
    base = {"commit": head, "repository": "acme/web", "workspaceUuid": ws,
            "branch": "feature/kan-3-21", "pullRequest": 21}
    r = c.post("/report/build", json={**base, "fileName": "app-release.aab"}, headers=auth)
    assert r.status_code == 400 and "apk" in r.json()["detail"]["error"].lower()
    r = c.post("/report/build", json={**base, "fileName": "Tasks.ipa", "platform": "ios"},
               headers=auth)
    assert r.status_code == 400 and "simulator" in r.json()["detail"]["error"]

    # A good build: an upload link, then complete; the pull request is tested on the phone.
    r = c.post("/report/build", json={**base, "fileName": "app-debug.apk", "size": 5_000_000},
               headers=auth)
    assert r.status_code == 200, r.text
    made = r.json()
    assert made["uploadUrl"].startswith("https://storage.example/put/")
    assert made["uploadHeaders"]["Content-Type"] == "application/vnd.android.package-archive"
    assert signed[-1][0].endswith("/app-debug.apk")
    done = c.post(f"/report/build/{made['buildId']}/complete", headers=auth)
    assert done.status_code == 200, done.text
    assert done.json()["build"]["appId"] == "com.acme.tasks"
    assert done.json()["pullRequests"] == [21]
    assert "Android build Tasks 1.4" in done.json()["message"]
    c.drain()
    assert len(c.launched) == 1
    run_id = c.launched[0]
    inputs = runner_inputs(c, run_id)
    assert inputs["previewUrl"] is None
    assert {cr["screen"] for cr in inputs["criteria"]} == {"android"}
    assert inputs["apps"]["android"]["appId"] == "com.acme.tasks"
    assert inputs["apps"]["android"]["downloadUrl"].startswith("https://storage.example/get/")
    assert inputs["devices"]["android"] == {"model": "phone", "os": "15"}
    comment = FakeBitbucket.comments_posted[-1][1]
    assert "📱 Android build Tasks 1.4 (12)" in comment

    # The runner reports a result and a phone recording.
    from testninja_backend.launcher import run_token
    rh = {"Authorization": f"Bearer {run_token(run_id)}"}
    c.post(f"/runner/runs/{run_id}/events", json={"type": "started", "model": "m"}, headers=rh)
    positions = [cr["position"] for cr in inputs["criteria"]]
    for p in positions:
        c.post(f"/runner/runs/{run_id}/events", headers=rh, json={
            "type": "result", "position": p, "status": "passed" if p > 1 else "failed",
            "expected": "x", "observed": "y", "startedAt": 1.0, "judgedAt": 5.0})
    # A phone that stopped later does not overwrite what was already judged.
    c.post(f"/runner/runs/{run_id}/events", headers=rh, json={
        "type": "result", "position": positions[0], "status": "could_not_verify",
        "observed": "stopped", "blocker": "stopped", "onlyIfPending": True})
    c.post(f"/runner/runs/{run_id}/events", headers=rh, json={
        "type": "finished", "usage": {"modelCalls": 3},
        "evidence": {"deviceRecordings": [{"screen": "android", "path": "x/recording-android.mp4",
                                           "seconds": 40.5, "device": "Android phone, Android 15"}],
                     "appProblems": [{"screen": "android", "kind": "crash",
                                      "text": "FATAL EXCEPTION: main"}],
                     "devices": {"android": "Android phone, Android 15"}}})
    c.drain()
    run = post(c, "/forge/jira/runs/get", {"runId": run_id},
               tok(APP_UUID, jira_inst, "testninja-context")).json()["run"]
    assert run["results"][0]["status"] == "failed"
    assert run["builds"]["android"]["appId"] == "com.acme.tasks"
    assert run["screens"] == ["android"]
    rec = run["evidence"]["deviceRecordings"][0]
    assert rec["screen"] == "android" and rec["url"].endswith("recording-android.mp4")
    assert "path" not in rec
    assert run["evidence"]["appProblems"][0]["kind"] == "crash"
    comment = FakeBitbucket.comments_posted[-1][1]
    assert "(Android)" in comment and "crashed 1 time" in comment

    # A new commit without its build yet: the pull request waits for it, not for a preview.
    newer = "c" * 40
    FakeBitbucket.status_lists[newer] = []
    open_pr(c, bb_inst, ws, repo, 21, newer)
    c.drain()
    assert len(c.launched) == 1
    waiting = FakeBitbucket.comments_posted[-1][1]
    assert "Waiting for the app build of commit `ccccccc`" in waiting
    assert "⏳" in waiting and "as soon as the TestNinja step" in waiting

    # A broken upload fails with its reason and starts nothing.
    r = c.post("/report/build", json={**base, "commit": newer, "fileName": "broken.apk"},
               headers=auth).json()
    bad = c.post(f"/report/build/{r['buildId']}/complete", headers=auth)
    assert bad.status_code == 400 and "AndroidManifest" in bad.json()["detail"]["error"]


def test_jira_panel_builds_and_app_runs(env, monkeypatch):
    c = env
    fake_storage(monkeypatch)
    inst = f"jira-{uuid.uuid4().hex[:6]}"
    t = lambda module="testninja-context": tok(APP_UUID, inst, module)  # noqa: E731
    issue = "KAN-7"
    post(c, "/forge/jira/issue-state", {"issueKey": issue}, t())

    # Nothing to test on a phone yet: the run says what is missing.
    r = post(c, "/forge/jira/runs", {"issueKey": issue, "screens": ["ios"]}, t())
    assert r.status_code == 400 and "No iOS build for KAN-7" in r.json()["detail"]["error"]

    # Upload from the panel (the browser PUTs the file), and a pasted link.
    up = post(c, "/forge/jira/builds/upload", {"issueKey": issue, "fileName": "Tasks.app.zip",
                                               "size": 1000}, t()).json()
    assert up["platform"] == "ios" and up["contentType"] == "application/zip"
    built = post(c, "/forge/jira/builds/complete", {"buildId": up["buildId"]}, t()).json()
    assert built["build"]["state"] == "ready" and built["build"]["source"] == "upload"
    link = post(c, "/forge/jira/builds/link", {"issueKey": issue, "platform": "android",
                                               "url": "https://example.com/app-debug.apk",
                                               "appId": "com.acme.tasks"}, t()).json()
    assert link["build"]["link"] == "https://example.com/app-debug.apk"
    listed = post(c, "/forge/jira/builds", {"issueKey": issue}, t()).json()
    assert {b["platform"] for b in listed["builds"]} == {"ios", "android"}
    assert "ipad" in listed["models"]["ios"]

    # A run on both phones, with an iPad for iOS; no preview needed.
    r = post(c, "/forge/jira/runs", {"issueKey": issue, "screens": ["android", "ios"],
                                     "devices": {"ios": {"model": "ipad", "os": "26"}}}, t())
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    assert run["screens"] == ["android", "ios"] and run["previewUrl"] is None
    assert run["devices"]["ios"]["model"] == "ipad"
    assert run["builds"]["android"]["source"] == "link"
    inputs = runner_inputs(c, run["id"])
    assert inputs["apps"]["android"]["downloadUrl"] == "https://example.com/app-debug.apk"
    assert len(inputs["criteria"]) == 2 * len(run["results"]) // 2

    # Web screens still need a preview.
    r = post(c, "/forge/jira/runs", {"issueKey": "KAN-8", "screens": ["desktop", "android"]},
             t())
    assert r.status_code == 400


def test_mobile_settings(env, monkeypatch):
    c = env
    fake_storage(monkeypatch)
    inst = f"jira-{uuid.uuid4().hex[:6]}"
    settings = tok(APP_UUID, inst, "testninja-settings")
    post(c, "/forge/jira/issue-state", {"issueKey": "KAN-3"},
         tok(APP_UUID, inst, "testninja-context"))
    view = post(c, "/forge/settings/mobile/get", {}, settings).json()
    assert view["settings"]["devices"]["ios"] == {"model": "iphone", "os": "26"}
    assert view["reportUrl"].endswith("/report/build")
    saved = post(c, "/forge/settings/mobile/save",
                 {"devices": {"android": {"model": "tablet", "os": "14"},
                              "ios": {"model": "nonsense", "os": "99"}},
                  "autoTest": False}, settings).json()
    assert saved["settings"]["devices"]["android"] == {"model": "tablet", "os": "14"}
    assert saved["settings"]["devices"]["ios"] == {"model": "iphone", "os": "26"}
    assert saved["settings"]["autoTest"] is False


def test_pull_request_waits_for_every_platform(env, monkeypatch):
    """Android and iPhone build in separate jobs: the run starts once both have arrived."""
    c = env
    fake_storage(monkeypatch)
    ws = "{ws-" + uuid.uuid4().hex[:6] + "}"
    repo = "{repo-" + uuid.uuid4().hex[:6] + "}"
    jira_inst, bb_inst = setup_site(c, ws)
    key = post(c, "/forge/settings/previews/key", {},
               tok(APP_UUID, jira_inst, "testninja-settings")).json()["newKey"]
    auth = {"Authorization": f"Bearer {key}"}

    def send(commit, file_name, platform=None):
        body = {"commit": commit, "repository": "acme/web", "workspaceUuid": ws,
                "fileName": file_name, **({"platform": platform} if platform else {})}
        made = c.post("/report/build", json=body, headers=auth).json()
        assert c.post(f"/report/build/{made['buildId']}/complete", headers=auth).status_code == 200

    # The main branch sends both platforms, so the repository builds for both.
    main = "a" * 40
    send(main, "app-debug.apk")
    send(main, "Tasks.app.zip")
    head = "d1" * 20
    FakeBitbucket.comment_list = []
    FakeBitbucket.status_lists = {head: []}
    open_pr(c, bb_inst, ws, repo, 31, head)
    send(head, "app-debug.apk")
    c.drain()
    assert c.launched == []
    assert "(iOS still building)" in FakeBitbucket.comments_posted[-1][1]
    send(head, "Tasks.app.zip")
    c.drain()
    assert len(c.launched) == 1
    inputs = runner_inputs(c, c.launched[0])
    assert {cr["screen"] for cr in inputs["criteria"]} == {"android", "ios"}

    # A re-run asked for in a comment works without a preview, on the phones it names.
    from testninja_backend import pullrequests
    pr_id = c.portal.call(pullrequests.find_pr_id, bb_inst, repo, 31)
    from testninja_backend.launcher import run_token
    run_id = c.launched[0]
    c.post(f"/runner/runs/{run_id}/events", json={"type": "finished", "usage": {}},
           headers={"Authorization": f"Bearer {run_token(run_id)}"})
    c.drain()

    async def ask():
        from testninja_backend import db
        async with db.pool.connection() as conn:
            pr = await pullrequests.load_pr(conn, pr_id)
            return await pullrequests.run_command(conn, pr, "acct-x",
                                                  pullrequests.parse_command(
                                                      "/testninja re-run on android"))
    reply = c.portal.call(ask)
    assert reply.startswith("Testing commit `d1d1d1d` again on Android"), reply
    assert {cr["screen"] for cr in runner_inputs(c, c.launched[-1])["criteria"]} == {"android"}
