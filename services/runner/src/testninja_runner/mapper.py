"""An explorer: one of the agents an exploration sends into an app to map it and find problems.

Each explorer is a run of its own (purpose "map") with its own browser, or its own pair of phones,
its live view and its recording. It starts with its part of the work (a focus the team gave, or
an area of the map), asks the backend for screens nobody has explored yet (`next_screens`), and
uses the app the way a person would.

On the web every new screen it reaches is captured on arrival, without the model asking: a
picture of what the screen shows, its elements, where the explorer came from and the control it
used; the page's errors, its speed, and (when the team asked) its accessibility. The explorer
reports what it sees wrong itself (`report_problem`): cut-off text, a control that does nothing,
wrong data. At the end, failed requests are pinned to the screen that made them, and designs
linked to screens it reached are checked.

On phones the explorer names each screen it reaches (`note_screen`), so the iPhone's and
Android's explorers meet on the same screens of the map, and the two are compared at the end.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import tempfile
import time
from pathlib import Path

from google.adk.agents import LlmAgent

from .access import wait_until_ready
from .agent import RunState, browser_tools, build_model, fixed
from .apitools import secret_values
from .capture import masker, start_network, stop_network
from .coverage import PageLog, screen_path, signin_wall
from .elements import DOM_JS, compact, parse_dom, parse_phone, scaled
from .live import StepLog, start_relay

log = logging.getLogger("testninja.mapper")

SEP = "@@TNMAP@@"
SHOT_WIDTH = 960            # web pictures on the map
PHONE_WIDTH = 480           # phone pictures on the map
MAX_SCREENS = 60
A11Y_TAGS = "wcag2a,wcag2aa,wcag21a,wcag21aa,wcag22aa"
NOT_FOUND = re.compile(r"\b(404|page not found|not found|doesn.t exist|does not exist)\b", re.I)
SLOW_MS = 4000
MAX_ON_SCREEN = 14          # actions on one screen before the explorer is told to move on
PASSIVE = ("snapshot", "get", "screenshot", "wait", "console", "errors", "eval", "vitals")
PATH_WORD = re.compile(r"(?<![\w.:/])(/[A-Za-z0-9][\w\-./]*)")

WEB_INSTRUCTION = """\
You are TestNinja's explorer, a careful QA engineer. You are explorer {me} of {n} mapping the app
{app} in a real browser: every screen, how the screens connect, and every problem a user would
run into. People watch you live, and the map fills in as you go.

How to work:
- The browser is open on the app. Call `snapshot` to read the page; act with `click`, `fill`,
  `select_option`, `press`, `hover`, `scroll`, `double_click`, and `open_url` (only this app's
  pages). Each new screen you reach is captured for the map automatically: just keep moving.
- Start with your part of the work (given below): the other explorers work at the same time
  on other parts, so go to yours first, right after signing in. When you have covered it, call
  `next_screens`: it gives you screens nobody has explored yet. Open each one, look around,
  then go on.
- {strategy}
- Use the app like a real user: open menus, tabs, dialogs, detail pages, settings and the empty
  states. Follow links and buttons rather than typing addresses when you can, so the map learns
  how screens connect.
- Changes: {changes}
- Never do any of these: {avoid}.
- Sign in with the test account when the app asks (`type_password` for the password).
- Report every real problem with `report_problem` as soon as you see it, quoting what is on the
  screen exactly:
  * visual: text cut off or overlapping, broken layout, a broken image, raw keys such as
    "settings.title", placeholder text left in;
  * behaviour: a control that does nothing, a wrong result, an error message, data not saved,
    navigation to the wrong place, a dead end with no way back;
  * content: wrong or nonsensical data, typos in the interface, wrong totals;
  * error: an error page or a crash screen.
  Page errors, failed requests, slow pages, broken links and accessibility issues are recorded
  automatically: don't report those yourself. Severity: high (blocks a user or loses data),
  medium (wrong, but a user can work around it), low (cosmetic). When the problem is on another
  screen than the one you are on now, pass that screen's address as `screen`.
- Keep moving: don't stay more than about ten actions on one screen, and don't explore a screen
  twice. Lines starting with NOTE: or TIME: after a snapshot come from TestNinja: follow them.
- When you move to a new area, say so in one short sentence.
- When your time is nearly up, or nothing new is left, call `finish` with two sentences: what you
  covered, and the most important thing you found.
"""

PHONE_INSTRUCTION = """\
You are TestNinja's explorer, a careful QA engineer. You are exploring the mobile app {app} on a
cloud {device} ({me} of {n} explorers): every screen, how the screens connect, and every problem
a user would run into. People watch you live, and the map fills in as you go.

How to work:
- The app is open. Call `look` to read the screen; act with `tap`, `type_into`, `scroll`,
  `swipe`, `long_press`, `go_back`. Use `look_at_screen` when the screen shows something the
  tree does not.
- Every time you arrive on a screen, call `note_screen` with the screen's name as the app shows
  it (its title, e.g. "Settings", "Add task"). When a screen in the known list is the same
  screen, use exactly that name, so both phones' explorers meet on the same screens.
- Start with your part of the work. When you have seen an area, call `next_screens` for screens
  nobody has explored yet on this phone.
