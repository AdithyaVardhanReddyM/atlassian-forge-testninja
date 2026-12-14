# TestNinja — risk check findings

Answers to the phase 0 risk checks in [testninja-build-plan.md](testninja-build-plan.md).

## Browser in Daytona, driven from Python, recorded — passed (14 Dec 2026)

Script: `spikes/daytona_browser.py`, then `spikes/build_browser_image.py`.

- Daytona SDK 2.12 (`daytona` on PyPI). One `DAYTONA_API_KEY`; the 2.x SDK ignores `DAYTONA_API_URL`.
- A plain sandbox (Debian 13, x86_64, root) starts in about 2 s. It has no Node or Chromium.
- Installing Node, npm, ffmpeg, agent-browser and Chrome for Testing takes about 70 s, so it is
  baked into a captured image, `testninja-browser-v1` (`sandbox.capture_image`). A run sandbox
  boots from it in about 4 s and has a page open at about 6 s.
- The browser is driven by running `agent-browser` commands inside the sandbox through
  `sandbox.exec`. No browser port is exposed, so no CDP proxying or signed links are needed.
- `agent-browser record start/stop` writes a WebM (30 fps) using ffmpeg. A short TodoMVC run
  was 95 KiB. It is downloaded with `sandbox.fs.download_file`.
- Run sandboxes delete themselves after 10 minutes idle or 45 minutes total.
- Use the async client (`AsyncDaytona`) inside ADK; the sync client refuses to run inside an
  event loop.
- Daytona also has desktop recording (`computer_use.recording`) as a fallback for headed runs.

## ADK agent on Gemini tests criteria in that browser — passed (14 Dec 2026)

Script: `spikes/run_agent.py`. Code: `services/runner/src/testninja_runner/agent.py`.

- Google ADK 2.16 (Python), model `gemini-4-hydrogen` through OpenRouter via ADK's LiteLLM
  connector (`TESTNINJA_MODEL_PROVIDER=openrouter`); `vertex` switches to Vertex AI on `testninjs`.
- TodoMVC with three criteria, the third deliberately false. Results: passed, passed, failed,
  with observations quoting what was on the page. The failure was reported honestly.
- 8 model calls, 13,064 input and 852 output tokens, about $0.03; 20 browser actions; 48 s from
  sandbox creation to video downloaded.
- The first version recorded all results at the end, so they shared one timestamp. The
  instruction now asks for each result right after its criterion is tested, so the video can be
  chaptered per criterion. Not yet re-measured.
