"""Phase 4: several screens in one run, the Rovo agent connector (A2A), Jira events, Rovo chat,
the MCP server for coding agents, and the results comment.

Jira, the model and the Cloud Run launcher are fakes; the database is the real Neon one.
"""

import time
import uuid

import pytest
from fastapi.testclient import TestClient

from test_api import APP_UUID, FakeJwks, make_token  # noqa: F401  (loads .env)

TICKET = {
    "id": "20001", "key": "AG-1", "summary": "Search tasks", "type": "Story",
    "criteria": ["Typing filters the list", "Search ignores letter case", "Clearing shows all"],
    "source": "section", "previewUrl": "https://preview.example.com/", "outOfScope": [],
    "loomLinks": [], "guessed": False,
}


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("FORGE_APP_ID", APP_UUID)
    monkeypatch.setenv("TESTNINJA_RUNNER_SECRET", "test-secret")
    from testninja_backend import (agent_settings, chat, forge_auth, jira_agent, launcher, main,
                                   reports, runs)
    monkeypatch.setattr(forge_auth, "_jwks_client", lambda: FakeJwks())
    launched, comments = [], []

    async def fake_launch(run_id):
        launched.append(run_id)
        return f"local-0-{run_id[:4]}"

    async def fake_ticket_with(cloud_id, token, key):
        return {**TICKET, "key": key}

    async def fake_ticket(ctx, tokens, key):
        return {**TICKET, "key": key}

    async def fake_comment(installation, key, body, fallback=None):
        comments.append((key, body))
        return "c1"

    async def no_link(path, minutes=60):
        return f"https://signed.example/{path}" if path else None

    async def noop(*_a):
        return None

    class FakeJira:
        def __init__(self, *_a):
            pass

        async def get(self, path, **_):
            return [{"id": "3", "name": "Ready for testing", "statusCategory": {"key": "new"}},
                    {"id": "4", "name": "Done", "statusCategory": {"key": "done"}}]

    monkeypatch.setattr(launcher, "launch", fake_launch)
    monkeypatch.setattr(launcher, "cancel", noop)
    monkeypatch.setattr(launcher, "signed_url", no_link)
    monkeypatch.setattr(runs, "read_ticket", fake_ticket)
    monkeypatch.setattr(runs, "read_ticket_with", fake_ticket_with)
    monkeypatch.setattr(jira_agent, "read_ticket_with", fake_ticket_with)
    monkeypatch.setattr(reports, "post_comment", fake_comment)
    monkeypatch.setattr(agent_settings, "JiraClient", FakeJira)
    monkeypatch.setattr(chat, "_ask_model",
                        lambda *a: _value("Nothing failed in the open sprint."))
    with TestClient(main.app) as c:
        c.launched, c.comments = launched, comments
        c.installation = f"inst-agent-{uuid.uuid4().hex[:6]}"
        yield c


async def _value(v):
    return v


def call(c, path, body, module="testninja-issue-panel"):
    tok = make_token(app={"id": f"ari:cloud:ecosystem::app/{APP_UUID}",
                          "installationId": c.installation, "module": {"key": module},
                          "environment": {"type": "DEVELOPMENT"}})
    return c.post(path, json=body, headers={"Authorization": f"Bearer {tok}",
                                            "x-forge-oauth-system": "sys-token",
                                            "x-forge-oauth-user": "user-token"})


def a2a(c, method, params):
    return call(c, "/forge/agent/a2a", {"jsonrpc": "2.0", "id": "r1", "method": method,
                                        "params": params}).json()


def work_item_message(key, invocation, comment=None):
    data = {"userAccountId": "acct-asker", "agentAccountId": "acct-agent",
            "invocationType": invocation,
            "issue": {"id": "20001", "fields": {"key": key, "summary": "Search tasks",
                                                "description": "..."}}}
    if comment:
        data["comment"] = {"id": "91283", "body": comment}
    return {"message": {"role": "ROLE_USER", "messageId": str(uuid.uuid4()),
                        "parts": [{"text": "You have been assigned to a work item."},
                                  {"data": data}]}}


def finish(c, run_id, statuses):
    from test_runs import runner
    runner(c, run_id, "/events", {"type": "started", "model": "m"})
    for pos, status in enumerate(statuses, 1):
        runner(c, run_id, "/events", {
            "type": "result", "position": pos, "status": status, "expected": "Matches 'MILK'",
            "observed": "Saw **no results** for `MILK`", "attempts": 1, "startedAt": pos,
            "judgedAt": pos + 1})
    runner(c, run_id, "/events", {"type": "finished", "usage": {}, "evidence": {
        "recordingPath": "x/recording.webm", "recordingSeconds": 30.0}})


