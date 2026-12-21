"""The app map end to end through the API, on the real database: an exploration starts, its
explorers report screens, moves and problems, the map and a screen show them, designs and
platform comparisons are kept and reviewed, and the exploration closes."""

import uuid

import pytest
from fastapi.testclient import TestClient

from test_api import APP_UUID, FakeJwks  # noqa: F401  (loads .env)
from test_runs import _noop, forge, runner


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("FORGE_APP_ID", APP_UUID)
    monkeypatch.setenv("TESTNINJA_RUNNER_SECRET", "test-secret")
    from testninja_backend import forge_auth, launcher, main
    monkeypatch.setattr(forge_auth, "_jwks_client", lambda: FakeJwks())
    launched = []

    async def fake_launch(run_id):
        launched.append(run_id)
        return f"local-0-{run_id[:4]}"

    async def links(paths):
        return {p: f"https://signed.example/{p}" for p in paths if p}

    async def no_link(path, minutes=60):
        return f"https://signed.example/{path}" if path else None

    monkeypatch.setattr(launcher, "launch", fake_launch)
    monkeypatch.setattr(launcher, "cancel", lambda e: _noop())
    monkeypatch.setattr(launcher, "signed_url", no_link)
    monkeypatch.setattr(launcher, "signed_urls", links)
    with TestClient(main.app) as c:
        c.launched = launched
        yield c


