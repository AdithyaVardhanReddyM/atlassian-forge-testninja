"""Live steps and screens, API evidence and full logs, test suites, and the blast radius.

Jira, Confluence, the model and the Cloud Run launcher are fakes; the database is the real one.
"""

import uuid

from test_runs import client, forge, runner  # noqa: F401  (fixture and helpers)


def _start(client, key):
    r = forge(client, "/forge/jira/runs", {"issueKey": key})
    assert r.status_code == 200, r.text
    return r.json()["run"]["id"]


def test_live_steps_frames_and_api_evidence(client):  # noqa: F811
    run_id = _start(client, f"TN-{uuid.uuid4().hex[:6]}")
    assert runner(client, run_id, "/events", {"type": "started", "model": "m"}).json()["ok"]
    link = "https://9224-abc.iad-2.daytonaproxy03.net"
    assert runner(client, run_id, "/events", {"type": "live", "screen": "chrome",
                                              "url": link}).json()["ok"]
    steps = [{"ts": 1797440000000, "at": 1.2, "screen": "desktop", "position": 1,
              "kind": "action", "text": "Click button “Add”"},
             {"ts": 1797440001000, "at": 2.0, "screen": "desktop", "position": 1,
              "kind": "check", "text": "R1 status equals 200", "ok": True}]
    assert runner(client, run_id, "/events", {"type": "steps", "log": steps}).json()["ok"]

    from testninja_backend.launcher import run_token
    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 2000
    r = client.post(f"/runner/runs/{run_id}/frame/ios", content=jpeg,
                    headers={"Authorization": f"Bearer {run_token(run_id)}",
                             "Content-Type": "image/jpeg"})
    assert r.status_code == 200, r.text

    live = forge(client, "/forge/jira/runs/live", {"runId": run_id}).json()
    assert [s["text"] for s in live["steps"]] == ["Click button “Add”", "R1 status equals 200"]
    assert set(live["screens"]) == {"chrome", "ios"}
    after = forge(client, "/forge/jira/runs/live",
                  {"runId": run_id, "after": live["steps"][-1]["seq"]}).json()
    assert after["steps"] == []

    # The public live page and feed need the run's key.
    from testninja_backend.live import live_key
    assert client.get(f"/live/{run_id}?k=wrong").status_code == 404
    page = client.get(f"/live/{run_id}?k={live_key(run_id)}")
    assert page.status_code == 200 and "TestNinja" in page.text
    feed = client.get(f"/live/{run_id}/feed?k={live_key(run_id)}").json()
    assert feed["active"] and feed["streams"] == {"chrome": link} and feed["frames"] == ["ios"]
    shot = client.get(f"/live/{run_id}/frame/ios?k={live_key(run_id)}")
    assert shot.status_code == 200 and shot.content == jpeg

    api = {"calls": [{"id": "R1", "source": "agent", "method": "GET",
                      "url": "https://api.example.com/v1/orders/1", "status": 200, "ms": 80,
                      "responseBody": '{"id": 1}'}],
           "checks": [{"call": "R1", "path": "status", "operator": "equals", "expected": "200",
                       "actual": "200", "passed": True}], "values": []}
    assert runner(client, run_id, "/events", {
        "type": "result", "position": 1, "status": "passed", "expected": "e", "observed": "o",
        "attempts": 1, "api": api, "steps": ["Open the order", "Call the API"]}).json()["ok"]
    network = [{"t": 1, "at": 1.0, "ms": 120, "method": "GET", "url": "https://x.test/api/a",
                "status": 500, "type": "fetch", "mime": "application/json", "api": True,
                "position": 1, "screen": "desktop", "resBody": '{"error": "boom"}'}]
    console = [{"level": "error", "text": "boom", "position": 1, "at": 1.0,
                "screen": "desktop"}]
    vitals = [{"url": "https://x.test/", "lcp": 900, "cls": 0.01, "fcp": 400, "ttfb": 80,
               "position": 1, "screen": "desktop"}]
    runner(client, run_id, "/events", {"type": "finished", "usage": {}, "evidence": {
        "network": network, "console": console, "vitals": vitals,
        "failedRequests": [], "consoleErrors": [],
        "browserRecordings": [{"screen": "firefox", "path": "x/rec.webm", "seconds": 12}]}})
    run = forge(client, "/forge/jira/runs/get", {"runId": run_id}).json()["run"]
    assert run["results"][0]["api"]["checks"][0]["passed"] is True
    assert run["results"][0]["status"] == "passed"
    assert run["results"][0]["steps"] == ["Open the order", "Call the API"]
    ev = run["evidence"]
    assert ev["network"][0]["status"] == 500 and ev["network"][0]["detail"] is True
    assert "resBody" not in ev["network"][0]
    assert ev["console"][0]["text"] == "boom" and ev["vitals"][0]["lcp"] == 900
    assert ev["browserRecordings"][0]["screen"] == "firefox"
    assert not run["live"]
    # Frames go away with the run.
    assert client.get(f"/live/{run_id}/frame/ios?k={live_key(run_id)}").status_code == 204


