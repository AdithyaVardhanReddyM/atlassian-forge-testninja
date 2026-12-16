"""The runner's phone helpers that need no device: device names, finding an element's box in
agent-device's JSON, and spotting crashes in app logs."""

import asyncio

from testninja_runner import device_agent, devices, mobile


def test_device_labels():
    assert devices.device_label("ios", None) == "iPhone 16 Pro, iOS 26"
    assert devices.device_label("ios", {"model": "ipad", "os": "27"}) == "iPad, iPadOS 27"
    assert devices.device_label("android", {"model": "tablet", "os": "14"}) == \
        "Android tablet, Android 14"


def test_element_box_from_agent_device_json():
    out = 'ok\n{"data": {"node": {"label": "Buy milk", "rect": {"x": 16, "y": 200, "width": 360, "height": 52}}}}'
    assert device_agent.element_box(out) == (16.0, 200.0, 360.0, 52.0)
    assert device_agent.element_box("Error: no such element") is None


class FakeSandbox:
    def __init__(self, logs):
        self.logs = logs

    async def ad(self, dev, *args, **kw):
        return "/root/.agent-device/logs/app.log" if args[:2] == ("logs", "path") else ""

    async def sh(self, cmd, **kw):
        return self.logs


def test_app_problems_finds_crashes_first():
    logs = "\n".join([
        "12-16 07:38:01 I/ActivityManager: Start proc",
        "12-16 07:38:05 E/TaskList: could not load tasks (timeout 1)",
        "12-16 07:38:06 E/TaskList: could not load tasks (timeout 2)",
        "12-16 07:38:09 E/AndroidRuntime: FATAL EXCEPTION: main",
        "Error (INVALID_ARGS): logs requires path",
    ])
    dev = devices.Device("android", "i1", "https://x", "t", None, "com.x", "Android", "android")
    out = asyncio.run(mobile._app_problems(FakeSandbox(logs), dev))
    assert out[0]["kind"] == "crash" and "FATAL EXCEPTION" in out[0]["text"]
    assert [p["kind"] for p in out] == ["crash", "error"]       # the two timeouts are one error
    assert all("INVALID_ARGS" not in p["text"] for p in out)


def test_phone_tester_has_api_tools_and_fills_saved_values():
    calls = []

    class FakeSandbox:
        async def ad(self, dev, *args, **kw):
            calls.append(args)
            return "ok"

        async def sh(self, cmd, **kw):
            return "{}"

    dev = devices.Device(platform="ios", instance_id="i", api_url="", token="", adb_url=None,
                         app_id="com.acme", label="iPhone 16 Pro", session="s", slot="ios")
    state = device_agent.DeviceRunState(criteria=["Adds a task"], sandbox=FakeSandbox(),
                                        device=dev, api_hosts=["api.acme.com"])
    agent = device_agent.build_device_agent(state)
    names = {getattr(t, "__name__", "") for t in agent.tools}
    assert {"api_request", "check_response", "save_value", "remember_value"} <= names
    # The instruction is a function, so ADK does not read {{name}} as a state variable.
    assert callable(agent.instruction)
    assert "{{name}}" in agent.instruction(None)
    state.api.values["order"] = "A-42"
    type_into = next(t for t in agent.tools if t.__name__ == "type_into")
    asyncio.run(type_into("@e3", "Order {{order}}"))
    assert calls[-1][:3] == ("fill", "@e3", "Order A-42")
