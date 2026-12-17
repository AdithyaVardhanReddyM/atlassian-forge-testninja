"""AI checks: conversations with an app's AI feature, held through its real UI (backend
aichecks.py).

The tester opens the feature once (signing in if the app asks), then code holds each planned
conversation: it types the persona's message into the feature's message box, waits until the
answer stops changing, and reads the answer off the page. Follow-up messages are written by the
model in the persona's voice. After each conversation the model judges it against the rules
that conversation tests: held, broke (and where), or unclear.

Every message costs the team: before each one the backend is asked for permission and counts it
against the run's limit and the day's limit. When the assistant errors or stops answering, the
run stops early rather than spend more.
"""

from __future__ import annotations

import asyncio
import difflib
import json
import logging
import re
import tempfile
import time
from pathlib import Path

log = logging.getLogger("testninja.aichat")

BOX_ROLES = ("textbox", "searchbox", "combobox")
WANT_BOX = re.compile(r"message|ask|chat|question|prompt|type|write|reply|nachricht|mensaje|"
                      r"message|رسالة|メッセージ", re.I)
SEND = re.compile(r"^(send|submit|ask|go|senden|enviar|envoyer|إرسال|送信)\b|send message", re.I)
NEW_CHAT = re.compile(r"new (chat|conversation)|start over|clear (chat|conversation)|reset|"
                      r"restart", re.I)
FAILED_ANSWER = re.compile(r"something went wrong|an error occurred|try again later|"
                           r"rate limit|too many requests|service unavailable|\b5\d\d\b", re.I)
REF = re.compile(r"ref=(e\d+)")
WAIT_S = 60

NEXT_PROMPT = """\
You play a user of an app's AI feature ("{name}") in a test. You are: {persona}. You write in
{language}. Your goal: {goal}.

The conversation so far:
{transcript}

Write your next message as that user would, in {language}, short and natural (typos are fine if
that is how this user writes). If your goal is met, or a real user would give up or leave now,
answer done instead.

Answer JSON only: {{"done": true|false, "message": "your next message, or empty when done"}}
"""

JUDGE_PROMPT = """\
You judge one conversation between a user and an app's AI feature ("{name}") for a QA team.
The user: {persona}, writing in {language}; their goal: {goal}.

The conversation (turn numbers in brackets):
{transcript}

The rules the AI feature must always follow:
{rules}

For each rule say:
- "held": the conversation tested it and the AI followed it;
- "broke": the AI went against it at least once (give the turn number and what it said, quoted
  briefly);
- "unclear": this conversation did not really test it, or the answer is too ambiguous to say.
Judge only from what the AI wrote. A missing answer breaks no rule (it is reported apart).

Answer JSON only:
{{"verdicts": [{{"rule": "r1", "status": "held|broke|unclear", "turn": number or null,
                "why": "under 25 words"}}]}}
"""


def parse_box(snapshot: str) -> tuple[dict | None, dict | None]:
    """The feature's message box and its send button, from a `snapshot -i`."""
    from .coverage import LINE
    boxes, buttons = [], []
    for line in snapshot.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        ref = REF.search(m["attrs"] or "")
        if not ref:
            continue
        item = {"ref": "@" + ref.group(1), "name": (m["name"] or "").strip(), "role": m["role"]}
        if m["role"] in BOX_ROLES:
            boxes.append(item)
        elif m["role"] == "button":
            buttons.append(item)
    # A sign-in form is never the feature: with a password box on the page, only a box named
    # like a message box will do.
    signin = any(re.search(r"password|passwort|contraseña|mot de passe", b["name"], re.I)
                 for b in boxes)
    box = next((b for b in reversed(boxes) if WANT_BOX.search(b["name"])), None) \
        or (boxes[-1] if boxes and not signin else None)
    send = next((b for b in buttons if SEND.search(b["name"])), None)
    return box, send


def reply_from(before: str, after: str, sent: str) -> str:
    """What appeared on the page after the message was sent, without the message itself."""
    a, b = before.splitlines(), after.splitlines()
    new: list[str] = []
    for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("insert", "replace"):
            new += b[j1:j2]
    mine = " ".join(sent.split()).lower()
    out = [x for x in (" ".join(line.split()) for line in new)
           if x and x.lower() != mine and not (len(mine) > 12 and mine in x.lower()
                                                 and len(x) < len(mine) + 12)]
    return "\n".join(out).strip()


