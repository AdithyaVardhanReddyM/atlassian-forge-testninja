"""API checks decide pass or fail in code; these pin down what each operator means."""

import asyncio

from testninja_runner.apitools import ApiState, api_tools, compare, resolve
from testninja_runner.capture import masker
from testninja_runner.live import describe, element_names

ORDER = {"status": 200, "headers": {"content-type": "application/json"}, "duration": 162,
         "body": {"id": "NS-48213", "status": "processing", "total": 351.0,
                  "items": [{"sku": "WIDGET-A", "quantity": 10, "unit_price": 39.0}],
                  "discount": {"code": "AUTUMN10", "amount": 39.0}, "note": None}}


def check(path, op, expected):
    found, actual = resolve(ORDER, path)
    return compare(found, actual, op, expected)


def test_paths():
    assert resolve(ORDER, "body.items[0].quantity") == (True, 10)
    assert resolve(ORDER, "$.items[0].sku") == (True, "WIDGET-A")
    assert resolve(ORDER, "body.items.length") == (True, 1)
    assert resolve(ORDER, "headers.Content-Type") == (True, "application/json")
    assert resolve(ORDER, "body.missing")[0] is False
    assert resolve(ORDER, "body.items[3]")[0] is False


def test_operators():
    assert check("status", "equals", "200")
    assert not check("status", "equals", "201")
    assert check("body.total", "equals", "351")
    assert check("body.status", "equals", "processing")
    assert check("body.status", "equals", '"processing"')
    assert check("body.discount.code", "contains", "autumn")
    assert check("body.items", "contains", '{"sku": "WIDGET-A"}')
    assert check("body.items", "length_equals", "1")
    assert check("duration", "less_than", "500")
    assert not check("duration", "greater_than", "500")
    assert check("body.note", "not_exists", "")
    assert not check("body.note", "exists", "")
    assert check("body.id", "matches", r"^NS-\d+$")
    assert check("body.total", "is_type", "number")
    assert check("body.items", "is_type", "array")
    assert not check("body.missing", "equals", "anything")
    assert check("body.missing", "not_exists", "")


def test_a_slow_pattern_cannot_stall_the_run():
    import time
    from testninja_runner.apitools import compare
    script = "var a=1;" * 40_000  # a 320 KB bundle without the word
    start = time.monotonic()
    assert not compare(True, script, "matches", r"[\s\S]*riley[\s\S]*")
    assert time.monotonic() - start < 5
    assert compare(True, script + "riley", "matches", r"[\s\S]*riley[\s\S]*")


def test_masking_and_words():
    mask = masker(["s3cret-pass"])
    assert mask("password=s3cret-pass&x=1") == "password=•••&x=1"
    names = element_names('- button "Save task" [ref=e3]\n- textbox "What needs to be done?" [ref=e7]')
    assert describe(["click", "@e3"], names) == "Click button “Save task”"
    assert describe(["fill", "@e7", "Buy milk"], names) == \
        "Type “Buy milk” into textbox “What needs to be done?”"
    assert describe(["fill", "@e7", "***"], names).startswith("Type the password")
    assert describe(["snapshot", "-i"], names) is None


class FakeState:
    def __init__(self):
        self.api = ApiState()
        self.password = "hunter22"
        self.steps = []

    def offset(self):
        return 1.0

    def current_position(self):
        return 1

    def step(self, *args, **kwargs):
        self.steps.append(args)


def test_request_check_and_evidence():
    state = FakeState()
    sent = {}

    async def shell(cmd, shown):
        import base64
        import json
        spec = json.loads(base64.b64decode(cmd.rsplit(" ", 1)[1]))
        sent.update(spec)
        return json.dumps({"status": 201, "statusText": "Created", "ms": 40,
                           "headers": {"content-type": "application/json"},
                           "size": 30, "body": '{"id": 42, "echo": "hunter22"}'})

    async def access_for(url):
        return {"X-Api-Key": "abc123456"}

    tools = {t.__name__: t for t in api_tools(
        state, sandbox=None, run_shell=shell, api_hosts=["api.example.com"],
        password_hosts=["api.example.com"], access_for=access_for, secrets=[])}

    async def go():
        out = await tools["api_request"]("POST", "https://api.example.com/login",
                                         body='{"password": "{{password}}"}')
        assert out.startswith("R1: 201")
        assert sent["body"] == '{"password": "hunter22"}'          # the real password is sent
        assert sent["headers"]["x-api-key"] == "abc123456"
        call = state.api.calls[0]
        assert "hunter22" not in call["requestBody"] and "hunter22" not in call["responseBody"]
        assert call["requestHeaders"]["x-api-key"] == "•••"
        assert (await tools["check_response"]("R1", "body.id", "equals", "42")).startswith("PASSED")
        assert (await tools["save_value"]("user_id", "R1", "body.id")).startswith("Saved")
        assert state.api.values["user_id"] == 42
        denied = await tools["api_request"]("GET", "https://evil.example.org/x")
        assert denied.startswith("ERROR")
        evidence = state.api.since_last_result()
        assert len(evidence["calls"]) == 1 and len(evidence["checks"]) == 1
        assert state.api.since_last_result() is None
    asyncio.run(go())