def wait_until(check, seconds=25.0):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.1)
    return check()


# ---------------------------------------------------------------- screens

def test_one_run_on_several_screens(env):
    from test_runs import runner
    key = f"AG-{uuid.uuid4().hex[:5]}"
    r = call(env, "/forge/jira/runs", {"issueKey": key, "screens": ["phone", "desktop"]})
    run = r.json()["run"]
    assert run["screens"] == ["desktop", "phone"]
    assert [(x["position"], x["screen"]) for x in run["results"]] == [
        (1, "desktop"), (2, "desktop"), (3, "desktop"), (4, "phone"), (5, "phone"), (6, "phone")]
    assert run["summary"] == "Queued: 6 checks to test."
    inputs = runner(env, run["id"]).json()
    assert [c["screen"] for c in inputs["criteria"]] == ["desktop"] * 3 + ["phone"] * 3
    finish(env, run["id"], ["passed", "passed", "passed", "passed", "failed", "passed"])
    done = call(env, "/forge/jira/runs/get", {"runId": run["id"]}).json()["run"]
    assert done["summary"] == "5 of 6 checks passed, 1 failed."

    # Re-running the failures keeps each failed check's screen.
    again = call(env, "/forge/jira/runs", {"issueKey": key, "mode": "rerun_failed"}).json()["run"]
    assert [(x["criterion"], x["screen"]) for x in again["results"]] == [
        (TICKET["criteria"][1], "phone")]
    call(env, "/forge/jira/runs/cancel", {"runId": again["id"]})


# ---------------------------------------------------------------- A2A

def test_assigning_a_work_item_tests_it_and_reports(env):
    key = f"AG-{uuid.uuid4().hex[:5]}"
    out = a2a(env, "SendMessage", work_item_message(key, "ISSUE_ASSIGNMENT"))
    task = out["result"]["task"]
    assert task["status"]["state"] == "TASK_STATE_WORKING"
    assert task["contextId"] and task["status"]["message"]["role"] == "ROLE_AGENT"
    text = task["status"]["message"]["parts"][0]["text"]
    assert text.startswith(f"Testing 3 acceptance criteria of {key}")
    run_id = env.launched[-1]

    polled = a2a(env, "GetTask", {"id": task["id"]})["result"]
    assert polled["id"] == task["id"] and polled["status"]["state"] == "TASK_STATE_WORKING"

    finish(env, run_id, ["passed", "failed", "passed"])
    done = a2a(env, "GetTask", {"id": task["id"]})["result"]
    assert done["status"]["state"] == "TASK_STATE_COMPLETED"
    answer = done["status"]["message"]["parts"][0]["text"]
    assert "2 of 3 criteria passed, 1 failed." in answer
    assert "Observed: Saw no results for MILK" in answer        # Markdown marks removed

    # The work item gets one results comment, mentioning who assigned it.
    assert wait_until(lambda: any(k == key for k, _ in env.comments))
    body = next(b for k, b in env.comments if k == key)
    mention = [n for p in body["content"] if p["type"] == "paragraph"
               for n in p["content"] if n["type"] == "mention"]
    assert mention and mention[0]["attrs"]["id"] == "acct-asker"


def test_mention_asks_for_one_criterion_on_a_phone(env):
    key = f"AG-{uuid.uuid4().hex[:5]}"
    out = a2a(env, "SendMessage", work_item_message(
        key, "ISSUE_COMMENT_MENTION", "@TestNinja re-test criterion 2 on a phone-sized screen"))
    assert out["result"]["task"]["status"]["state"] == "TASK_STATE_WORKING"
    run = call(env, "/forge/jira/runs/get", {"runId": env.launched[-1]}).json()["run"]
    assert run["trigger"] == "agent" and run["screens"] == ["phone"]
    assert [r["criterion"] for r in run["results"]] == [TICKET["criteria"][1]]
    assert run["steering"] is None
    cancelled = a2a(env, "CancelTask", {"id": out["result"]["task"]["id"]})["result"]
    assert cancelled["status"]["state"] == "TASK_STATE_CANCELED"