def test_an_exploration_fills_the_map(client):
    inst = f"inst-map-{uuid.uuid4().hex[:8]}"
    host = f"map-{uuid.uuid4().hex[:6]}.example.app"
    base = f"https://{host}"
    r = forge(client, "/forge/map/explore", {"address": base, "explorers": 2, "minutes": 5,
                                             "focus": "Tasks\nSettings"}, installation=inst)
    assert r.status_code == 200, r.text
    e = r.json()["exploration"]
    assert e["state"] == "running" and len(e["explorers"]) == 2 and e["app"] == f"web:{host}"
    assert [x["focus"] for x in e["explorers"]] == ["Tasks", "Settings"]
    run_a, run_b = e["explorers"][0]["runId"], e["explorers"][1]["runId"]
    assert set(client.launched[-2:]) == {run_a, run_b}

    # A second exploration of the same app waits for the first.
    again = forge(client, "/forge/map/explore", {"address": base}, installation=inst)
    assert again.status_code == 409 and "already exploring" in again.text

    inputs = runner(client, run_a).json()
    assert inputs["purpose"] == "map" and inputs["exploration"]["explorer"] == 1
    assert inputs["exploration"]["focus"] == "Tasks" and inputs["exploration"]["minutes"] == 5
    assert inputs["designs"] == [] and inputs["platformChecks"] is True

    ev = lambda run, item: runner(client, run, "/events", {"type": "map", "item": item})  # noqa: E731
    assert runner(client, run_a, "/events", {"type": "started", "model": "m"}).json()["ok"]
    ev(run_a, {"kind": "screen", "platform": "web", "device": "desktop", "url": f"{base}/",
               "title": "Tasks", "imagePath": "x/map/1.webp", "width": 960, "height": 600,
               "elements": [{"t": "Add task", "r": "button", "b": [1, 2, 3, 4]}]})
    ev(run_a, {"kind": "screen", "platform": "web", "device": "desktop",
               "url": f"{base}/settings", "title": "Settings", "imagePath": "x/map/2.webp",
               "width": 960, "height": 600, "from": f"{base}/", "via": "Settings"})
    ev(run_b, {"kind": "screen", "platform": "web", "device": "desktop",
               "url": f"{base}/settings", "title": "Settings", "from": f"{base}/", "via": "Settings"})
    ev(run_a, {"kind": "screen", "platform": "web", "url": "https://accounts.other.com/login"})
    ev(run_a, {"kind": "problem", "platform": "web", "url": f"{base}/settings/billing",
               "problemKind": "request", "severity": "high", "title": "GET /api/invoices answered 500",
               "key": "GET /api/invoices 500", "evidence": {"url": f"{base}/api/invoices",
                                                            "method": "GET", "status": 500,
                                                            "imagePath": "x/map/p1.png"}})
    ev(run_b, {"kind": "problem", "platform": "web", "url": f"{base}/settings/billing",
               "problemKind": "request", "severity": "medium", "title": "GET /api/invoices answered 500",
               "key": "GET /api/invoices 500"})
    ev(run_a, {"kind": "summary", "text": "Covered tasks and settings."})

    # Explorer 2 asks for screens: the billing screen (known from the problem) is taken for it,
    # and not offered to explorer 1 again.
    nxt = runner(client, run_b, "/frontier?take=3").json()
    assert nxt["visited"] == 2 and nxt["next"] == [
        {"path": "/settings/billing", "title": None, "url": f"{base}/settings/billing"}]
    assert runner(client, run_a, "/frontier?take=3").json()["next"] == []

    # Both explorers reached the settings screen: the first keeps it, both count it, and an
    # explorer can ask who has been where.
    vis = runner(client, run_b, "/visited").json()
    assert vis["me"] == 2 and vis["visited"]["/settings"] == [1, 2] and vis["visited"]["/"] == [1]
    view = forge(client, "/forge/map/exploration", {"id": e["id"]},
                 installation=inst).json()["exploration"]
    assert [x["visited"] for x in view["explorers"]] == [2, 1]

    m = forge(client, "/forge/coverage/map", {"app": f"web:{host}", "days": 30}, installation=inst)
    assert m.status_code == 200, m.text
    data = m.json()
    by = {s["path"]: s for s in data["screens"]}
    assert set(by) >= {"/", "/settings", "/settings/billing"} and "/login" not in by
    assert by["/settings"]["explored"] and by["/settings"]["capture"]["url"] == "https://signed.example/x/map/2.webp"
    assert data["moves"] == [{"from": "/", "to": "/settings", "tests": 0, "explores": 2,
                              "via": [["Settings", 2]]}]
    assert data["summary"]["problems"]["high"] == 1

    s = forge(client, "/forge/map/screen", {"app": f"web:{host}", "path": "/settings"},
              installation=inst).json()["screen"]
    assert s["movesIn"][0]["path"] == "/" and s["movesIn"][0]["explores"] == 2
    assert s["captures"][0]["url"] == "https://signed.example/x/map/2.webp"
    assert s["design"] is None and s["compares"] == []

    probs = forge(client, "/forge/map/problems", {"app": f"web:{host}"}, installation=inst).json()["problems"]
    assert len(probs) == 1 and probs[0]["seen"] == 2 and probs[0]["severity"] == "high"
    assert probs[0]["imageUrl"] is None or probs[0]["imageUrl"].startswith("https://signed.example/")
    p = forge(client, "/forge/map/problem/prompt", {"id": probs[0]["id"]}, installation=inst).json()
    assert "GET /api/invoices answered 500" in p["prompt"]
    d = forge(client, "/forge/map/problem/update", {"id": probs[0]["id"], "state": "dismissed",
                                                    "note": "known"}, installation=inst).json()
    assert d["problem"]["state"] == "dismissed"
    assert forge(client, "/forge/map/problems", {"app": f"web:{host}"}, installation=inst).json()["problems"] == []

    # An explorer finishes with a comparison of its two phones' screens and a design check.
    runner(client, run_a, "/events", {"type": "finished", "usage": {"modelCalls": 3}, "evidence": {
        "agentNotes": "Explored 2 screens.",
        "platforms": [{"criterion": None, "path": "/settings", "screenA": "ios", "screenB": "android",
                       "labelA": "iPhone 17", "labelB": "Pixel 9", "imageA": "x/a.webp", "imageB": "x/b.webp",
                       "widthA": 402, "heightA": 874, "widthB": 402, "heightB": 874, "state": "different",
                       "summary": "One switch.", "differences": [
                           {"n": 1, "kind": "control", "what": "Notifications is a switch on Android",
                            "a": {"x": 0.1, "y": 0.2, "w": 0.8, "h": 0.05}, "b": None,
                            "platformNormal": False, "labels": ["Notifications"]}]}],
        "designs": [{"fileKey": "AbC", "nodeId": "1:2", "url": "https://www.figma.com/design/AbC/x?node-id=1-2",
                     "name": "Settings", "path": "/settings", "source": "screen", "pageUrl": f"{base}/settings",
                     "designPath": "x/d.webp", "builtPath": "x/b2.webp", "width": 1440, "height": 900,
                     "builtHeight": 900, "state": "drift", "summary": "Smaller title.",
                     "differences": [{"n": 1, "kind": "size", "what": "Title is 30 px", "content": False,
                                      "design": {"x": 1, "y": 2, "w": 3, "h": 4}, "built": None}]}]}})
    runner(client, run_b, "/events", {"type": "finished", "usage": {}, "evidence": {"agentNotes": "x"}})

    view = forge(client, "/forge/jira/runs/get", {"runId": run_a}, installation=inst).json()["run"]
    pc, dc = view["platformChecks"], view["designChecks"]
    assert pc[0]["counts"]["real"] == 1 and pc[0]["a"]["imageUrl"] == "https://signed.example/x/a.webp"
    assert dc[0]["state"] == "drift" and dc[0]["counts"]["drift"] == 1
    marked = forge(client, "/forge/jira/platforms/expected", {"checkId": pc[0]["id"], "n": 1, "expected": True},
                   installation=inst).json()["check"]
    assert marked["differences"][0]["expected"] and marked["state"] == "same"
    reviewed = forge(client, "/forge/jira/design/review", {"checkId": dc[0]["id"], "decision": "accepted"},
                     installation=inst).json()["checks"]
    assert reviewed[0]["review"]["decision"] == "accepted"
    s = forge(client, "/forge/map/screen", {"app": f"web:{host}", "path": "/settings"},
              installation=inst).json()["screen"]
    assert s["compares"][0]["id"] == pc[0]["id"] and s["design"]["latest"]["id"] == dc[0]["id"]

    import time
    for _ in range(20):            # the exploration closes in the background
        e = forge(client, "/forge/map/exploration", {"id": e["id"]}, installation=inst).json()["exploration"]
        if e["state"] != "running":
            break
        time.sleep(0.3)
    assert e["state"] == "finished" and e["summary"]["screens"] == 2
    assert "costUsd" not in e["summary"] and e["summary"]["notes"]["1"] == "Covered tasks and settings."
    listed = forge(client, "/forge/map/explorations", {"app": f"web:{host}"}, installation=inst).json()
    assert listed["running"] is None and listed["explorations"][0]["id"] == e["id"]

    # Gaps sent to TestNinja show as being explored on the map, and are not offered again.
    gaps = forge(client, "/forge/coverage/map", {"app": f"web:{host}", "days": 30},
                 installation=inst).json()["gaps"]
    assert gaps and not any(g.get("covering") for g in gaps)
    pick = [g["id"] for g in gaps[:2]]
    c = forge(client, "/forge/coverage/cover", {"app": f"web:{host}", "days": 30, "gaps": pick,
                                                "suiteName": "Map gaps"}, installation=inst)
    assert c.status_code == 200, c.text
    assert {k: v["state"] for k, v in c.json()["covering"].items()} == dict.fromkeys(pick, "exploring")
    again = forge(client, "/forge/coverage/map", {"app": f"web:{host}", "days": 30},
                  installation=inst).json()["gaps"]
    on = {g["id"]: g["covering"] for g in again if g.get("covering")}
    assert set(on) == set(pick) and all(v["suiteId"] == c.json()["suiteId"] for v in on.values())