def test_suite_explore_review_and_run(client, monkeypatch):  # noqa: F811
    inst = f"inst-suites-{uuid.uuid4().hex[:6]}"
    made = forge(client, "/forge/suites/save", {
        "name": "Checkout", "projectKey": "TN", "goal": "Promo codes and totals",
        "targetUrl": "https://staging.example.com", "kinds": ["web", "api"],
        "sources": [{"kind": "text", "title": "Spec", "text": "Promo AUTUMN10 takes 10% off."},
                    {"kind": "openapi", "url": "https://api.example.com/openapi.json"}]},
        installation=inst)
    assert made.status_code == 200, made.text
    suite = made.json()["suite"]
    explore_id = made.json()["exploreRunId"]
    assert explore_id and client.launched[-1] == explore_id

    inputs = runner(client, explore_id).json()
    assert inputs["purpose"] == "explore" and inputs["suite"]["name"] == "Checkout"
    assert inputs["suite"]["openapi"] == ["https://api.example.com/openapi.json"]
    assert "api.example.com" in inputs["apiHosts"]
    assert inputs["suite"]["sources"][0]["text"].startswith("Promo")

    for item in (
            {"kind": "page", "url": "https://staging.example.com/cart", "title": "Cart",
             "text": "The cart"},
            {"kind": "test", "group": "Checkout", "title": "Promo takes 10% off",
             "steps": ["Open the cart", "Enter AUTUMN10", "Press Apply"],
             "expected": "The total drops by 10%", "testKind": "web", "source": "Spec"},
            {"kind": "test", "group": "Orders API", "title": "GET order returns it",
             "steps": ["GET /v1/orders/1"], "expected": "200 with id 1", "testKind": "api"},
            {"kind": "mismatch", "source": "Spec", "says": "Codes are case-insensitive",
             "text": "autumn10 is refused"},
            {"kind": "summary", "text": "Covers promo codes and the orders API."}):
        assert runner(client, explore_id, "/events", {"type": "explore", "item": item}).json()["ok"]
    runner(client, explore_id, "/events", {"type": "finished", "usage": {}, "evidence": {}})

    detail = forge(client, "/forge/suites/get", {"suiteId": suite["id"]},
                   installation=inst).json()
    assert [t["status"] for t in detail["tests"]] == ["proposed", "proposed"]
    assert detail["suite"]["pages"][0]["title"] == "Cart"
    assert detail["suite"]["notes"][0]["kind"] == "mismatch"
    assert detail["suite"]["summary"].startswith("Covers")

    # Nothing kept yet: the suite cannot run.
    r = forge(client, "/forge/suites/run", {"suiteId": suite["id"]}, installation=inst)
    assert r.status_code == 400

    ids = [t["id"] for t in detail["tests"]]
    from testninja_backend import suites

    async def no_page(*_a, **_k):
        return None
    monkeypatch.setattr(suites, "write_suite_page", no_page)
    kept = forge(client, "/forge/suites/tests/review",
                 {"suiteId": suite["id"], "testIds": ids, "decision": "active"},
                 installation=inst).json()
    assert {t["status"] for t in kept["tests"]} == {"active"}

    run = forge(client, "/forge/suites/run", {"suiteId": suite["id"]}, installation=inst)
    assert run.status_code == 200, run.text
    run = run.json()["run"]
    assert run["suiteId"] == suite["id"] and len(run["results"]) == 2
    assert run["results"][0]["title"] == "Promo takes 10% off"
    assert run["results"][0]["criterion"].startswith("Promo takes 10% off\n")
    assert "Passes when: The total drops by 10%" in run["results"][0]["criterion"]

    runner(client, run["id"], "/events", {"type": "result", "position": 1, "status": "failed",
                                          "expected": "e", "observed": "o", "attempts": 1})
    runner(client, run["id"], "/events", {"type": "result", "position": 2, "status": "passed",
                                          "expected": "e", "observed": "o", "attempts": 1})
    runner(client, run["id"], "/events", {"type": "finished", "usage": {}, "evidence": {}})
    listed = forge(client, "/forge/suites/list", {}, installation=inst).json()["suites"]
    assert listed[0]["name"] == "Checkout" and listed[0]["counts"]["active"] == 2


def test_sources_from_text_and_impact_graph():
    from testninja_backend.impact import build_graph, svg
    from testninja_backend.suites import sources_from_text
    found = sources_from_text(
        "Use https://acme.atlassian.net/wiki/spaces/ENG/pages/12345/Checkout+spec and KAN-7, "
        "plus https://api.acme.com/openapi.json and https://acme.com/help")
    assert [s["kind"] for s in found] == ["confluence", "openapi", "link", "jira"]
    assert found[0]["id"] == "12345" and found[3]["key"] == "KAN-7"

    refs = {f"T{i}": {"id": f"t{i}", "title": f"Test {i}", "group_name": g,
                      "suite_name": "Regression"}
            for i, g in enumerate(["Checkout", "Auth", "Search", "Checkout"], 1)}
    graph = build_graph({"pr_number": 4, "head_commit": "abcdef123"},
                        [{"path": "src/cart.ts", "added": 3, "removed": 1}],
                        {"criteria": ["Promo works"]},
                        {"areas": [{"name": "Checkout", "files": ["src/cart.ts"]}],
                         "criteria": [{"n": 1, "areas": ["Checkout"]}],
                         "tests": [{"ref": "T1", "areas": ["Checkout"]}],
                         "summary": "Touches the cart."}, refs)
    picked = [n for n in graph["nodes"] if n["kind"] == "test" and n.get("picked")]
    assert {n["label"] for n in picked} == {"Promo works", "Test 1"}
    assert graph["areas"] == ["Checkout"] and graph["pickedSuite"] == 1
    assert all(0 <= n["x"] <= 560 and 0 <= n["y"] <= 330 for n in graph["nodes"])
    assert svg(graph).startswith("<svg")

