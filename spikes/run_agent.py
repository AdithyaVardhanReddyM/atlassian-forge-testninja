"""Risk check: an ADK agent on Gemini tests three criteria in a Daytona browser.

uv run python spikes/run_agent.py
Criterion 3 is deliberately false for the demo app, to check the agent reports
failures honestly. Prints results, timings, token use and cost; saves the video.
"""

import asyncio
import json
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

from google.adk.agents.run_config import RunConfig
from google.adk.runners import InMemoryRunner
from google.genai import types
from testninja_runner.agent import RunState, build_agent, task_message
from testninja_runner.sandbox import open_browser_sandbox

PREVIEW = "https://demo.playwright.dev/todomvc/"
CRITERIA = [
    "A user can add a todo by typing it in the input and pressing Enter; it appears in the list.",
    "Marking a todo as complete lowers the 'items left' counter by one.",
    "A completed todo is removed from the list automatically right after it is checked.",
]
from testninja_runner.agent import model_prices  # noqa: E402
PRICE_IN, PRICE_OUT = model_prices()  # $/M tokens for the configured model


async def main() -> None:
    t0 = time.monotonic()
    browser = await open_browser_sandbox(run_id="agentspike")
    print(f"[{time.monotonic() - t0:5.1f}s] sandbox up")
    try:
        await browser.browser("open", PREVIEW)
        await browser.browser("record", "start", "/tmp/run.webm")
        state = RunState(browser=browser, criteria=CRITERIA)
        runner = InMemoryRunner(agent=build_agent(state), app_name="testninja")
        session = await runner.session_service.create_session(app_name="testninja", user_id="spike")
        tokens_in = tokens_out = calls = 0
        async for event in runner.run_async(
            user_id="spike", session_id=session.id,
            new_message=types.Content(role="user", parts=[types.Part(text=task_message(PREVIEW, CRITERIA))]),
            run_config=RunConfig(max_llm_calls=40),
        ):
            if event.usage_metadata:
                calls += 1
                tokens_in += event.usage_metadata.prompt_token_count or 0
                tokens_out += (event.usage_metadata.candidates_token_count or 0) + \
                    (event.usage_metadata.thoughts_token_count or 0)
            for part in (event.content.parts if event.content else []):
                if part.function_call:
                    print(f"  -> {part.function_call.name}({json.dumps(dict(part.function_call.args or {}))[:120]})")
                elif part.text and not part.thought:
                    print(f"  says: {part.text[:300]}")
        await browser.browser("record", "stop")
        out = ROOT / "recordings" / "spike-agent.webm"
        out.parent.mkdir(exist_ok=True)
        await browser.download("/tmp/run.webm", str(out))
        cost = tokens_in / 1e6 * PRICE_IN + tokens_out / 1e6 * PRICE_OUT
        print("\nRESULTS")
        for r in state.results:
            print(f"  [{r.status:>16}] @{r.at_seconds:>5}s  {r.criterion}\n{'':22}observed: {r.observed}")
        print(f"\nmodel calls={calls} tokens in={tokens_in} out={tokens_out} cost≈${cost:.3f}")
        print(f"browser actions={len(state.actions)} total={time.monotonic() - t0:.1f}s video={out}")
    finally:
        await browser.delete()


if __name__ == "__main__":
    asyncio.run(main())