def test_notification_channels_and_automation_rules(client):
    inst = f"inst-hooks-{uuid.uuid4().hex[:8]}"
    slack = forge(client, "/forge/settings/notifications/save",
                  {"label": "#qa", "url": "https://hooks.slack.com/services/T/B/x",
                   "events": ["failed", "finished"]}, installation=inst)
    assert slack.status_code == 200, slack.text
    assert slack.json()["hooks"][0]["events"] == ["failed"]          # "finished" is for rules
    bare = forge(client, "/forge/settings/notifications/save",
                 {"label": "Release rule", "url": "https://api-private.atlassian.com/automation/"
                  "webhooks/jira/a/1/2"}, installation=inst)
    assert bare.status_code == 400 and "secret" in bare.text
    rule = forge(client, "/forge/settings/notifications/save",
                 {"label": "Release rule", "secret": "s3cret", "projects": ["MOVE"],
                  "url": "https://api-private.atlassian.com/automation/webhooks/jira/a/1/2"},
                 installation=inst)
    assert rule.status_code == 200, rule.text
    made = [h for h in rule.json()["hooks"] if h["kind"] == "automation"][0]
    assert made["service"] == "Jira Automation" and made["events"] == ["finished"]
    assert "s3cret" not in rule.text and made["projects"] == ["MOVE"]
    # Renaming keeps the address and the secret.
    renamed = forge(client, "/forge/settings/notifications/save",
                    {"id": made["id"], "label": "When a release fails"}, installation=inst)
    assert renamed.status_code == 200, renamed.text
    again = [h for h in renamed.json()["hooks"] if h["id"] == made["id"]][0]
    assert again["label"] == "When a release fails" and again["events"] == ["finished"]