def test_mention_asking_what_failed_answers_without_testing(env):
    key = f"AG-{uuid.uuid4().hex[:5]}"
    before = len(env.launched)
    out = a2a(env, "SendMessage", work_item_message(key, "ISSUE_COMMENT_MENTION", "what failed?"))
    task = out["result"]["task"]
    assert task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert "has not been tested yet" in task["status"]["message"]["parts"][0]["text"]
    assert len(env.launched) == before


def test_a_criterion_that_does_not_exist_is_explained(env):
    key = f"AG-{uuid.uuid4().hex[:5]}"
    out = a2a(env, "SendMessage", work_item_message(key, "ISSUE_COMMENT_MENTION",
                                                    "re-test criterion 9"))
    text = out["result"]["task"]["status"]["message"]["parts"][0]["text"]
    assert "has no criterion 9 (it has 3)" in text
    assert wait_until(lambda: any(k == key for k, _ in env.comments))


def test_chat_message_and_protocol_errors(env):
    out = a2a(env, "SendMessage", {"message": {"role": "ROLE_USER", "messageId": "m1",
                                               "parts": [{"text": "What failed in this sprint?"}]}})
    task = out["result"]["task"]
    assert task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert task["status"]["message"]["parts"][0]["text"] == "Nothing failed in the open sprint."
    assert a2a(env, "GetTask", {"id": "nope"})["error"]["code"] == -32001
    assert a2a(env, "SendStreamingMessage", {})["error"]["code"] == -32004


# ---------------------------------------------------------------- Jira events

def test_moving_to_a_chosen_status_starts_a_run(env):
    settings = call(env, "/forge/settings/agent/save",
                    {"startStatuses": [{"id": "3", "name": "Ready for testing"}],
                     "screens": ["tablet", "desktop"]}, module="testninja-settings").json()
    assert settings["screens"] == ["desktop", "tablet"]
    assert [s["name"] for s in settings["statuses"]] == ["Ready for testing", "Done"]
    key = f"AG-{uuid.uuid4().hex[:5]}"
    before = len(env.launched)
    event = {"eventType": "avi:jira:updated:issue", "issue": {"key": key},
             "atlassianId": "acct-mover",
             "changelog": {"items": [{"field": "status", "from": "1", "fromString": "To Do",
                                      "to": "4", "toString": "Done"}]}}
    assert call(env, "/forge/jira/events", event).json() == {"ok": True}
    time.sleep(0.5)
    assert len(env.launched) == before                    # Done is not a chosen status
    event["changelog"]["items"][0].update(to="3", toString="Ready for testing")
    call(env, "/forge/jira/events", event)
    assert wait_until(lambda: len(env.launched) == before + 1)
    run = call(env, "/forge/jira/runs/get", {"runId": env.launched[-1]}).json()["run"]
    assert run["trigger"] == "workflow" and run["screens"] == ["desktop", "tablet"]
    call(env, "/forge/jira/runs/cancel", {"runId": run["id"]})


def test_testninja_comment_on_a_work_item_starts_a_run(env):
    key = f"AG-{uuid.uuid4().hex[:5]}"
    before = len(env.launched)
    body = {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": [
        {"type": "text", "text": "/testninja re-test criterion 1 on a tablet"}]}]}
    event = {"eventType": "avi:jira:commented:issue", "issue": {"key": key},
             "comment": {"id": "1", "body": body, "author": {"accountId": "acct-c"},
                         "created": "2026-12-15T10:00:00.000+0000",
                         "updated": "2026-12-15T10:00:00.000+0000"}}
    call(env, "/forge/jira/events", event)
    assert wait_until(lambda: len(env.launched) == before + 1)
    run = call(env, "/forge/jira/runs/get", {"runId": env.launched[-1]}).json()["run"]
    assert run["trigger"] == "comment" and run["screens"] == ["tablet"]
    assert [r["criterion"] for r in run["results"]] == [TICKET["criteria"][0]]
    call(env, "/forge/jira/runs/cancel", {"runId": run["id"]})


# ---------------------------------------------------------------- MCP

def mcp(c, key, method, params=None, rpc_id=1):
    return c.post("/mcp", json={"jsonrpc": "2.0", "id": rpc_id, "method": method,
                                "params": params or {}},
                  headers={"Authorization": f"Bearer {key}"})