- {strategy}
- Changes: {changes}
- Never do any of these: {avoid}.
- Sign in with the test account when the app asks (`type_password` for the password).
- Report every real problem with `report_problem` as soon as you see it, quoting what is on the
  screen exactly: visual (cut-off or overlapping text, broken layout, raw keys, placeholder text),
  behaviour (a control that does nothing, a wrong result, an error message, data not saved, a
  dead end), content (wrong data, typos), error (an error or crash screen). Crashes in the app's
  log are recorded automatically. Severity: high, medium or low.
- Keep moving: about ten actions per screen at most.
- When your time is nearly up, or nothing new is left, call `finish` with two sentences: what you
  covered, and the most important thing you found.
"""


def explorer_message(inputs: dict, ex: dict, start: str) -> str:
    parts = [f"App: {start}" if start else f"App: {ex.get('appLabel')}",
             f"Your part of the work: {ex.get('focus') or ex.get('sharedFocus') or 'start from the home screen and cover the main areas'}"]
    if ex.get("othersFocus"):
        parts.append("The other explorers take: " + "; ".join(ex["othersFocus"][:4]))
    known = [k for k in ex.get("known") or []][:40]
    if known:
        parts.append("Screens the map already knows (path or name, title):\n" + "\n".join(
            f"- {k['path']}" + (f" ({k['title']})" if k.get("title") else "") for k in known))
    account = inputs.get("account")
    if account:
        parts.append(f"Test account \"{account['label']}\": username `{account['username']}`."
                     + (" Use `type_password` for the password field." if account.get(
                         "hasPassword") else "")
                     + (f" Sign-in page: {account['loginUrl']}" if account.get("loginUrl")
                        else "")
                     + (f" Notes: {account['notes']}" if account.get("notes") else ""))
    if inputs.get("steering"):
        parts.append(f"Extra instructions from the team:\n{inputs['steering']}")
    parts.append(f"You have about {ex.get('minutes') or 10} minutes. Start now.")
    return "\n\n".join(parts)


def _fill(template: str, ex: dict, **more) -> str:
    changes = ("allowed: you may create test records, and fill forms with good and bad input "
               "(once with an empty required field or a bad value)" if ex.get("allowChanges")
               else "not allowed: only look and read. You may type into forms to see their "
                    "checks, but don't submit anything that creates, changes or deletes data")
    return template.format(me=ex.get("explorer") or 1, n=ex.get("explorers") or 1,
                           app=ex.get("appLabel") or "the app",
                           strategy=ex.get("strategyText") or "",
                           changes=changes, avoid=ex.get("avoid") or "nothing listed", **more)


# ---------------------------------------------------------------- the web explorer

class WebWatch:
    """Captures each new screen the web explorer reaches, and remembers where it went."""

    def __init__(self, backend, browser, evidence, workdir: Path, screen: str, mask,
                 a11y: bool, steps: StepLog | None, pagelog: PageLog, base: str):
        self.backend, self.browser, self.evidence = backend, browser, evidence
        self.workdir, self.screen, self.mask, self.a11y = workdir, screen, mask, a11y
        self.steps, self.pagelog, self.base = steps, pagelog, base
        self.seen: dict[str, str] = {}             # screen path -> address reached
        self.texts: dict[str, str] = {}            # screen path -> its words (design matching)
        self.arrivals: list[tuple[float, str]] = []  # (epoch ms, path), for failed requests
        self.tasks: list[asyncio.Task] = []
        self.n = 0
        self.current: str | None = None
        self.titles: dict[str, str] = {}           # screen path -> its name
        # A screen first seen behind a sign-in form is captured again once it shows itself.
        self.walls: set[str] = set()
        self.state = None                          # the explorer's RunState, for its actions
        self.arrived = 0                           # its action count when it reached this screen
        self.nudged = False
        self.deadline: float | None = None
        self.warned = False
        self.explorers = 1
        self._others: tuple[float, dict] = (0.0, {})

    def _actions(self) -> int:
        acts = getattr(self.state, "actions", None) or []
        return sum(1 for a in acts if (a.get("command") or [""])[0] not in PASSIVE)

    def _pace(self) -> list[str]:
        """Notes for the explorer: time nearly up, or too long on one screen."""
        out = []
        if self.deadline and not self.warned and time.time() > self.deadline - 75:
            self.warned = True
            out.append("TIME: about a minute is left. Report any problem you have not reported "
                       "yet, then call `finish`.")
        n = self._actions() - self.arrived
        if n >= MAX_ON_SCREEN and not self.nudged:
            self.nudged = True
            out.append(f"NOTE: you have done {n} actions on this screen. Move on now: call "
                       "`next_screens`, or open a screen you have not explored.")
        return out

    async def _visited_by_others(self, path: str) -> list[int]:
        """The other explorers that already reached this screen (asked at most every 15 s)."""
        if self.explorers < 2:
            return []
        at, data = self._others
        if time.time() - at > 15:
            try:
                r = await self.backend.http.get(
                    f"{self.backend.base}/runner/runs/{self.backend.run_id}/visited",
                    params={"platform": "web"}, timeout=8)
                data = r.json() if r.status_code == 200 else {}
            except Exception as err:  # noqa: BLE001  (a hint only)
                log.info("visited screens: %s", err)
                data = {}
            self._others = (time.time(), data)
        me = data.get("me")
        return [x for x in (data.get("visited") or {}).get(path, []) if x != me]

    def screen_for(self, screen: str, text: str) -> str | None:
        """The address of the screen a problem is on: the one the explorer named, else the one
        its words name (when they name exactly one other screen and not the current one)."""
        from urllib.parse import urljoin
        s = (screen or "").strip()
        if s:
            if s.startswith(("/", "http://", "https://")):
                p = screen_path(urljoin(self.base, s))
                return self.seen.get(p) or urljoin(self.base, s) if p else None
            for p, t in self.titles.items():
                if t and t.lower() == s.lower():
                    return self.seen.get(p)
            return None
        named = {screen_path(urljoin(self.base, w.rstrip(".,)"))) for w in PATH_WORD.findall(text)}
        named = {p for p in named if p and p in self.seen}
        if self.current in named or len(named - {self.current}) != 1:
            return None
        return self.seen[next(iter(named - {self.current}))]

    async def on_page(self, url: str, tree: str) -> str:
        url = (url or "").strip().splitlines()[-1].strip() if (url or "").strip() else ""
        path = screen_path(url)
        from urllib.parse import urlsplit
        if not path or (urlsplit(url).hostname or "") != (urlsplit(self.base).hostname or ""):
            return ""
        move = self.pagelog.last_move
        if path != self.current:
            self.arrived, self.nudged = self._actions(), False
        self.current = path
        wall = signin_wall(tree, urlsplit(url).path)
        again = path in self.walls and not wall      # signed in now: the screen itself
        if (path in self.seen and not again) or (path not in self.seen
                                                 and len(self.seen) >= MAX_SCREENS):
            return "\n".join(self._pace())
        if again:
            self.walls.discard(path)
            move = None                               # the same screen, not a new move
        elif wall:
            self.walls.add(path)
        elif NOT_FOUND.search(_heading(tree) or "") and not (move and move.get("via")):
            # The app's "not found" page at an address the explorer typed: not a screen of the
            # app (a link that leads there is a broken link, below).
            return "\n".join(self._pace())
        self.seen[path] = url
        self.arrivals.append((time.time() * 1000, path))
        self.n += 1
        seq = self.n
        png = f"/tmp/map-{seq}.png"
        cmds = [["wait", "400"], ["screenshot", png], ["eval", "--json", DOM_JS],
                ["get", "title"], ["console", "--json"], ["console", "--clear"],
                ["errors", "--json"], ["errors", "--clear"], ["vitals", "--json"]]
        if self.a11y:
            cmds.append(["a11y", "--json", "--tags", A11Y_TAGS])
        try:
            outs = await self.browser.browser_many(cmds, separator=SEP, timeout=120)
        except Exception as err:
            log.warning("capture of %s failed: %s", path, err)
            return ""
        dom = parse_dom(outs[2])
        title = _heading(tree) or (outs[3].strip().splitlines() or [""])[-1][:120]
        self.titles[path] = title
        if dom:
            self.texts[path] = " ".join(i["text"] for i in dom["items"])[:6000]
        frm = move["from"] if move else None
        via = move["via"] if move else None
        if self.steps:
            self.steps.add("page", f"Mapped {title or path}", screen=self.screen, url=url)
        self.tasks.append(asyncio.create_task(self._send(seq, png, url, path, title, dom, frm,
                                                         via, outs)))
        # A broken link only when a control on the app led here: an address the explorer typed
        # itself (to see the app's "not found" page) is not one.
        if NOT_FOUND.search(title or "") and frm and via:
            await self._problem(frm, "broken_link", "high",
                                f"“{via}” leads to a page that does not exist",
                                f"From {screen_path(frm) or frm}, “{via}” opens {path}, "
                                f"which shows “{title}”.",
                                key=f"{screen_path(frm)}>{path}", at_url=frm)
        notes = self._pace()
        if not wall and not again:
            others = await self._visited_by_others(path)
            if others:
                notes.append(f"NOTE: explorer {' and '.join(map(str, others))} already explored "
                             "this screen. Don't repeat their work: check only what they may "
                             "have missed here, then call `next_screens` for screens nobody has "
                             "covered.")
        return "\n".join(notes)

    async def _send(self, seq, png, url, path, title, dom, frm, via, outs) -> None:
        from PIL import Image
        image_path, width, height = None, None, None
        local = self.workdir / f"map-{seq}.png"
        try:
            await self.browser.download(png, str(local))
            img = Image.open(local).convert("RGB")
            if img.width > SHOT_WIDTH:
                img = img.resize((SHOT_WIDTH, round(img.height * SHOT_WIDTH / img.width)))
            width, height = img.size
            buf = io.BytesIO()
            img.save(buf, "WEBP", quality=80, method=4)
            webp = self.workdir / f"map-{seq}.webp"
            webp.write_bytes(buf.getvalue())
            image_path = await self.evidence.upload(str(webp), f"map/{seq}.webp", "image/webp")
        except Exception as err:
            log.warning("picture of %s not kept: %s", path, err)
        elements = None
        if dom and width:
            elements = compact(scaled(dom, width, round(dom["h"] * width / max(1, dom["w"]))))
        await self.backend.event(type="map", item={
            "kind": "screen", "platform": "web", "device": self.screen, "url": self.mask(url),
            "title": title, "imagePath": image_path, "width": width, "height": height,
            "elements": elements, "from": frm, "via": via})
        # Page errors, slowness and accessibility of the screen.
        for m in _errors(outs[4], outs[6], self.mask)[:4]:
            await self._problem(url, "error", "high" if m["uncaught"] else "medium",
                                ("Uncaught error: " if m["uncaught"] else "Console error: ")
                                + m["text"][:120], m["text"][:1500], key=m["text"][:200],
                                evidence={"console": m["text"][:1500]})
        try:
            v = json.loads(outs[8][outs[8].find("{"):])["data"]
            lcp = (v.get("lcp") or {}).get("startTime")
            if lcp and lcp > SLOW_MS:
                await self._problem(url, "slow", "medium" if lcp < 8000 else "high",
                                    f"Takes {lcp / 1000:.1f} s to show its main content",
                                    "Largest contentful paint measured while exploring.",
                                    key=f"slow:{path}", evidence={"seconds": round(lcp / 1000, 1)})
        except (ValueError, KeyError, TypeError, AttributeError, IndexError):
            pass
        if self.a11y and len(outs) > 9:
            from .pages import audit
            report = audit(outs[9], self.mask)
            for r in (report or {}).get("rules", [])[:6]:
                if r["impact"] not in ("critical", "serious"):
                    continue
                await self._problem(
                    url, "a11y", "high" if r["impact"] == "critical" else "medium",
                    r.get("help") or r["id"],
                    f"{r['elements']} element{'s' if r['elements'] != 1 else ''} break the rule "
                    f"“{r['id']}” (WCAG {', '.join(r.get('wcag') or []) or r.get('level') or ''}).",
                    key=f"a11y:{r['id']}", evidence={
                        "rule": r["id"], "help": r.get("help"), "helpUrl": r.get("helpUrl"),
                        "elements": [n["target"] for n in r.get("nodes") or []][:5]})

    async def _problem(self, url, kind, severity, title, detail, *, key=None, evidence=None,
                       at_url=None, image_path=None) -> None:
        ev = dict(evidence or {})
        if image_path:
            ev["imagePath"] = image_path
        await self.backend.event(type="map", item={
            "kind": "problem", "platform": "web", "device": self.screen,
            "url": self.mask(at_url or url), "problemKind": kind, "severity": severity,
            "title": title, "detail": detail, "key": key or title, "evidence": ev})

    async def drain(self) -> None:
        if self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)

    def path_at(self, ms: float) -> str | None:
        here = None
        for t, path in self.arrivals:
            if t <= ms + 300:
                here = path
        return here


def _heading(tree: str) -> str | None:
    from .coverage import parse
    heads = [e for e in parse(tree) if e["role"] == "heading" and e["name"]]
    main = next((e for e in heads if e["attrs"].get("level") == "1"), heads[0] if heads else None)
    return main["name"][:120] if main else None


def _errors(console_raw: str, errors_raw: str, mask) -> list[dict]:
    out = []
    try:
        for m in json.loads(console_raw[console_raw.find("{"):])["data"]["messages"][-60:]:
            if m.get("type") == "error" and (m.get("text") or "").strip():
                t = mask(m["text"])
                if "favicon" not in t and "Download the React DevTools" not in t:
                    out.append({"text": t[:2000], "uncaught": False})
    except (ValueError, KeyError, TypeError, IndexError):
        pass
    try:
        for e in json.loads(errors_raw[errors_raw.find("{"):])["data"]["errors"][-30:]:
            t = e.get("message") or e.get("text") or json.dumps(e)[:500] \
                if isinstance(e, dict) else str(e)
            out.append({"text": mask(t)[:2000], "uncaught": True})
    except (ValueError, KeyError, TypeError, IndexError):
        pass
    seen, unique = set(), []
    for m in out:
        if m["text"] not in seen:
            seen.add(m["text"])
            unique.append(m)
    return unique


def map_tools(state, backend, *, platform: str, device: str, shoot, current, upload,
              note=None, locate=None, finished: dict | None = None) -> list:
    """The explorer's own tools: the next screens, a problem it saw, finishing.
    `locate(screen, words)` gives where a problem is when it is not the current screen."""
    finished = finished if finished is not None else {}
    finished.setdefault("done", False)
    finished.setdefault("problems", 0)

    async def next_screens() -> str:
        """Screens nobody has explored yet, taken for you. Open each one and look around."""
        try:
            r = await backend.http.get(f"{backend.base}/runner/runs/{backend.run_id}/frontier",
                                       params={"take": 3, "platform": platform}, timeout=30)
            data = r.json() if r.status_code == 200 else {}
        except Exception as err:  # noqa: BLE001
            return f"ERROR: could not ask for screens ({type(err).__name__}); go on exploring."
        items = data.get("next") or []
        if not items:
            return (f"No screen is left that nobody explored ({data.get('visited', 0)} reached "
                    "so far). Look for screens the map does not know yet (menus, tabs, settings, "
                    "detail pages), or call `finish` if you have covered your part.")
        lines = []
        for i, it in enumerate(items, 1):
            if platform == "web":
                lines.append(f"{i}. {it.get('url') or it['path']}"
                             + (f" ({it['title']})" if it.get("title") else ""))
            else:
                lines.append(f"{i}. {it.get('title') or it['path']}"
                             + (f": {it['reach']}" if it.get("reach") else ""))
        return "Explore these next (others have taken the rest):\n" + "\n".join(lines)

    async def report_problem(kind: str, title: str, what_you_saw: str,
                             severity: str = "medium", screen: str = "") -> str:
        """Report a problem you saw.
        kind: "visual", "behaviour", "content" or "error".
        title: under 12 words, e.g. "Save button does nothing on an empty title".
        what_you_saw: what you did and what the screen showed, quoting texts exactly.
        severity: "high" (blocks a user or loses data), "medium" or "low" (cosmetic).
        screen: the screen the problem is on when it is not the one you are on now (its
        address, e.g. "/archive", or its name)."""
        kind = kind if kind in ("visual", "behaviour", "content", "error") else "behaviour"
        severity = severity if severity in ("high", "medium", "low") else "medium"
        if not title.strip():
            return "ERROR: give the problem a short title."
        image = None
        try:
            image = await shoot()
        except Exception as err:  # noqa: BLE001  (the report goes without its picture)
            log.info("problem picture: %s", err)
        where = current() or {}
        if locate is not None:
            there = locate(screen, f"{title} {what_you_saw}")
            if there:
                where = there
        steps = list(getattr(state, "recent_words", None) or [])[-8:]
        await backend.event(type="map", item={
            "kind": "problem", "platform": platform, "device": device, **where,
            "problemKind": kind, "severity": severity, "title": title.strip()[:200],
            "detail": what_you_saw.strip()[:2000], "key": title.strip()[:200],
            "evidence": {"imagePath": image, "steps": steps} if image else {"steps": steps}})
        state.step("mismatch", f"Problem: {title.strip()[:150]}", ok=False)
        finished["problems"] += 1
        return "Reported. Go on exploring."

    async def finish(summary: str) -> str:
        """Finish exploring, with two sentences: what you covered and the most important thing
        you found."""
        if not finished["done"]:
            finished["done"] = True
            await backend.event(type="map", item={"kind": "summary", "text": summary[:800],
                                                  "platform": platform})
        return "Done. Stop now."

    tools = [next_screens, report_problem, finish]
    if note:
        tools.insert(0, note)
    return tools


async def map_run(backend, inputs: dict) -> None:
    """One explorer, on the web or on phones."""
    if inputs.get("apps") and (inputs.get("viewport") in ("android", "ios")
                               or not inputs.get("previewUrl")):
        await map_phones(backend, inputs)
        return
    await map_web(backend, inputs)


async def map_web(backend, inputs: dict) -> None:
    from .main import Evidence, model_id, run_agent_pass, use_screen, within
    ex = inputs.get("exploration") or {}
    preview = inputs["previewUrl"]
    screen = inputs.get("viewport") or "desktop"
    account = inputs.get("account")
    password = await backend.password() if account and account.get("hasPassword") else None
    headers = await backend.access_headers()
    secrets = secret_values(headers, password)
    mask = masker(secrets)
    evidence = Evidence(inputs["evidencePrefix"])
    usage = {"modelCalls": 0, "tokensIn": 0, "tokensOut": 0, "costUsd": 0.0, "browserActions": 0}
    await backend.event(type="started", model=model_id())
    steps = StepLog(backend)
    steps.start()
    browser = await open_sandbox(backend.run_id)
    workdir = Path(tempfile.mkdtemp(prefix="testninja-map-"))
    ev: dict = {}
    minutes = max(3, min(25, int(ex.get("minutes") or 10)))
    place = (inputs.get("places") or [None])[0]
    if place:
        # Exploring as a visitor from another country (exits.py).
        from .exits import use_place
        reached = await use_place(browser, place, "chrome")
        if not reached.get("ok"):
            await steps.close()
            await browser.delete()
            await backend.event(type="map", item={"kind": "summary", "text": reached["problem"]})
            await backend.event(type="finished", usage=usage,
                                evidence={"agentNotes": reached["problem"],
                                          "places": [{**reached, "label": place.get("label")}]})
            return
        if place.get("locale"):
            browser.env["AGENT_BROWSER_ARGS"] = (f"--lang={place['locale']}\n"
                                                 f"--accept-lang={place['locale']}")
        ev["places"] = [{**reached, "label": place.get("label")}]
    try:
        await use_screen(browser, screen)
        blocker = await wait_until_ready(browser, preview, headers)
        if blocker:
            await backend.event(type="map", item={"kind": "summary", "text": blocker})
            await backend.event(type="finished", usage=usage, evidence={"agentNotes": blocker})
            return
        har = await start_network(browser, "chrome")
        args = ["open", preview] + (["--headers", json.dumps(headers)] if headers else [])
        await browser.browser(*args, timeout=60, log_as=["open", preview, "<access>"])
        live = await start_relay(browser)
        if live:
            await backend.event(type="live", screen="chrome", url=live)
        await browser.start_recording("/tmp/map.webm")
        pagelog = PageLog()
        watch = WebWatch(backend, browser, evidence, workdir, screen, mask,
                         bool(ex.get("a11y", True)), steps, pagelog, preview)
        watch.explorers = int(ex.get("explorers") or 1)
        state = RunState(browser=browser, criteria=["Explore the app"], positions=[1],
                         password=password, password_hosts=inputs.get("passwordHosts"),
                         preview_url=preview, steps=steps, screen=screen,
                         api_hosts=inputs.get("apiHosts"), access_for=backend.access_for,
                         secrets=secrets, pagelog=pagelog, on_page=watch.on_page)
        watch.state = state
        shots = {"n": 0}

        async def shoot() -> str | None:
            shots["n"] += 1
            remote = f"/tmp/problem-{shots['n']}.png"
            await browser.browser("screenshot", remote, timeout=60)
            local = workdir / f"problem-{shots['n']}.png"
            await browser.download(remote, str(local))
            return await evidence.upload(str(local), f"map/problem-{shots['n']}.png", "image/png")

        def current() -> dict:
            return {"url": mask(pagelog.url)} if pagelog.url else {}

        def locate(named: str, words: str) -> dict | None:
            url = watch.screen_for(named, words)
            return {"url": mask(url)} if url else None
        fin: dict = {}
        tools = [*browser_tools(state),
                 *map_tools(state, backend, platform="web", device=screen, shoot=shoot,
                            current=current, upload=evidence.upload, locate=locate,
                            finished=fin)]
        agent = LlmAgent(name="testninja_explorer", model=build_model(),
                         instruction=fixed(_fill(WEB_INSTRUCTION, ex)), tools=tools)
        steps.add("screen", f"Exploring on {screen}", screen=screen, at=0.0)
        watch.deadline = time.time() + minutes * 60
        await within(run_agent_pass(state, explorer_message(inputs, ex, preview),
                                    minutes * 16 + 20, usage, build=lambda _s: agent),
                     minutes * 60, usage)
        await watch.drain()
        if not fin.get("done"):
            # Time ran out before the explorer wrote its summary: say what it did.
            names = [watch.titles.get(p) or p for p in watch.seen][:8]
            await backend.event(type="map", item={"kind": "summary", "platform": "web", "text": (
                f"Reached {len(watch.seen)} screen{'s' if len(watch.seen) != 1 else ''}"
                + (f" ({', '.join(names)})" if names else "")
                + f" and reported {fin.get('problems', 0)} problem"
                + ("s" if fin.get("problems", 0) != 1 else "")
                + ". Time ran out before it wrote its own summary.")[:800]})
        # The last screen's errors, then failed requests pinned to the screen that made them.
        try:
            outs = await browser.browser_many([["console", "--json"], ["errors", "--json"]],
                                              separator=SEP, timeout=60)
            for m in _errors(outs[0], outs[1], mask)[:3]:
                if watch.current:
                    await watch._problem(watch.seen.get(watch.current) or preview, "error",
                                         "high" if m["uncaught"] else "medium",
                                         ("Uncaught error: " if m["uncaught"] else
                                          "Console error: ") + m["text"][:120], m["text"][:1500],
                                         key=m["text"][:200], evidence={"console": m["text"]})
        except Exception as err:  # noqa: BLE001
            log.info("last console read: %s", err)
        designs = inputs.get("designs") or []
        await browser.stop_recording()
        seconds = state.offset()
        rows = await stop_network(browser, "net-map", har, secrets)
        await pin_requests(watch, rows, preview)
        if designs and watch.seen:
            from .design import check_designs
            try:
                ev["designs"] = await check_designs(
                    browser, designs, dict(watch.seen), workdir=workdir, upload=evidence.upload,
                    usage=usage, steps=steps, page_texts=watch.texts)
            except Exception as err:  # noqa: BLE001
                log.warning("design checks failed: %s", err)
        try:
            await browser.download("/tmp/map.webm", str(workdir / "map.webm"))
            ev["recordingPath"] = await evidence.upload(str(workdir / "map.webm"),
                                                        "recording.webm", "video/webm")
            ev["recordingSeconds"] = seconds
        except Exception as err:
            log.warning("recording not kept: %s", err)
        ev["network"] = [{**r, "at": None, "position": None, "screen": screen}
                         for r in rows][-600:]
        ev["actions"] = state.actions[-400:]
        # A "not found" page the explorer typed the address of is not a screen of the app.
        ev["coverage"] = [{**p, "browser": "chrome"} for p in pagelog.export()
                          if screen_path(p["url"]) in watch.seen
                          or not NOT_FOUND.search(p.get("heading") or "")]
        ev["agentNotes"] = f"Explored {len(watch.seen)} screens." + (
            f" Stopped early: {usage['limitHit']}." if usage.get("limitHit") else "")
    finally:
        await steps.close()
        try:
            await browser.delete()
        except Exception as err:
            log.warning("sandbox delete failed: %s", err)
    usage["browserActions"] = len(ev.get("actions") or [])
    await backend.event(type="finished", usage=usage, evidence=ev)
    log.info("explored %d screens, $%.3f", len(ev.get("coverage") or []), usage["costUsd"])


async def open_sandbox(run_id: str):
    from .sandbox import open_browser_sandbox
    browser = await open_browser_sandbox(run_id=f"{run_id[:8]}-map")
    browser.env["AGENT_BROWSER_STREAM_PORT"] = "9223"
    return browser


async def pin_requests(watch: WebWatch, rows: list[dict], preview: str) -> None:
    """Failed requests from the browser's network log, each on the screen that made it."""
    from urllib.parse import urlsplit
    sent = 0
    for r in rows:
        status = r.get("status") or 0
        if not (status >= 400 or (status == 0 and r.get("error"))):
            continue
        if status in (401, 403) and r.get("type") not in ("document",):
            continue                          # often how an app checks who is signed in
        path = watch.path_at(r.get("t") or 0)
        if not path:
            continue
        url = r.get("url") or ""
        doc = r.get("type") == "document"
        kind = "broken_link" if doc and status == 404 else "request"
        severity = "high" if status >= 500 or (doc and status == 404) else "medium"
        short = urlsplit(url).path or url
        title = (f"{r.get('method') or 'GET'} {short[:80]} answered "
                 f"{status or 'no response'}")
        await watch._problem(watch.seen.get(path) or preview, kind, severity, title,
                             (r.get("resBody") or r.get("error") or "")[:1500] or None,
                             key=f"{r.get('method')} {short} {status}",
                             evidence={"url": url[:1000], "method": r.get("method"),
                                       "status": status or "no response"})
        sent += 1
        if sent >= 12:
            break