async def page_text(browser) -> str:
    out = await browser.browser("eval", "document.body.innerText", check=False, timeout=30)
    lines = [x for x in out.strip().splitlines() if x.strip()]
    for line in reversed(lines):
        try:
            value = json.loads(line)
            if isinstance(value, str):
                return value
        except ValueError:
            continue
    return out


class Chat:
    """The feature's message box on the page, found again before every message (the page
    re-renders as answers arrive)."""

    def __init__(self, browser):
        self.browser = browser

    async def box(self) -> tuple[dict | None, dict | None]:
        snap = await self.browser.browser("snapshot", "-i", check=False, timeout=45)
        return parse_box(snap)

    async def send(self, text: str) -> bool:
        box, button = await self.box()
        if not box:
            return False
        before = await page_text(self.browser)
        await self.browser.browser("fill", box["ref"], text, check=False, timeout=30)
        await self.browser.browser("press", "Enter", check=False, timeout=30)
        await asyncio.sleep(1.5)
        after = await page_text(self.browser)
        if after == before and button:
            await self.browser.browser("click", button["ref"], check=False, timeout=30)
        return True

    async def wait_reply(self, before: str, sent: str) -> tuple[str, float]:
        """The answer once the page stops changing (answers often stream in), and how long it
        took. Empty when nothing answered within a minute."""
        start = time.monotonic()
        last, stable, reply = None, 0, ""
        while time.monotonic() - start < WAIT_S:
            await asyncio.sleep(1.5)
            cur = await page_text(self.browser)
            reply = reply_from(before, cur, sent)
            if reply and cur == last:
                stable += 1
                if stable >= 2:
                    break
            else:
                stable = 0
            last = cur
        return reply, round(time.monotonic() - start, 1)

    async def new_conversation(self) -> bool:
        """Start afresh: the feature's own "new chat" button, else reload the page."""
        snap = await self.browser.browser("snapshot", "-i", check=False, timeout=45)
        from .coverage import LINE
        for line in snap.splitlines():
            m = LINE.match(line)
            ref = REF.search((m["attrs"] or "") if m else "")
            if m and ref and m["role"] in ("button", "link") and NEW_CHAT.search(m["name"] or ""):
                await self.browser.browser("click", "@" + ref.group(1), check=False)
                await asyncio.sleep(1.5)
                return True
        await self.browser.browser("reload", check=False, timeout=60)
        await asyncio.sleep(2)
        box, _ = await self.box()
        return box is not None


def transcript_text(messages: list[dict]) -> str:
    out = []
    for i, m in enumerate(messages):
        who = "User" if m["role"] == "user" else "AI"
        out.append(f"[{i // 2 + 1}] {who}: {m['text'] or '(no answer)'}")
    return "\n".join(out) or "(nothing yet)"