def test_coding_agent_tests_reads_failures_and_retests(env):
    assert mcp(env, "tnk_wrong", "tools/list").status_code == 401
    made = call(env, "/forge/settings/agent/keys/create", {"label": "Claude Code"},
                module="testninja-settings").json()
    key = made["newKey"]
    assert key.startswith("tnk_") and made["keys"][0]["hint"] == key[-4:]

    init = mcp(env, key, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "t", "version": "1"}}).json()
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert env.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                    headers={"Authorization": f"Bearer {key}"}).status_code == 202
    names = [t["name"] for t in mcp(env, key, "tools/list").json()["result"]["tools"]]
    assert names == ["list_criteria", "run_tests", "get_results", "get_failures", "list_suites",
                     "run_suite", "get_suite_results", "get_coverage", "explore_app",
                     "get_app_problems"]

    issue = f"AG-{uuid.uuid4().hex[:5]}"
    listed = mcp(env, key, "tools/call", {"name": "list_criteria",
                                          "arguments": {"issue_key": issue}}).json()["result"]
    assert "2. Search ignores letter case" in listed["content"][0]["text"]

    started = mcp(env, key, "tools/call", {"name": "run_tests", "arguments": {
        "issue_key": issue, "instructions": "I fixed the case check"}}).json()["result"]
    assert not started["isError"]
    run_id = started["structuredContent"]["runId"]
    assert env.launched[-1] == run_id
    finish(env, run_id, ["passed", "failed", "passed"])

    results = mcp(env, key, "tools/call", {"name": "get_results", "arguments": {
        "issue_key": issue, "wait_seconds": 2}}).json()["result"]
    assert results["structuredContent"]["state"] == "finished"
    assert "2. [Failed] Search ignores letter case" in results["content"][0]["text"]

    failures = mcp(env, key, "tools/call", {"name": "get_failures", "arguments": {
        "run_id": run_id}}).json()["result"]
    text = failures["content"][0]["text"]
    assert "Criterion 2: Search ignores letter case" in text
    assert "Observed: Saw no results for MILK" in text
    assert "Screenshot:" not in text or "signed.example" in text
    assert [f["number"] for f in failures["structuredContent"]["failures"]] == [2]

    again = mcp(env, key, "tools/call", {"name": "run_tests", "arguments": {
        "issue_key": issue, "only_failed": True}}).json()["result"]
    assert [r["number"] for r in again["structuredContent"]["results"]] == [1]
    call(env, "/forge/jira/runs/cancel", {"runId": again["structuredContent"]["runId"]})

    revoked = call(env, "/forge/settings/agent/keys/revoke", {"id": made["keys"][0]["id"]},
                   module="testninja-settings").json()
    assert revoked["keys"] == []
    assert mcp(env, key, "tools/list").status_code == 401


# ---------------------------------------------------------------- pure helpers

def test_reading_what_people_ask():
    from testninja_backend.asks import parse_ask
    a = parse_ask("re-test criterion 3 on a phone-sized screen")
    assert (a.intent, a.numbers, a.screens, a.steering) == ("run", [3], ["phone"], None)
    a = parse_ask("@TestNinja criteria 2 and 4, and try a very long title")
    assert a.numbers == [2, 4] and a.steering
    assert parse_ask("what failed?").intent == "status"
    assert parse_ask("@TestNinja why did PAY-88 fail?").intent == "status"
    assert parse_ask("why is the split failing on Android?").intent == "status"
    assert parse_ask("test it again, why did it fail").intent == "run"
    assert parse_ask("help").intent == "help"
    assert parse_ask("rerun the failed ones").failed_only
    assert parse_ask("check AC 1-3 on desktop and tablet").numbers == [1, 2, 3]
    assert parse_ask("on every screen").screens == ["desktop", "tablet", "phone"]


def test_pull_request_command_with_two_screens():
    from testninja_backend.pullrequests import parse_command
    cmd = parse_command("/testninja re-run on a tablet and a phone")
    assert cmd["screens"] == ["tablet", "phone"] and cmd["steering"] is None
    assert parse_command("/testninja re-run")["screens"] == ["desktop"]


def test_waiting_for_a_commit_that_has_no_run_yet(env):
    key = call(env, "/forge/settings/agent/keys/create", {"label": "Cursor"},
               module="testninja-settings").json()["newKey"]
    issue = f"AG-{uuid.uuid4().hex[:5]}"
    res = mcp(env, key, "tools/call", {"name": "get_results", "arguments": {
        "issue_key": issue, "commit": "abcdef1234", "wait_seconds": 0}}).json()["result"]
    assert res["isError"] and "No run on commit abcdef1" in res["content"][0]["text"]