# ---------------------------------------------------------------- the phone explorer

async def map_phones(backend, inputs: dict) -> None:
    """One explorer on both phones at once (one agent per phone, each with the same part of the
    work), then the screens both reached compared side by side."""
    from .device_agent import DeviceRunState, build_device_agent
    from .devices import (Device, DeviceError, Limrun, open_app, open_device_sandbox,
                          start_devices, stop_devices)
    from .main import Evidence, model_id, run_agent_pass, within
    from .mobile import _app_problems
    ex = inputs.get("exploration") or {}
    apps = dict(inputs.get("apps") or {})
    platforms = [p for p in ("android", "ios") if p in apps]
    account = inputs.get("account")
    password = await backend.password() if account and account.get("hasPassword") else None
    evidence = Evidence(inputs["evidencePrefix"])
    usage = {"modelCalls": 0, "tokensIn": 0, "tokensOut": 0, "costUsd": 0.0, "browserActions": 0}
    await backend.event(type="started", model=model_id())
    steps = StepLog(backend)
    steps.start()
    minutes = max(3, min(25, int(ex.get("minutes") or 10)))
    ev: dict = {"deviceRecordings": [], "appProblems": [], "actions": []}
    if not platforms:
        await backend.event(type="finished", usage=usage,
                            evidence={"agentNotes": "No app build to explore."})
        await steps.close()
        return
    try:
        limrun = Limrun()
    except DeviceError as err:
        await steps.close()
        await backend.event(type="finished", usage=usage, evidence={"agentNotes": str(err)})
        return
    sandbox = await open_device_sandbox(run_id=backend.run_id[:8])
    workdir = Path(tempfile.mkdtemp(prefix="testninja-mapapp-"))
    devices: dict[str, Device] = {}
    shots: dict[str, dict[str, dict]] = {}          # platform -> path -> latest capture
    try:
        devices, problems = await start_devices(
            sandbox, limrun, {p: apps[p] for p in platforms}, inputs.get("devices") or {},
            backend.run_id[:8])
        for platform, reason in problems.items():
            await backend.event(type="map", item={"kind": "summary",
                                                  "text": f"{platform}: {reason}"})

        async def one(dev: Device) -> dict:
            from .live import phone_frames
            first = await open_app(sandbox, dev)
            if dev.app_id and "ERROR" in first[:200]:
                return {"error": first.split("\n")[0][:200]}
            await sandbox.ad(dev, "logs", "start", check=False, timeout=60)
            recording = f"/tmp/map-{dev.slot}.mp4"
            await sandbox.ad(dev, "record", "start", recording, timeout=90, check=False)
            stop = asyncio.Event()
            frames = asyncio.create_task(phone_frames(sandbox, dev, backend, dev.slot, stop))
            state = DeviceRunState(criteria=["Explore the app"], positions=[1], sandbox=sandbox,
                                   device=dev, password=password, steps=steps, screen=dev.slot,
                                   api_hosts=inputs.get("apiHosts"),
                                   password_hosts=inputs.get("passwordHosts"),
                                   access_for=backend.access_for)
            here = {"name": None}
            mine = shots.setdefault(dev.slot, {})
            count = {"n": 0}

            async def capture(tag: str) -> tuple[str | None, int | None, int | None, dict | None,
                                                 str | None]:
                from PIL import Image
                count["n"] += 1
                remote = f"/tmp/{dev.slot}-{tag}-{count['n']}.png"
                await sandbox.ad(dev, "screenshot", remote, timeout=60)
                snap_raw = await sandbox.ad(dev, "snapshot", "--json", timeout=60, check=False)
                local = workdir / f"{dev.slot}-{tag}-{count['n']}.png"
                await sandbox.download(remote, str(local))
                img = Image.open(local).convert("RGB")
                full_w, full_h = img.size
                snap = scaled(parse_phone(snap_raw), full_w, full_h)
                if img.width > PHONE_WIDTH:
                    img = img.resize((PHONE_WIDTH, round(img.height * PHONE_WIDTH / img.width)))
                buf = io.BytesIO()
                img.save(buf, "WEBP", quality=82, method=4)
                webp = workdir / f"{dev.slot}-{tag}-{count['n']}.webp"
                webp.write_bytes(buf.getvalue())
                path = await evidence.upload(str(webp), f"map/{dev.slot}-{tag}-{count['n']}.webp",
                                             "image/webp")
                return path, img.width, img.height, snap, str(local)

            async def note_screen(name: str, what_it_is: str = "", came_by: str = "") -> str:
                """Call this every time you arrive on a screen: its name as the app shows it
                (reuse a known screen's exact name when it is the same screen), what it is for,
                and the control you used to get here (e.g. "Settings tab")."""
                name = " ".join((name or "").split())[:80]
                if not name:
                    return "ERROR: give the screen's name."
                key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
                if key in mine:
                    previous, here["name"] = here["name"], name
                    return "Already mapped; go on." if previous == name else \
                        "Already mapped; go on to somewhere new."
                try:
                    path, w, h, snap, local = await capture("screen")
                except Exception as err:  # noqa: BLE001
                    log.warning("phone capture: %s", err)
                    path, w, h, snap, local = None, None, None, None, None
                mine[key] = {"name": name, "png": local, "snap": snap, "imagePath": path,
                             "width": w, "height": h}
                await backend.event(type="map", item={
                    "kind": "screen", "platform": dev.slot, "device": dev.label, "screen": name,
                    "title": name, "imagePath": path, "width": w, "height": h,
                    "elements": compact(scaled(snap, w, h)) if snap and w else None,
                    "from": here["name"], "via": came_by[:80]})
                steps.add("page", f"Mapped {name}", screen=dev.slot)
                here["name"] = name
                return "Mapped. Look around, then go on."

            async def shoot() -> str | None:
                path, *_ = await capture("problem")
                return path

            def current() -> dict:
                return {"screen": here["name"]} if here["name"] else {"screen": "Home"}

            base = build_device_agent(state)
            keep = [t for t in base.tools if getattr(t, "__name__", "") not in
                    ("record_result", "note_not_tested", "note_for_next_time")]
            tools = [*keep, *map_tools(state, backend, platform=dev.slot, device=dev.label,
                                       shoot=shoot, current=current, upload=evidence.upload,
                                       note=note_screen,
                                       locate=lambda named, _w: ({"screen": " ".join(
                                           named.split())[:80]} if named.strip() else None))]
            agent = LlmAgent(name="testninja_phone_explorer", model=build_model(),
                             instruction=fixed(_fill(PHONE_INSTRUCTION, ex, device=dev.label)),
                             tools=tools)
            steps.add("screen", f"Exploring on {dev.label}", screen=dev.slot, at=0.0)
            await within(run_agent_pass(state, explorer_message(inputs, ex, ""),
                                        minutes * 14 + 20, usage, build=lambda _s: agent),
                         minutes * 60, usage)
            stop.set()
            await asyncio.gather(frames, return_exceptions=True)
            out: dict = {"actions": state.actions}
            try:
                await sandbox.ad(dev, "record", "stop", timeout=180)
                local = workdir / f"{dev.slot}.mp4"
                await sandbox.download(recording, str(local))
                out["recording"] = {"screen": dev.slot, "device": dev.label,
                                    "path": await evidence.upload(str(local),
                                                                  f"recording-{dev.slot}.mp4",
                                                                  "video/mp4")}
            except Exception as err:  # noqa: BLE001
                log.warning("%s recording: %s", dev.slot, err)
            crashes = await _app_problems(sandbox, dev)
            for c in crashes[:4]:
                await backend.event(type="map", item={
                    "kind": "problem", "platform": dev.slot, "device": dev.label,
                    **current(), "problemKind": "crash" if c.get("kind") == "crash" else "error",
                    "severity": "high" if c.get("kind") == "crash" else "medium",
                    "title": (c.get("text") or "The app logged an error").split("\n")[0][:150],
                    "detail": (c.get("text") or "")[:1500],
                    "key": (c.get("text") or "")[:200], "evidence": {"console": c.get("text")}})
            out["problems"] = crashes
            return out

        parts = await asyncio.gather(*(one(d) for d in devices.values()), return_exceptions=True)
        for dev, part in zip(devices.values(), parts):
            if isinstance(part, BaseException):
                log.error("%s explorer failed: %r", dev.slot, part)
                continue
            ev["actions"] += part.get("actions") or []
            ev["appProblems"] += part.get("problems") or []
            if part.get("recording"):
                ev["deviceRecordings"].append(part["recording"])
        # The screens both phones reached, side by side.
        if len(shots) == 2 and inputs.get("platformChecks", True):
            from .platforms import compare_pairs
            both = [k for k in shots.get("ios", {}) if k in shots.get("android", {})]
            caps = []
            for k in both[:8]:
                for platform in ("ios", "android"):
                    s = shots[platform][k]
                    if s.get("png"):
                        caps.append({"criterion": f"screen:{k}", "path": f"/{k}",
                                     "screen": platform, "label": devices[platform].label,
                                     "png": s["png"], "snap": s["snap"],
                                     "imagePath": s["imagePath"], "width": s["width"],
                                     "height": s["height"]})
            try:
                found = await compare_pairs(caps, usage)
                for f in found:
                    f["criterion"] = None
                ev["platforms"] = found
            except Exception as err:  # noqa: BLE001
                log.warning("comparing the phones failed: %s", err)
        ev["devices"] = {d.slot: d.label for d in devices.values()}
        ev["agentNotes"] = (f"Explored {sum(len(v) for v in shots.values())} screens on "
                            f"{' and '.join(d.label for d in devices.values())}.")
    finally:
        await steps.close()
        await stop_devices(limrun, devices)
        await limrun.close()
        try:
            await sandbox.delete()
        except Exception as err:  # noqa: BLE001
            log.warning("device sandbox delete failed: %s", err)
    usage["browserActions"] = len(ev.get("actions") or [])
    ev["actions"] = sorted(ev["actions"], key=lambda a: a.get("at", 0))[-400:]
    await backend.event(type="finished", usage=usage, evidence=ev)