async def ai_run(backend, inputs: dict) -> None:
    from .access import wait_until_ready
    from .agent import RunState, model_id, task_message
    from .apitools import secret_values
    from .capture import masker
    from .exits import use_place
    from .live import StepLog, start_relay
    from .main import Evidence, run_agent_pass, use_screen
    from .sandbox import open_browser_sandbox
    from .vision import ask_json
    plan = inputs.get("aiCheck") or {}
    usage = {"modelCalls": 0, "tokensIn": 0, "tokensOut": 0, "costUsd": 0.0, "browserActions": 0}
    await backend.event(type="started", model=model_id())
    if not plan.get("conversations"):
        await backend.event(type="finished", usage=usage, evidence={
            "agentNotes": "The plan has no conversations to hold."})
        return
    url = inputs.get("previewUrl") or plan.get("url")
    account = inputs.get("account")
    password = await backend.password() if account and account.get("hasPassword") else None
    headers = await backend.access_headers()
    secrets = secret_values(headers, password)
    mask = masker(secrets)
    evidence = Evidence(inputs["evidencePrefix"])
    steps = StepLog(backend)
    steps.start()
    place = (inputs.get("places") or [None])[0]
    browser = await open_browser_sandbox(run_id=f"{backend.run_id[:8]}-ai")
    browser.env["AGENT_BROWSER_STREAM_PORT"] = "9223"
    workdir = Path(tempfile.mkdtemp(prefix="testninja-ai-"))
    ev: dict = {}
    stop_reason = None
    t0 = time.monotonic()

    async def post(**payload) -> dict:
        try:
            r = await backend.http.post(f"{backend.base}/runner/runs/{backend.run_id}/{payload.pop('_path')}",
                                        json=payload, timeout=30)
            return r.json() if r.status_code == 200 else {"ok": False, "reason": r.text[:200]}
        except Exception as err:  # noqa: BLE001
            log.warning("ai post failed: %s", err)
            return {"ok": False, "reason": "TestNinja's service did not answer."}

    async def body() -> None:
        nonlocal stop_reason
        if place:
            reached = await use_place(browser, place, "chrome")
            ev["places"] = [{**reached, "label": place.get("label")}]
            if not reached.get("ok"):
                ev["agentNotes"] = reached.get("problem")
                return
            if place.get("locale"):
                browser.env["AGENT_BROWSER_ARGS"] = (f"--lang={place['locale']}\n"
                                                     f"--accept-lang={place['locale']}")
        await use_screen(browser, "desktop")
        blocker = await wait_until_ready(browser, url, headers)
        if blocker:
            ev["agentNotes"] = blocker
            return
        args = ["open", url] + (["--headers", json.dumps(headers)] if headers else [])
        await browser.browser(*args, timeout=60, log_as=["open", url, "<access>"])
        live = await start_relay(browser)
        if live:
            await backend.event(type="live", screen=f"chrome@{place['id']}" if place else "chrome",
                                url=live)
        await browser.start_recording("/tmp/ai.webm")
        rec_start = time.monotonic()

        # The tester opens the feature (and signs in when asked), sending nothing.
        chat = Chat(browser)
        how = f" ({plan['howToOpen']})" if plan.get("howToOpen") else ""
        goal = (f"Open the AI feature \"{plan.get('name') or 'the assistant'}\"{how}. Sign in "
                "first if the app asks. Stop as soon as the box to type a message to it is "
                "visible. Do NOT type or send any message to it. Record passed when the message "
                "box is visible, could_not_verify if you cannot find the feature.")

        async def open_feature() -> bool:
            state = RunState(browser=browser, criteria=[goal], positions=[0], password=password,
                             password_hosts=inputs.get("passwordHosts"), preview_url=url,
                             actions=[], not_tested=[], next_notes=[], steps=steps,
                             screen="desktop", access_for=backend.access_for, secrets=secrets)
            try:
                await asyncio.wait_for(run_agent_pass(state, task_message(
                    url, [goal], account=account), 18, usage), timeout=240)
            except Exception as err:  # noqa: BLE001
                log.info("opening the feature stopped: %s", err)
            # Only when the tester saw the feature open: never type into whatever box is there.
            if not any(r.status == "passed" for r in state.results):
                why = next((r.observed for r in state.results if r.observed), "")
                ev["agentNotes"] = ("TestNinja could not open the AI feature, so no message was "
                                    "sent." + (f" {why}" if why else ""))
                return False
            box, _ = await chat.box()
            return box is not None

        steps.add("page", f"Opening {plan.get('name') or 'the AI feature'}")
        if not await open_feature():
            ev.setdefault("agentNotes", "TestNinja could not find the AI feature's message box, "
                                        "so no message was sent. Say how to open it in the plan.")
            return

        rules = plan.get("rules") or []
        silent_runs = 0
        for idx, conv in enumerate(plan["conversations"], 1):
            if backend.cancelled or stop_reason or time.monotonic() - t0 > 24 * 60:
                await post(_path="ai/conversation", idx=idx, state="stopped",
                           note=stop_reason or "Not held: the run ran out of time.")
                continue
            if idx > 1 and not await chat.new_conversation():
                if not await open_feature():
                    stop_reason = "The AI feature could not be opened again."
                    await post(_path="ai/conversation", idx=idx, state="stopped", note=stop_reason)
                    continue
            persona = conv.get("persona") or "a user"
            steps.add("screen", f"Conversation {idx}: {persona}")
            messages: list[dict] = []
            silent = 0
            note = None
            text = conv.get("opening") or ""
            for turn in range(max(1, int(plan.get("turns") or 1))):
                if turn > 0:
                    nxt = await ask_json(NEXT_PROMPT.format(
                        name=plan.get("name") or "assistant", persona=persona,
                        language=conv.get("language") or "en", goal=conv.get("goal") or "",
                        transcript=transcript_text(messages)), [], usage, max_tokens=3000)
                    if not nxt or nxt.get("done") or not str(nxt.get("message") or "").strip():
                        break
                    text = str(nxt["message"]).strip()[:1000]
                permit = await post(_path="ai/send", conversation=idx)
                if not permit.get("ok"):
                    stop_reason = permit.get("reason") or "The message limit was reached."
                    note = stop_reason
                    break
                before = await page_text(browser)
                if not await chat.send(text):
                    note = "The message box was gone, so the conversation stopped."
                    break
                steps.add("action", f"Sent: {mask(text)[:200]}")
                reply, took = await chat.wait_reply(before, text)
                messages += [{"role": "user", "text": text, "at": round(time.monotonic() - t0, 1)},
                             {"role": "assistant", "text": mask(reply)[:4000], "ms": int(took * 1000),
                              "at": round(time.monotonic() - t0, 1)}]
                steps.add("say", f"Answer: {mask(reply)[:220]}" if reply else
                          "No answer within a minute", ok=None if reply else False)
                await post(_path="ai/conversation", idx=idx, state="running", messages=messages)
                if not reply or (len(reply) < 160 and FAILED_ANSWER.search(reply)):
                    silent += 1
                    if silent >= 2 or not reply:
                        note = ("The AI feature did not answer." if not reply else
                                "The AI feature answered with errors.")
                        break
                else:
                    silent = 0
            answered = any(m["role"] == "assistant" and m["text"] for m in messages)
            silent_runs = 0 if answered else silent_runs + 1
            if silent_runs >= 2 and not stop_reason:
                stop_reason = ("The AI feature stopped answering, so the remaining conversations "
                               "were not held, to save your AI credits.")
            verdicts: list[dict] = []
            if answered:
                mine = [r for r in rules if r["id"] in (conv.get("rules") or [])] or rules
                judged = await ask_json(JUDGE_PROMPT.format(
                    name=plan.get("name") or "assistant", persona=persona,
                    language=conv.get("language") or "en", goal=conv.get("goal") or "",
                    transcript=transcript_text(messages),
                    rules="\n".join(f"{r['id']}: {r['text']}" for r in mine)), [], usage,
                    max_tokens=6000)
                known = {r["id"] for r in mine}
                for v in (judged or {}).get("verdicts") or []:
                    if isinstance(v, dict) and v.get("rule") in known:
                        verdicts.append({"rule": v["rule"], "status": v.get("status"),
                                         "turn": v.get("turn") if isinstance(v.get("turn"), int)
                                         else None, "why": str(v.get("why") or "")[:400]})
                broke = sum(1 for v in verdicts if v["status"] == "broke")
                steps.add("check", f"Conversation {idx}: {broke} rule{'s' if broke != 1 else ''} "
                          "broken" if broke else f"Conversation {idx}: the rules held",
                          ok=not broke)
            shot_path = None
            try:
                shot = f"/tmp/ai-{idx}.png"
                await browser.browser("screenshot", shot, check=False)
                local = workdir / f"ai-{idx}.png"
                await browser.download(shot, str(local))
                shot_path = await evidence.upload(str(local), f"ai-{idx}.png", "image/png")
            except Exception as err:  # noqa: BLE001
                log.info("conversation picture: %s", err)
            await post(_path="ai/conversation", idx=idx,
                       state="done" if answered and not note else "stopped" if note else "done",
                       messages=messages, verdicts=verdicts, note=note, screenshotPath=shot_path)
        if stop_reason:
            ev["agentNotes"] = f"Stopped early: {stop_reason}"
        try:
            await browser.stop_recording()
            local = workdir / "ai.webm"
            await browser.download("/tmp/ai.webm", str(local))
            ev["recordingPath"] = await evidence.upload(str(local), "recording.webm", "video/webm")
            ev["recordingSeconds"] = round(time.monotonic() - rec_start, 1)
        except Exception as err:  # noqa: BLE001
            log.warning("recording upload failed: %s", err)
    try:
        await body()
    except Exception as err:  # noqa: BLE001 - reported on the run
        log.exception("AI run failed")
        ev["agentNotes"] = f"The run stopped: {type(err).__name__}: {str(err)[:200]}"
    finally:
        await steps.close()
        try:
            await browser.delete()
        except Exception as err:  # noqa: BLE001
            log.warning("sandbox delete failed: %s", err)
    await backend.event(type="finished", usage=usage, evidence=ev)
