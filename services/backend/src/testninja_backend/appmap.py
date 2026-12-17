"""The app map: every screen of an app with its pictures, the moves people make between screens,
and the problems explorer agents find there; and explorations, which send several explorers into
the app at once.

An exploration is several explorer agents, each a run of its own (runs.purpose "map") with its own
browser or phones, live view and recording. They share the work through the backend: each one
asks for the next screens nobody has taken yet (`/runner/runs/{id}/frontier`), and reports every
screen it reaches (a picture, where it came from, the control it used) and every problem it finds
as it goes (`map` events), so the map fills in while people watch. Test runs add to the same map:
the moves their testers made and pictures of the screens checks were judged on (coverage.py keeps
the controls and what the tests did with them).

Problems are pinned to the screen they were found on: crashes, page errors, failed requests,
broken links, accessibility issues, slow screens, and what the explorer saw (cut-off text,
overlapping controls, raw translation keys, wrong data). The same problem found again is one row,
seen once more. People file a problem as a Jira bug, hand it to a coding agent, or dismiss it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import urlsplit, urlunsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import db, launcher
from .coverage import NOT_A_SCREEN, _rows, app_label, resolve_app, screen_path
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens
from .runs import runner_auth

log = logging.getLogger("testninja.appmap")
router = APIRouter()

MAX_EXPLORERS = 5
MINUTES = (5, 10, 15, 20, 25)   # a runner execution lasts at most 30 minutes, setup included
WEB_SCREENS = ("desktop", "phone", "tablet")
APP_SCREENS = ("android", "ios")
KEEP_CAPTURES = 6               # per screen, platform and device
CLAIM_MINUTES = 8               # a screen an explorer took and did not reach goes back after this
KINDS = {
    "crash": "Crash", "error": "Page error", "request": "Failed request",
    "broken_link": "Broken link", "a11y": "Accessibility", "visual": "Looks broken",
    "slow": "Slow screen", "behaviour": "Unexpected behaviour", "content": "Wrong content",
    "layout": "Layout", "wording": "Wording", "translation": "Translation",
}
SEVERITIES = ("high", "medium", "low")
STRATEGIES = {
    "balanced": "Cover every main area, then go one level deeper into each: open its lists, "
                "details, forms and settings.",
    "wide": "Reach as many different screens as you can. Open each screen once, note it and "
            "move on; don't fill in forms beyond what you need to get somewhere.",
    "deep": "Take each flow end to end, the way a real user would: create something, find it, "
            "change it, and use the forms with good and bad input.",
    "unpredictable": "Use the app the unpredictable way real people do, to find what scripted "
                     "tests never try: after a main button, go back, then forward twice "
                     "(history tool); reload in the middle of a form; press a send button twice "
                     "quickly; leave a form half filled, go elsewhere and come back; open the "
                     "same screen in two ways; type odd input (a very long text, emoji, only "
                     "spaces, a negative number, text in another script, characters like "
                     "<>'\"&). Take a new path each time rather than one you took before. "
                     "Report anything that breaks, loses or doubles data, or ends in a confusing "
                     "state.",
}
# Where each web explorer starts when the team gave no focus and the map knows too little to
# hand out areas: different directions, so they don't walk the same path side by side.
DEFAULT_PARTS = (
    "the home screen and the screens its main menu leads to, in menu order",
    "the main menu from its last item backwards (settings, account, billing, help), then the "
    "screens those lead to",
    "detail pages, dialogs and forms: open items from the lists, then their create and edit "
    "forms",
    "empty states and edge cases: searches with no results, items that don't exist, bad input",
    "the user or account menu, notifications, help and anything behind a second level of menus",
)
NOT_FOUND_TITLE = re.compile(r"\b(404|not found|doesn.t exist|does not exist)\b", re.I)
DEFAULT_AVOID = ("Deleting accounts or shared data, payments and purchases, sending emails or "
                 "messages to real people, inviting users, changing team or billing settings")
STATE_WORD = {"queued": "Getting ready", "running": "Exploring", "finished": "Done",
              "error": "Stopped with an error", "cancelled": "Stopped"}


# ---------------------------------------------------------------- small helpers

def mobile_path(name: str | None) -> str | None:
    """A phone app's screen, named by the explorer ("Settings"), as a map path (/settings).
    Both platforms' explorers use the same names, so iPhone and Android meet on one screen."""
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:60]
    return f"/{slug}" if slug else None


def path_of(item: dict, platform: str) -> str | None:
    if platform == "web":
        return screen_path(item.get("url"))
    return mobile_path(item.get("screen") or item.get("title"))


_NOISE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|"
                    r"\b[0-9a-f]{12,}\b|\d+", re.I)


def fingerprint(*parts: str | None) -> str:
    """The same problem found again (ids and numbers aside) gets the same fingerprint."""
    text = "|".join(_NOISE.sub("#", (p or "").strip().lower()) for p in parts)
    return hashlib.sha1(" ".join(text.split()).encode()).hexdigest()[:20]


_STOP = set("a an the is are was be to of on in at it its and or but with when then that this "
             "for from as by no not nothing any does do did has have shows show".split())


def similar(a: str, b: str) -> float:
    """How alike two descriptions are: the share of their meaningful words they have in common
    (word stems, so "ignores" and "ignored" count as one)."""
    def words(t: str) -> set[str]:
        return {w[:6] for w in re.findall(r"[a-z0-9]+", (t or "").lower())
                if len(w) > 2 and w not in _STOP}
    x, y = words(a), words(b)
    if not x or not y:
        return 0.0
    return len(x & y) / min(len(x), len(y))


def on_address(url: str | None, base: str | None) -> str | None:
    """The same page on another address (an example address seen on an old preview, opened on
    the address this exploration uses)."""
    if not url or not base:
        return url or base
    p, b = urlsplit(url), urlsplit(base)
    return urlunsplit((b.scheme, b.netloc, p.path or "/", p.query,
                       p.fragment if p.fragment.startswith(("/", "!/")) else ""))


def iso(v) -> str | None:
    return v.isoformat() if v else None


# ---------------------------------------------------------------- starting an exploration

class CannotExplore(Exception):
    pass


class PlanItem(BaseModel):
    focus: str | None = Field(default=None, max_length=600)
    accountId: str | None = Field(default=None, max_length=60)


class ExploreIn(BaseModel):
    app: str | None = Field(default=None, max_length=300)
    address: str | None = Field(default=None, max_length=1000)
    screens: list[Literal["desktop", "phone", "tablet", "android", "ios"]] = Field(
        default_factory=lambda: ["desktop"], min_length=1, max_length=5)
    builds: dict[str, str] | None = None        # platform -> app build id
    explorers: int = Field(default=3, ge=1, le=MAX_EXPLORERS)
    minutes: int = 10
    strategy: Literal["balanced", "wide", "deep", "unpredictable"] = "balanced"
    # The team's own way to explore, in their words ("after each button, go back before
    # going forward twice"), added to the strategy.
    instructions: str | None = Field(default=None, max_length=1000)
    # Explore as a visitor from this place (places.py): its exit point, language and time zone.
    place: str | None = Field(default=None, max_length=60)
    focus: str | None = Field(default=None, max_length=2000)
    avoid: str | None = Field(default=None, max_length=1000)
    allowChanges: bool = False
    a11y: bool = True
    accountId: str | None = Field(default=None, max_length=60)
    plan: list[PlanItem] | None = Field(default=None, max_length=MAX_EXPLORERS)


def split_focus(focus: str | None, n: int) -> list[str | None]:
    """Focus areas spread over the explorers: one area each when the team listed several (one
    per line or separated by commas), else the same focus for all."""
    if not focus or not focus.strip():
        return [None] * n
    parts = [x.strip(" -•\t") for x in re.split(r"\n|;|,(?![^()]*\))", focus) if x.strip(" -•\t")]
    if len(parts) < 2 or n < 2:
        return [focus.strip()] * n
    out: list[list[str]] = [[] for _ in range(n)]
    for i, part in enumerate(parts):
        out[i % n].append(part)
    return [", ".join(x) if x else focus.strip() for x in out]


async def _account_ok(conn, installation_id: str, account: str | None) -> str | None:
    if not account or account == "none":
        return None
    row = await (await conn.execute(
        "select id from test_accounts where id::text = %s and installation_id = %s",
        (account, installation_id))).fetchone()
    if not row:
        raise CannotExplore("That test account no longer exists. Pick another one.")
    return str(row[0])


async def _builds(conn, installation_id: str, picked: dict[str, str] | None) -> dict:
    out = {}
    for platform, build_id in (picked or {}).items():
        if platform not in APP_SCREENS or not build_id:
            continue
        cur = await conn.execute(
            """select * from app_builds where id::text = %s and jira_installation = %s
               and platform = %s and state = 'ready'""", (build_id, installation_id, platform))
        row = await cur.fetchone()
        if not row:
            raise CannotExplore(f"That {'iPhone' if platform == 'ios' else 'Android'} build is "
                                "not ready or no longer exists. Pick another one.")
        out[platform] = dict(zip([c.name for c in cur.description], row))
    return out


async def start_exploration(installation_id: str, body: ExploreIn, *, trigger: str = "manual",
                            started_by: str | None = None, pull_request_id: str | None = None,
                            commit: str | None = None) -> dict:
    """Send explorers into an app. Returns the exploration as the map shows it."""
    from . import builds as app_builds
    from .accounts import default_account_id
    from .coverage import best_address
    from .runs import insert_and_launch
    if body.minutes not in MINUTES:
        raise CannotExplore("Pick a time limit of 5, 10, 15, 20 or 25 minutes.")
    web = [s for s in body.screens if s in WEB_SCREENS]
    phones = [s for s in body.screens if s in APP_SCREENS]
    async with db.pool.connection() as conn:
        builds = await _builds(conn, installation_id, {p: (body.builds or {}).get(p) for p in phones})
        phones = [p for p in phones if p in builds]
        address = (body.address or "").strip() or None
        if web and not address and body.app:
            address = await best_address(conn, installation_id, body.app)
        if address and not re.match(r"^https?://\S+\.\S+", address):
            raise CannotExplore("Write the address with https://, for example "
                                "https://staging.example.com.")
        if web and not address:
            raise CannotExplore("Give the address of the app to explore, such as your staging "
                                "site or a pull request's preview.")
        if not web and not phones:
            raise CannotExplore("Pick where to explore: a web address or an app build.")
        if body.app:
            app = body.app
        elif address:
            app = await resolve_app(conn, installation_id, {"preview_url": address})
        else:
            b = next(iter(builds.values()))
            app = (f"{b['host']}:{b['repo_full_name'].lower()}" if b.get("repo_full_name")
                   else f"app:{(b.get('app_id') or 'mobile').lower()}")
        busy = await (await conn.execute(
            """select id from explorations where installation_id = %s and app = %s
               and state = 'running' and created_at > now() - interval '2 hours' limit 1""",
            (installation_id, app))).fetchone()
        if busy:
            raise CannotExplore(f"TestNinja is already exploring {app_label(app)[0]}. Wait for "
                                "it to finish or stop it first.")
        account = await _account_ok(conn, installation_id, body.accountId) \
            if body.accountId else (await default_account_id(conn, installation_id))
        n = body.explorers if web else min(body.explorers, 2)    # phones cost device minutes
        foci = split_focus(body.focus, n)
        from .places import normalise as known_places
        place = (await known_places(conn, installation_id, [body.place]) or [None])[0] \
            if getattr(body, "place", None) else None
        plan = []
        for i in range(n):
            given = (body.plan or [])[i] if body.plan and i < len(body.plan) else None
            acc = account
            if given and given.accountId:
                acc = await _account_ok(conn, installation_id, given.accountId)
            plan.append({"focus": (given.focus.strip() if given and given.focus and
                                   given.focus.strip() else foci[i]),
                         "accountId": acc})
        devices = (await app_builds.settings(conn, installation_id))["devices"] if phones else None
        row = await (await conn.execute(
            """insert into explorations (installation_id, app, address, screens, app_builds,
                                         explorers, minutes, strategy, focus, avoid,
                                         allow_changes, a11y, account_id, plan, trigger,
                                         pull_request_id, commit_sha, started_by, instructions,
                                         place)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s, %s)
               returning id""",
            (installation_id, app, address, web + phones,
             json.dumps({p: app_builds.summary(b) for p, b in builds.items()}) if builds else None,
             n, body.minutes, body.strategy, (body.focus or "").strip() or None,
             (body.avoid or "").strip() or None, body.allowChanges, body.a11y, account,
             json.dumps(plan), trigger, pull_request_id, commit, started_by,
             (getattr(body, "instructions", None) or "").strip() or None,
             place))).fetchone()
        exploration_id = str(row[0])
        label = app_label(app)[0]
        for i in range(n):
            # Web explorers take the screen sizes in turn; on phones each explorer drives both
            # platforms at once, so they meet on the same screens and can be compared.
            screens = [web[i % len(web)]] if web else phones
            if web and phones and i == 0:
                screens = [web[0]]
            await insert_and_launch(
                conn, installation_id=installation_id, issue_key=f"map:{exploration_id}",
                ticket={"summary": f"Exploring {label}",
                        "context": plan[i]["focus"] or body.focus},
                preview=address if web else None, criteria=[], trigger="map",
                triggered_by=started_by, account_id=plan[i]["accountId"], purpose="map",
                screens=screens,
                app_builds={p: app_builds.summary(b) for p, b in builds.items()} if not web else None,
                devices=devices if not web else None, exploration_id=exploration_id,
                explorer=i + 1, app=app, places=[place] if place and web else None)
        # A web exploration with app builds too: one more explorer on the phones.
        if web and phones:
            await conn.execute("update explorations set explorers = explorers + 1 where id = %s",
                               (exploration_id,))
            plan.append({"focus": body.focus, "accountId": account})
            await conn.execute("update explorations set plan = %s where id = %s",
                               (json.dumps(plan), exploration_id))
            await insert_and_launch(
                conn, installation_id=installation_id, issue_key=f"map:{exploration_id}",
                ticket={"summary": f"Exploring {label}", "context": body.focus},
                preview=None, criteria=[], trigger="map", triggered_by=started_by,
                account_id=account, purpose="map", screens=phones,
                app_builds={p: app_builds.summary(b) for p, b in builds.items()},
                devices=devices, exploration_id=exploration_id, explorer=n + 1, app=app)
    return await exploration_view(installation_id, exploration_id)


# ---------------------------------------------------------------- what an explorer reads

async def explorer_inputs(conn, run_id: str) -> dict | None:
    """What an explorer is told: its part of the work, the strategy, what to avoid, and the
    screens the map already knows."""
    cur = await conn.execute(
        """select e.*, r.explorer as me from runs r join explorations e on e.id = r.exploration_id
           where r.id = %s""", (run_id,))
    row = await cur.fetchone()
    if not row:
        return None
    e = dict(zip([c.name for c in cur.description], row))
    plan = e["plan"] or []
    me = e["me"] or 1
    mine = plan[me - 1] if me - 1 < len(plan) else {}
    known = await _rows(conn, """select path, title, platform from app_screens
                                 where installation_id = %s and app = %s
                                 order by last_seen_at desc limit 80""",
                        (e["installation_id"], e["app"]))
    parts = default_parts(e, plan, [k for k in known if k["platform"] == "web"])
    focus = mine.get("focus") or (parts[me - 1] if me - 1 < len(parts) else None)
    others = [p.get("focus") or (parts[i] if i < len(parts) else None)
              for i, p in enumerate(plan) if i != me - 1]
    others = [o for o in others if o]
    return {"id": str(e["id"]), "explorer": me, "explorers": e["explorers"], "app": e["app"],
            "appLabel": app_label(e["app"])[0], "minutes": e["minutes"],
            "strategy": e["strategy"],
            "strategyText": STRATEGIES.get(e["strategy"], "") + (
                f"\nThe team asks you to explore this way too: {e['instructions']}"
                if e.get("instructions") else ""),
            "focus": focus, "sharedFocus": e["focus"],
            "avoid": e["avoid"] or DEFAULT_AVOID, "allowChanges": e["allow_changes"],
            "a11y": e["a11y"], "trigger": e["trigger"], "othersFocus": others,
            "known": [{"path": k["path"], "title": k["title"], "platform": k["platform"]}
                      for k in known]}


def default_parts(e: dict, plan: list[dict], known: list[dict]) -> list[str | None]:
    """A part of the app for each web explorer the team gave no focus: the areas the map
    already knows, shared out (an area is a path's first segment), else a direction each."""
    screens = e.get("screens") or []
    if e.get("focus") or not any(s in WEB_SCREENS for s in screens):
        return [None] * len(plan)
    # With app builds too, the last explorer drives the phones.
    web_n = len(plan) - (1 if any(s in APP_SCREENS for s in screens) else 0)
    if web_n < 2:
        return [None] * len(plan)
    areas: dict[str, list[dict]] = {}
    for k in known:
        if NOT_A_SCREEN.search(k["path"]) or NOT_FOUND_TITLE.search(k.get("title") or ""):
            continue
        areas.setdefault(k["path"].strip("/").split("/")[0], []).append(k)
    out: list[str | None] = []
    if len(areas) >= web_n:
        groups: list[list[dict]] = [[] for _ in range(web_n)]
        for i, area in enumerate(sorted(areas.values(), key=len, reverse=True)):
            if i < web_n:
                groups[i].extend(area)
            else:
                min(groups, key=len).extend(area)
        for g in groups:
            names = [f"{k['path']}" + (f" ({k['title']})" if k.get("title") else "")
                     for k in sorted(g, key=lambda k: k["path"])][:10]
            out.append("these screens and everything they lead to: " + ", ".join(names))
    else:
        out = [DEFAULT_PARTS[i % len(DEFAULT_PARTS)] for i in range(web_n)]
    return out + [None] * (len(plan) - len(out))


async def _run_row(conn, run_id: str) -> dict | None:
    cur = await conn.execute(
        """select r.id, r.installation_id, r.exploration_id, r.explorer, r.app, r.purpose,
                  r.preview_url, e.address, e.app as e_app, e.created_at as e_created
           from runs r left join explorations e on e.id = r.exploration_id where r.id = %s""",
        (run_id,))
    row = await cur.fetchone()
    return dict(zip([c.name for c in cur.description], row)) if row else None


@router.get("/runner/runs/{run_id}/frontier")
async def frontier(run_id: Annotated[str, Depends(runner_auth)],
                   take: int = Query(default=3, ge=1, le=8),
                   platform: str = Query(default="web", max_length=10)) -> dict:
    """The next screens for this explorer: ones the exploration has not reached and no other
    explorer has taken. They are taken for this explorer for a few minutes."""
    async with db.pool.connection() as conn:
        run = await _run_row(conn, run_id)
        if not run or not run["exploration_id"]:
            raise HTTPException(404, {"error": "not an exploring run"})
        return await next_screens(conn, run, take, "web" if platform == "web" else platform)


@router.get("/runner/runs/{run_id}/visited")
async def visited(run_id: Annotated[str, Depends(runner_auth)],
                  platform: str = Query(default="web", max_length=10)) -> dict:
    """The screens this exploration's explorers reached, and which of them reached each: an
    explorer arriving where another has been is told so."""
    async with db.pool.connection() as conn:
        run = await _run_row(conn, run_id)
        if not run or not run["exploration_id"]:
            raise HTTPException(404, {"error": "not an exploring run"})
        rows = await _rows(conn, """select path, visitors from exploration_screens
                                    where exploration_id = %s and platform = %s
                                      and state = 'visited'""",
                           (run["exploration_id"], platform))
    return {"me": run["explorer"] or 1,
            "visited": {r["path"]: list(r["visitors"] or []) for r in rows}}


async def next_screens(conn, run: dict, take: int, platform: str) -> dict:
    eid, me = run["exploration_id"], run["explorer"] or 1
    inst, app = run["installation_id"], run["e_app"] or run["app"]
    rows = await _rows(conn, """select path, explorer, state, at from exploration_screens
                                where exploration_id = %s and platform = %s""", (eid, platform))
    stale = datetime.now(UTC) - timedelta(minutes=CLAIM_MINUTES)
    visited = {r["path"] for r in rows if r["state"] == "visited"}
    taken = {r["path"] for r in rows if r["state"] == "claimed" and r["explorer"] != me
             and r["at"] >= stale}
    mine = [r["path"] for r in rows if r["state"] == "claimed" and r["explorer"] == me
            and r["at"] >= stale]
    kind = "web" if platform == "web" else "mobile"
    screens = await _rows(conn, """select path, title, example_url, links, last_seen_at
                                   from app_screens where installation_id = %s and app = %s
                                   and platform = %s""", (inst, app, kind))
    by_path = {s["path"]: s for s in screens}
    order: list[str] = []
    # Screens the explored screens link to come first (the next ring out), then the rest of
    # what the map knows, most recently seen first.
    for s in sorted((by_path[p] for p in visited if p in by_path),
                    key=lambda s: s["last_seen_at"], reverse=True):
        order += [x for x in (s["links"] or []) if x not in order]
    order += [s["path"] for s in sorted(screens, key=lambda s: s["last_seen_at"], reverse=True)
              if s["path"] not in order]
    picked: list[str] = [p for p in mine if p not in visited][:take]
    for path in order:
        if len(picked) >= take:
            break
        if path in visited or path in taken or path in picked or NOT_A_SCREEN.search(path):
            continue
        got = await (await conn.execute(
            """insert into exploration_screens (exploration_id, path, explorer, state, platform)
               values (%s, %s, %s, 'claimed', %s)
               on conflict (exploration_id, path, platform) do update
                 set explorer = excluded.explorer, at = now()
                 where exploration_screens.state = 'claimed'
                   and (exploration_screens.explorer = excluded.explorer
                        or exploration_screens.at < now() - make_interval(mins => %s))
               returning path""", (eid, path, me, platform, CLAIM_MINUTES))).fetchone()
        if got:
            picked.append(path)
    out = []
    for path in picked:
        s = by_path.get(path) or {}
        item = {"path": path, "title": s.get("title")}
        if platform == "web":
            item["url"] = on_address(s.get("example_url") or path, run["address"]
                                     or run["preview_url"])
        else:
            move = await (await conn.execute(
                """select m.from_path, m.via, f.title from screen_moves m
                   left join app_screens f on f.installation_id = m.installation_id
                        and f.app = m.app and f.path = m.from_path
                   where m.installation_id = %s and m.app = %s and m.to_path = %s
                   order by m.explores + m.tests desc limit 1""", (inst, app, path))).fetchone()
            if move:
                via = max((move[1] or {}).items(), key=lambda kv: kv[1], default=(None, 0))[0]
                item["reach"] = (f"From “{move[2] or move[0]}”" + (f", tap “{via}”" if via else ""))
        out.append(item)
    return {"next": out, "visited": len(visited), "known": len(screens),
            "takenByOthers": len(taken)}


# ---------------------------------------------------------------- what explorers report

async def upsert_screen(conn, inst: str, app: str, path: str, *, title: str | None,
                        url: str | None, platform: str, found_by: str) -> None:
    await conn.execute(
        """insert into app_screens (installation_id, app, path, title, example_url, platform,
                                    found_by)
           values (%s, %s, %s, %s, %s, %s, %s)
           on conflict (installation_id, app, path) do update
             set title = coalesce(excluded.title, app_screens.title),
                 example_url = coalesce(excluded.example_url, app_screens.example_url),
                 last_seen_at = now()""",
        (inst, app, path, (title or None) and title[:120], (url or None) and url[:500],
         "web" if platform == "web" else "mobile", found_by))


async def add_capture(conn, inst: str, app: str, path: str, *, platform: str, device: str,
                      source: str, run_id: str | None, exploration_id: str | None,
                      image: str, width: int | None, height: int | None,
                      title: str | None = None, url: str | None = None,
                      elements: list | None = None) -> None:
    await conn.execute(
        """insert into screen_captures (installation_id, app, path, platform, device, source,
                                        run_id, exploration_id, image_path, width, height, title,
                                        url, elements)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (inst, app, path, platform, (device or platform)[:40], source, run_id, exploration_id,
         image, width, height, (title or None) and title[:200], (url or None) and url[:1000],
         json.dumps(elements[:300]) if elements else None))
    await conn.execute(
        """delete from screen_captures where id in (
             select id from screen_captures
             where installation_id = %s and app = %s and path = %s and platform = %s
               and device = %s
             order by created_at desc offset %s)""",
        (inst, app, path, platform, (device or platform)[:40], KEEP_CAPTURES))


async def add_move(conn, inst: str, app: str, from_path: str, to_path: str, via: str | None,
                   *, explore: bool) -> None:
    if not from_path or not to_path or from_path == to_path:
        return
    via = " ".join((via or "").split())[:80]
    await conn.execute(
        """insert into screen_moves (installation_id, app, from_path, to_path, via, tests,
                                     explores)
           values (%s, %s, %s, %s, %s, %s, %s)
           on conflict (installation_id, app, from_path, to_path) do update
             set via = case when %s = '' then screen_moves.via
                            else jsonb_set(screen_moves.via, array[%s],
                                           to_jsonb(coalesce((screen_moves.via->>%s)::int, 0) + 1))
                       end,
                 tests = screen_moves.tests + excluded.tests,
                 explores = screen_moves.explores + excluded.explores,
                 last_seen_at = now()""",
        (inst, app, from_path, to_path, json.dumps({via: 1} if via else {}),
         0 if explore else 1, 1 if explore else 0, via, via, via))


async def add_problem(conn, inst: str, app: str, path: str, item: dict, *,
                      run_id: str | None, exploration_id: str | None, platform: str,
                      device: str | None) -> str | None:
    kind = item.get("problemKind") if item.get("problemKind") in KINDS else "behaviour"
    severity = item.get("severity") if item.get("severity") in SEVERITIES else "medium"
    title = " ".join(str(item.get("title") or KINDS[kind]).split())[:200]
    key = item.get("key") or title
    fp = fingerprint(kind, path if kind not in ("request", "error") else "", key)
    # What an explorer saw itself comes in its own words: two explorers (or two explorations)
    # describing the same thing on the same screen are one problem, seen twice.
    if kind in ("behaviour", "visual", "content", "error") and not item.get("key_exact"):
        rows = await (await conn.execute(
            """select fingerprint, title, detail from map_problems where installation_id = %s
               and app = %s and path = %s and kind = %s and state in ('open', 'filed')""",
            (inst, app, path, kind))).fetchall()
        mine = f"{title} {item.get('detail') or ''}"
        same = max(rows, key=lambda r: similar(mine, f"{r[1]} {r[2] or ''}"), default=None)
        if same and similar(mine, f"{same[1]} {same[2] or ''}") >= 0.42:
            fp = same[0]
    evidence = {k: v for k, v in (item.get("evidence") or {}).items()
                if k in ("imagePath", "width", "height", "url", "method", "status", "console",
                         "rule", "help", "elements", "seconds", "box", "steps", "helpUrl")}
    cur = await conn.execute(
        """insert into map_problems (installation_id, app, path, fingerprint, kind, severity,
                                     title, detail, evidence, platform, device, exploration_id,
                                     run_id)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           on conflict (installation_id, app, fingerprint) do update
             set seen = map_problems.seen + 1, last_seen_at = now(),
                 detail = excluded.detail, evidence = excluded.evidence,
                 run_id = excluded.run_id, exploration_id = excluded.exploration_id,
                 path = excluded.path,
                 severity = case when array_position(array['high','medium','low'],
                                                     excluded.severity)
                                      < array_position(array['high','medium','low'],
                                                       map_problems.severity)
                                 then excluded.severity else map_problems.severity end
           returning id""",
        (inst, app, path, fp, kind, severity, title,
         (str(item.get("detail") or "")[:2000] or None), json.dumps(evidence), platform,
         (device or None), exploration_id, run_id))
    row = await cur.fetchone()
    return str(row[0]) if row else None


async def on_map_event(conn, run_id: str, item: dict) -> None:
    """A screen an explorer reached, or a problem it found, saved as it arrives."""
    run = await _run_row(conn, run_id)
    if not run or not run["exploration_id"]:
        return
    inst, app, eid = run["installation_id"], run["e_app"] or run["app"], run["exploration_id"]
    platform = item.get("platform") if item.get("platform") in ("web", "ios", "android") else "web"
    kind = item.get("kind")
    if kind == "summary":
        await conn.execute(
            """update explorations set summary = coalesce(summary, '{}'::jsonb)
                   || jsonb_build_object('notes', coalesce(summary->'notes', '{}'::jsonb)
                                         || jsonb_build_object(%s::text, %s::text))
               where id = %s""", (str(run["explorer"] or 1), str(item.get("text") or "")[:800],
                                  eid))
        return
    if platform == "web":
        from .previews import host_of
        base = run["address"] or run["preview_url"]
        if item.get("url") and host_of(item["url"]) != host_of(base):
            return                     # another site (a sign-in service, a payment page)
    path = path_of(item, platform)
    if not path:
        return
    if kind == "screen":
        await upsert_screen(conn, inst, app, path, title=item.get("title"),
                            url=item.get("url") if platform == "web" else None,
                            platform=platform, found_by="explore")
        if item.get("imagePath"):
            await add_capture(conn, inst, app, path, platform=platform,
                              device=item.get("device") or platform, source="explore",
                              run_id=run_id, exploration_id=str(eid), image=item["imagePath"],
                              width=item.get("width"), height=item.get("height"),
                              title=item.get("title"), url=item.get("url"),
                              elements=item.get("elements"))
        # The first explorer to reach a screen keeps it; every one that reached it is a visitor.
        await conn.execute(
            """insert into exploration_screens (exploration_id, path, explorer, state, platform,
                                                visitors)
               values (%s, %s, %s, 'visited', %s, array[%s]::integer[])
               on conflict (exploration_id, path, platform) do update
                 set explorer = case when exploration_screens.state = 'visited'
                                     then exploration_screens.explorer
                                     else excluded.explorer end,
                     at = case when exploration_screens.state = 'visited'
                               then exploration_screens.at else now() end,
                     state = 'visited',
                     visitors = case when excluded.explorer = any(exploration_screens.visitors)
                                     then exploration_screens.visitors
                                     else exploration_screens.visitors || excluded.explorer
                                end""",
            (eid, path, run["explorer"] or 1, platform, run["explorer"] or 1))
        src = item.get("from")
        if src:
            from_path = path_of({"url": src, "screen": src}, platform)
            if from_path:
                await add_move(conn, inst, app, from_path, path, item.get("via"), explore=True)
    elif kind == "problem":
        # A problem puts its screen on the map, even one the explorer never stopped to look at
        # (a request a page made, a link that leads nowhere).
        await upsert_screen(conn, inst, app, path, title=None,
                            url=item.get("url") if platform == "web" else None,
                            platform=platform, found_by="explore")
        await add_problem(conn, inst, app, path, item, run_id=run_id, exploration_id=str(eid),
                          platform=platform, device=item.get("device"))


async def on_run_finished(run_id: str) -> None:
    """An explorer stopped: when it was the last one, close the exploration with its figures
    and refresh what shows it (the pull request comment)."""
    try:
        async with db.pool.connection() as conn:
            run = await _run_row(conn, run_id)
            if not run or not run["exploration_id"]:
                return
            eid = run["exploration_id"]
            states = [r[0] for r in await (await conn.execute(
                "select state from runs where exploration_id = %s", (eid,))).fetchall()]
            if any(s in ("queued", "running") for s in states):
                return
            final = "cancelled" if states and all(s == "cancelled" for s in states) else "finished"
            figures = await exploration_figures(conn, str(eid))
            row = await (await conn.execute(
                """update explorations set state = %s, finished_at = now(),
                          summary = coalesce(summary, '{}'::jsonb) || %s::jsonb
                   where id = %s and state = 'running' returning pull_request_id""",
                (final, json.dumps(figures), eid))).fetchone()
            if row and row[0]:
                from .pullrequests import load_pr, update_comment
                pr = await load_pr(conn, str(row[0]))
                if pr:
                    await update_comment(conn, pr)
    except Exception:  # noqa: BLE001  (the map is kept either way)
        log.exception("closing the exploration of %s failed", run_id)


async def exploration_figures(conn, eid: str) -> dict:
    e = await (await conn.execute(
        "select installation_id, app, created_at from explorations where id = %s",
        (eid,))).fetchone()
    if not e:
        return {}
    inst, app, created = e
    screens = (await (await conn.execute(
        """select count(distinct path) from exploration_screens
           where exploration_id = %s and state = 'visited'""", (eid,))).fetchone())[0]
    new = await _rows(conn, """select path, title from app_screens
                               where installation_id = %s and app = %s and first_seen_at >= %s
                               order by first_seen_at limit 20""", (inst, app, created))
    problems = await _rows(conn, """select kind, severity from map_problems
                                    where exploration_id = %s and last_seen_at >= %s""",
                           (eid, created))
    moves = (await (await conn.execute(
        """select count(*) from screen_moves where installation_id = %s and app = %s
           and last_seen_at >= %s and explores > 0""", (inst, app, created))).fetchone())[0]
    cost = (await (await conn.execute(
        "select coalesce(sum(cost_usd), 0) from runs where exploration_id = %s",
        (eid,))).fetchone())[0]
    return {"screens": screens, "newScreens": [{"path": n["path"], "title": n["title"]}
                                               for n in new],
            "moves": moves, "problems": len(problems),
            "high": sum(1 for p in problems if p["severity"] == "high"),
            "costUsd": float(cost or 0)}


# ---------------------------------------------------------------- explorations, as the map shows them

async def exploration_view(installation_id: str, exploration_id: str) -> dict:
    async with db.pool.connection() as conn:
        cur = await conn.execute("select * from explorations where id::text = %s and "
                                 "installation_id = %s", (exploration_id, installation_id))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(404, {"error": "That exploration no longer exists."})
        e = dict(zip([c.name for c in cur.description], row))
        runs = await _rows(conn, """
            select r.id, r.explorer, r.state, r.screens, r.viewport, r.started_at, r.created_at,
                   r.finished_at, r.error, r.live is not null as live, a.label as account,
                   (select count(*) from exploration_screens s where s.exploration_id = r.exploration_id
                      and r.explorer = any(s.visitors) and s.state = 'visited') as visited,
                   (select count(*) from map_problems p where p.run_id = r.id) as problems,
                   (select text from run_steps st where st.run_id = r.id
                      order by st.seq desc limit 1) as last_step
            from runs r left join test_accounts a on a.id = r.test_account_id
            where r.exploration_id = %s order by r.explorer""", (e["id"],))
        figures = await exploration_figures(conn, str(e["id"])) if e["state"] == "running" else {}
    plan = e["plan"] or []
    explorers = []
    for r in runs:
        mine = plan[r["explorer"] - 1] if r["explorer"] and r["explorer"] - 1 < len(plan) else {}
        explorers.append({
            "runId": str(r["id"]), "explorer": r["explorer"], "state": r["state"],
            "stateLabel": STATE_WORD.get(r["state"], r["state"]),
            "screens": r["screens"] or [r["viewport"] or "desktop"],
            "focus": mine.get("focus"), "account": r["account"], "visited": r["visited"],
            "problems": r["problems"], "lastStep": r["last_step"],
            "live": bool(r["live"]) and r["state"] in ("queued", "running"),
            "startedAt": iso(r["started_at"] or r["created_at"]),
            "finishedAt": iso(r["finished_at"]), "error": (r["error"] or "")[:300] or None})
    summary = {**(e["summary"] or {}), **figures}
    summary.pop("costUsd", None)            # model cost is never shown
    return {"id": str(e["id"]), "app": e["app"], "appLabel": app_label(e["app"])[0],
            "address": e["address"], "screens": e["screens"], "state": e["state"],
            "trigger": e["trigger"], "minutes": e["minutes"], "strategy": e["strategy"],
            "focus": e["focus"], "createdAt": iso(e["created_at"]),
            "finishedAt": iso(e["finished_at"]), "startedBy": e["started_by"],
            "explorers": explorers, "summary": summary}


async def recent_explorations(installation_id: str, app: str | None, limit: int = 6) -> list[dict]:
    async with db.pool.connection() as conn:
        rows = await _rows(conn, f"""
            select id from explorations where installation_id = %s
            {'and app = %s' if app else ''} order by created_at desc limit %s""",
            (installation_id, *((app,) if app else ()), limit))
    return [await exploration_view(installation_id, str(r["id"])) for r in rows]


# ---------------------------------------------------------------- the map's extra layers

async def map_layers(conn, installation_id: str, app: str, paths: list[str]) -> dict:
    """What the map draws besides coverage: a picture per screen, the moves between screens,
    open problems, linked designs and how screens compare across platforms."""
    caps = await _rows(conn, """
        select distinct on (path) path, image_path, width, height, platform, device, created_at
        from screen_captures where installation_id = %s and app = %s
        order by path, (platform = 'web' and device = 'desktop') desc, created_at desc""",
                       (installation_id, app))
    links = await launcher.signed_urls([c["image_path"] for c in caps])
    platforms = await _rows(conn, """select path, array_agg(distinct platform) as platforms,
                                            array_agg(distinct device) as devices
                                     from screen_captures where installation_id = %s and app = %s
                                     group by path""", (installation_id, app))
    moves = await _rows(conn, """select from_path, to_path, via, tests, explores
                                 from screen_moves where installation_id = %s and app = %s
                                 order by tests + explores desc limit 400""",
                        (installation_id, app))
    problems = await _rows(conn, """select path, severity, count(*) as n from map_problems
                                    where installation_id = %s and app = %s and state = 'open'
                                    group by path, severity""", (installation_id, app))
    designs = await _rows(conn, """
        select l.path, l.name, c.state, jsonb_array_length(c.differences) as diffs
        from design_links l
        left join lateral (select state, differences from design_checks d
                           where d.installation_id = l.installation_id and d.app = l.app
                             and d.path = l.path order by created_at desc limit 1) c on true
        where l.installation_id = %s and l.app = %s""", (installation_id, app))
    compared = await _rows(conn, """
        select distinct on (path) path, state, jsonb_array_length(differences) as diffs,
               screen_a, screen_b
        from platform_checks where installation_id = %s and app = %s and path is not null
        order by path, created_at desc""", (installation_id, app))
    explored = await _rows(conn, """select distinct s.path from exploration_screens s
                                    join explorations e on e.id = s.exploration_id
                                    where e.installation_id = %s and e.app = %s
                                    and s.state = 'visited'""", (installation_id, app))
    per: dict[str, dict] = {}
    for c in caps:
        per.setdefault(c["path"], {})["capture"] = {
            "url": links.get(c["image_path"]), "width": c["width"], "height": c["height"],
            "platform": c["platform"], "device": c["device"]}
    for p in platforms:
        per.setdefault(p["path"], {}).update(platforms=sorted(p["platforms"]),
                                             devices=sorted(p["devices"]))
    for p in problems:
        d = per.setdefault(p["path"], {}).setdefault("problems", {"high": 0, "medium": 0, "low": 0})
        d[p["severity"]] = d.get(p["severity"], 0) + p["n"]
    for d in designs:
        per.setdefault(d["path"], {})["design"] = {"name": d["name"], "state": d["state"],
                                                   "differences": d["diffs"] or 0}
    for c in compared:
        per.setdefault(c["path"], {})["compare"] = {"state": c["state"],
                                                    "differences": c["diffs"] or 0,
                                                    "a": c["screen_a"], "b": c["screen_b"]}
    for x in explored:
        per.setdefault(x["path"], {})["explored"] = True
    return {"perScreen": per,
            "moves": [{"from": m["from_path"], "to": m["to_path"], "tests": m["tests"],
                       "explores": m["explores"],
                       "via": sorted((m["via"] or {}).items(), key=lambda kv: -kv[1])[:3]}
                      for m in moves]}


# ---------------------------------------------------------------- one screen in detail

async def screen_detail(installation_id: str, app: str, path: str) -> dict:
    async with db.pool.connection() as conn:
        cur = await conn.execute("""select * from app_screens where installation_id = %s
                                    and app = %s and path = %s""", (installation_id, app, path))
        row = await cur.fetchone()
        screen = dict(zip([c.name for c in cur.description], row)) if row else {"path": path}
        caps = await _rows(conn, """select id, platform, device, source, run_id, image_path,
                                           width, height, title, url, created_at
                                    from screen_captures where installation_id = %s and app = %s
                                    and path = %s order by created_at desc limit 24""",
                           (installation_id, app, path))
        moves_in = await _rows(conn, """select m.from_path as path, m.via, m.tests, m.explores,
                                               s.title from screen_moves m
                                        left join app_screens s on s.installation_id = m.installation_id
                                             and s.app = m.app and s.path = m.from_path
                                        where m.installation_id = %s and m.app = %s
                                        and m.to_path = %s order by m.tests + m.explores desc
                                        limit 12""", (installation_id, app, path))
        moves_out = await _rows(conn, """select m.to_path as path, m.via, m.tests, m.explores,
                                                s.title from screen_moves m
                                         left join app_screens s on s.installation_id = m.installation_id
                                              and s.app = m.app and s.path = m.to_path
                                         where m.installation_id = %s and m.app = %s
                                         and m.from_path = %s order by m.tests + m.explores desc
                                         limit 12""", (installation_id, app, path))
        problems = await _rows(conn, """select * from map_problems where installation_id = %s
                                        and app = %s and path = %s
                                        order by (state = 'open') desc,
                                                 array_position(array['high','medium','low'], severity),
                                                 last_seen_at desc limit 40""",
                               (installation_id, app, path))
        visits = (await (await conn.execute(
            """select count(distinct exploration_id) from exploration_screens s
               join explorations e on e.id = s.exploration_id
               where e.installation_id = %s and e.app = %s and s.path = %s
               and s.state = 'visited'""", (installation_id, app, path))).fetchone())[0]
        from . import design, platforms
        design_info = await design.screen_design(conn, installation_id, app, path)
        compares = await platforms.for_screen(conn, installation_id, app, path)
    links = await launcher.signed_urls([c["image_path"] for c in caps]
                                       + [(p["evidence"] or {}).get("imagePath") for p in problems])

    def move(m):
        return {"path": m["path"], "title": m["title"], "tests": m["tests"],
                "explores": m["explores"],
                "via": [k for k, _ in sorted((m["via"] or {}).items(), key=lambda kv: -kv[1])][:3]}
    return {
        "path": path, "title": screen.get("title"), "url": screen.get("example_url"),
        "platform": screen.get("platform") or "web", "foundBy": screen.get("found_by"),
        "firstSeenAt": iso(screen.get("first_seen_at")), "lastSeenAt": iso(screen.get("last_seen_at")),
        "explorations": visits,
        "captures": [{"id": str(c["id"]), "platform": c["platform"], "device": c["device"],
                      "source": c["source"], "runId": str(c["run_id"]) if c["run_id"] else None,
                      "url": links.get(c["image_path"]), "width": c["width"],
                      "height": c["height"], "title": c["title"], "pageUrl": c["url"],
                      "at": iso(c["created_at"])} for c in caps if links.get(c["image_path"])],
        "movesIn": [move(m) for m in moves_in], "movesOut": [move(m) for m in moves_out],
        "problems": [problem_view(p, links) for p in problems],
        "design": design_info, "compares": compares}


def problem_view(p: dict, links: dict | None = None) -> dict:
    ev = p.get("evidence") or {}
    return {"id": str(p["id"]), "path": p["path"], "kind": p["kind"],
            "kindLabel": KINDS.get(p["kind"], p["kind"]), "severity": p["severity"],
            "title": p["title"], "detail": p["detail"], "platform": p["platform"],
            "device": p["device"], "seen": p["seen"], "state": p["state"],
            "bugKey": p["bug_key"], "note": p["note"],
            "firstSeenAt": iso(p["first_seen_at"]), "lastSeenAt": iso(p["last_seen_at"]),
            "imageUrl": (links or {}).get(ev.get("imagePath")),
            "evidence": {k: v for k, v in ev.items() if k != "imagePath"}}


# ---------------------------------------------------------------- acting on problems

def problem_prompt(p: dict, app: str) -> str:
    ev = p.get("evidence") or {}
    label, _ = app_label(app)
    lines = [f"TestNinja's explorer found a problem in {label} on the screen {p['path']}.",
             "", f"{KINDS.get(p['kind'], 'Problem')}: {p['title']}"]
    if p.get("detail"):
        lines += ["", p["detail"]]
    if ev.get("url"):
        lines.append(f"\nRequest: {ev.get('method') or 'GET'} {ev['url']} answered "
                     f"{ev.get('status') or 'no response'}")
    if ev.get("console"):
        lines.append(f"\nConsole: {str(ev['console'])[:800]}")
    if ev.get("rule"):
        lines.append(f"\nAccessibility rule: {ev['rule']}" + (f" ({ev['help']})" if ev.get("help")
                                                              else ""))
    if ev.get("elements"):
        lines.append("Elements: " + "; ".join(str(e)[:200] for e in ev["elements"][:4]))
    if ev.get("steps"):
        lines.append("\nHow the explorer got there:\n" + "\n".join(f"- {s}" for s in ev["steps"][:10]))
    lines += ["", f"Seen {p['seen']} time{'s' if p['seen'] != 1 else ''}"
              f"{' on ' + p['device'] if p.get('device') else ''}.",
              "Find the cause in the code, fix it, and explain the fix in one or two sentences."]
    return "\n".join(lines)


def bug_adf(p: dict, app: str, hub: str | None) -> dict:
    from .report_pages import bullets, h, p as para, t
    ev = p.get("evidence") or {}
    label, _ = app_label(app)
    content = [para(t(f"Found by TestNinja's explorer in {label}, on "), t(p["path"], "code"),
                    t(f". Seen {p['seen']} time{'s' if p['seen'] != 1 else ''}"
                      f"{', on ' + p['device'] if p.get('device') else ''}."))]
    if p.get("detail"):
        content.append(para(t(p["detail"])))
    facts = []
    if ev.get("url"):
        facts.append([t("Request: "), t(f"{ev.get('method') or 'GET'} {ev['url']}", "code"),
                      t(f" answered {ev.get('status') or 'no response'}")])
    if ev.get("console"):
        facts.append([t("Console: "), t(str(ev["console"])[:500], "code")])
    if ev.get("rule"):
        facts.append([t("Accessibility rule: "), t(str(ev["rule"]), "code")]
                     + ([t(f" {ev['help']}")] if ev.get("help") else []))
    if facts:
        content += [h("What TestNinja saw", 3), bullets(facts)]
    if ev.get("steps"):
        content += [h("How to get there", 3), bullets([[t(str(s))] for s in ev["steps"][:10]])]
    if hub:
        content.append(para(t("Open the app map", href=f"{hub}/map")))
    return {"type": "doc", "version": 1, "content": content}


async def _problem(conn, installation_id: str, problem_id: str) -> dict:
    cur = await conn.execute("select * from map_problems where id::text = %s and "
                             "installation_id = %s", (problem_id, installation_id))
    row = await cur.fetchone()
    if not row:
        raise HTTPException(404, {"error": "That problem is no longer on the map."})
    return dict(zip([c.name for c in cur.description], row))


# ---------------------------------------------------------------- Forge routes

class AppIn(BaseModel):
    app: str | None = Field(default=None, max_length=300)


@router.post("/forge/map/options")
async def explore_options(body: AppIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """What the Explore panel offers: addresses, test accounts, app builds and the defaults."""
    from .coverage import best_address, list_apps
    async with db.pool.connection() as conn:
        apps = await list_apps(conn, ctx.installation_id)
        app = body.app or (apps[0]["id"] if apps else None)
        best = await best_address(conn, ctx.installation_id, app) if app else None
        stage = await (await conn.execute(
            "select check_address, compare_address from installations where installation_id = %s",
            (ctx.installation_id,))).fetchone()
        recent = await _rows(conn, """
            select distinct on (preview_url) preview_url, created_at, pull_request
            from runs where installation_id = %s and preview_url is not null
              and (%s::text is null or app = %s) and created_at > now() - interval '30 days'
            order by preview_url, created_at desc""", (ctx.installation_id, app, app))
        accounts = await _rows(conn, """select id, label, is_default from test_accounts
                                        where installation_id = %s order by is_default desc,
                                        created_at""", (ctx.installation_id,))
        repo = app.split(":", 1)[1] if app and app.split(":")[0] in ("bitbucket", "github") else None
        builds = await _rows(conn, """
            select id, platform, app_name, name, file_name, version, build_number, commit_sha,
                   branch, created_at from app_builds
            where jira_installation = %s and state = 'ready'
              and (%s::text is null or lower(repo_full_name) = %s)
            order by created_at desc limit 20""", (ctx.installation_id, repo, repo))
        running = await (await conn.execute(
            """select id from explorations where installation_id = %s and state = 'running'
               and (%s::text is null or app = %s) order by created_at desc limit 1""",
            (ctx.installation_id, app, app))).fetchone()
    addresses: list[dict] = []
    seen: set[str] = set()

    def add(url, label, hint=None):
        if url and url not in seen:
            seen.add(url)
            addresses.append({"value": url, "label": label, "hint": hint})
    if stage and stage[0]:
        add(stage[0], "Staging", stage[0])
    if best:
        add(best, "Latest address" if best != (stage or [None])[0] else "Staging", best)
    if stage and stage[1]:
        add(stage[1], "Comparison address", stage[1])
    for r in sorted(recent, key=lambda r: r["created_at"], reverse=True)[:6]:
        add(r["preview_url"], f"Preview of pull request #{r['pull_request']}"
            if r["pull_request"] else "Tested address", r["preview_url"])
    return {"apps": apps, "app": app, "addresses": addresses,
            "accounts": [{"id": str(a["id"]), "label": a["label"], "isDefault": a["is_default"]}
                         for a in accounts],
            "builds": {p: [{"id": str(b["id"]), "name": b["app_name"] or b["name"]
                            or b["file_name"], "version": b["version"],
                            "buildNumber": b["build_number"],
                            "commit": (b["commit_sha"] or "")[:7] or None,
                            "branch": b["branch"], "at": iso(b["created_at"])}
                           for b in builds if b["platform"] == p][:6] for p in APP_SCREENS},
            "defaults": {"explorers": 3, "minutes": 10, "strategy": "balanced",
                         "avoid": DEFAULT_AVOID},
            "minutes": list(MINUTES), "maxExplorers": MAX_EXPLORERS,
            "running": str(running[0]) if running else None}


@router.post("/forge/map/explore")
async def explore(body: ExploreIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .runs import upsert_installation
    await upsert_installation(ctx)
    try:
        return {"exploration": await start_exploration(ctx.installation_id, body,
                                                       started_by=ctx.account_id)}
    except CannotExplore as err:
        raise HTTPException(409, {"error": str(err)}) from err


@router.post("/forge/map/explorations")
async def explorations(body: AppIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    found = await recent_explorations(ctx.installation_id, body.app)
    return {"explorations": found,
            "running": next((e for e in found if e["state"] == "running"), None)}


class ExplorationRef(BaseModel):
    id: str = Field(max_length=60)


@router.post("/forge/map/exploration")
async def exploration(body: ExplorationRef,
                      ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    return {"exploration": await exploration_view(ctx.installation_id, body.id)}


@router.post("/forge/map/exploration/stop")
async def stop(body: ExplorationRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .runs import cancel
    async with db.pool.connection() as conn:
        ids = [str(r[0]) for r in await (await conn.execute(
            """select r.id from runs r join explorations e on e.id = r.exploration_id
               where e.id::text = %s and e.installation_id = %s
               and r.state in ('queued', 'running')""",
            (body.id, ctx.installation_id))).fetchall()]
    for run_id in ids:
        await cancel(ctx.installation_id, run_id)
    async with db.pool.connection() as conn:
        figures = await exploration_figures(conn, body.id)
        await conn.execute(
            """update explorations set state = 'cancelled', finished_at = now(),
                      summary = coalesce(summary, '{}'::jsonb) || %s::jsonb
               where id::text = %s and installation_id = %s and state = 'running'""",
            (json.dumps(figures), body.id, ctx.installation_id))
    return {"exploration": await exploration_view(ctx.installation_id, body.id)}


class ScreenRef(BaseModel):
    app: str = Field(max_length=300)
    path: str = Field(max_length=300)


@router.post("/forge/map/screen")
async def screen(body: ScreenRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    return {"screen": await screen_detail(ctx.installation_id, body.app, body.path)}


class ProblemsIn(BaseModel):
    app: str = Field(max_length=300)
    state: Literal["open", "dismissed", "filed", "all"] = "open"


@router.post("/forge/map/problems")
async def problems(body: ProblemsIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        rows = await _rows(conn, f"""
            select p.*, s.title as screen_title from map_problems p
            left join app_screens s on s.installation_id = p.installation_id and s.app = p.app
                 and s.path = p.path
            where p.installation_id = %s and p.app = %s
            {'' if body.state == 'all' else 'and p.state = %s'}
            order by array_position(array['high','medium','low'], p.severity),
                     p.last_seen_at desc limit 200""",
            (ctx.installation_id, body.app, *(() if body.state == "all" else (body.state,))))
    links = await launcher.signed_urls([(r["evidence"] or {}).get("imagePath") for r in rows[:60]])
    return {"problems": [{**problem_view(r, links), "screenTitle": r["screen_title"]}
                         for r in rows]}


class ProblemUpdate(BaseModel):
    id: str = Field(max_length=60)
    state: Literal["open", "dismissed"]
    note: str | None = Field(default=None, max_length=500)


@router.post("/forge/map/problem/update")
async def update_problem(body: ProblemUpdate,
                         ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        await _problem(conn, ctx.installation_id, body.id)
        await conn.execute(
            """update map_problems set state = %s, note = %s,
                      dismissed_by = case when %s = 'dismissed' then %s else null end
               where id::text = %s and installation_id = %s""",
            (body.state, (body.note or "").strip() or None, body.state, ctx.account_id,
             body.id, ctx.installation_id))
        p = await _problem(conn, ctx.installation_id, body.id)
    return {"problem": problem_view(p, await launcher.signed_urls(
        [(p["evidence"] or {}).get("imagePath")]))}


class ProblemRef(BaseModel):
    id: str = Field(max_length=60)


@router.post("/forge/map/problem/prompt")
async def prompt(body: ProblemRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        p = await _problem(conn, ctx.installation_id, body.id)
    return {"prompt": problem_prompt(p, p["app"])}


class ProblemBug(ProblemRef):
    projectKey: str = Field(min_length=1, max_length=20)
    summary: str | None = Field(default=None, max_length=250)


@router.post("/forge/map/problem/bug")
async def problem_bug(body: ProblemBug, ctx: Annotated[ForgeContext, Depends(forge_context)],
                      tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """A Jira bug for a problem the explorer found, with what it saw and how it got there."""
    from .pagechecks import _issue_types
    from .suites import hub_url
    if not tokens.user:
        raise HTTPException(403, {"error": "Jira did not let TestNinja act for you. Reload "
                                           "the page and allow access when asked."})
    project = body.projectKey.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,19}", project):
        raise HTTPException(400, {"error": "Give the key of the Jira project, such as KAN."})
    async with db.pool.connection() as conn:
        p = await _problem(conn, ctx.installation_id, body.id)
    jira = JiraClient(ctx.cloud_id, tokens.user)
    types = await _issue_types(jira, project)
    if not types:
        raise HTTPException(409, {"error": f"TestNinja cannot create work items in {project}."})
    label, _ = app_label(p["app"])
    summary = (body.summary or "").strip() or f"{p['title']} ({label}, {p['path']})"
    created = await jira.post("/rest/api/3/issue", {"fields": {
        "project": {"key": project}, "issuetype": {"id": types[0]["id"]},
        "summary": summary[:250], "description": bug_adf(p, p["app"], hub_url(ctx.site_url)),
        "labels": ["testninja", "found-exploring"]}})
    key = created["key"]
    image = (p["evidence"] or {}).get("imagePath")
    if image:
        try:
            await attach_image(ctx.cloud_id, tokens.user, key, image)
        except Exception as err:  # noqa: BLE001  (the bug stands without its picture)
            log.info("could not attach the screen to %s: %s", key, err)
    async with db.pool.connection() as conn:
        await conn.execute("""update map_problems set state = 'filed', bug_key = %s
                              where id = %s""", (key, p["id"]))
    site = (ctx.site_url or "").rstrip("/")
    return {"key": key, "url": f"{site}/browse/{key}"}


async def attach_image(cloud_id: str, token: str, issue_key: str, path: str) -> None:
    import asyncio

    import httpx
    data = await asyncio.to_thread(lambda: launcher.bucket().blob(path).download_as_bytes())
    ext = path.rsplit(".", 1)[-1].lower()
    mime = {"png": "image/png", "webp": "image/webp", "jpg": "image/jpeg"}.get(ext, "image/png")
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.post(
            f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3/issue/{issue_key}/attachments",
            headers={"Authorization": f"Bearer {token}", "X-Atlassian-Token": "no-check"},
            files={"file": (f"screen.{ext}", data, mime)})
    if r.status_code >= 400:
        raise RuntimeError(f"Jira answered {r.status_code}: {r.text[:200]}")


# ---------------------------------------------------------------- pull requests

async def explore_pull_request(run_id: str) -> None:
    """After a pull request's run, when the team turned it on: one explorer goes around the
    screens the change reaches, so the comment can say what is new and what broke there."""
    try:
        async with db.pool.connection() as conn:
            cur = await conn.execute(
                """select r.installation_id, r.app, r.preview_url, r.pull_request_id, r.commit_sha,
                          r.impact_id, r.purpose, r.state, i.explore_prs, r.test_account_id
                   from runs r join installations i on i.installation_id = r.installation_id
                   where r.id = %s""", (run_id,))
            row = await cur.fetchone()
            if not row:
                return
            run = dict(zip([c.name for c in cur.description], row))
            if (run["purpose"] != "test" or not run["pull_request_id"] or not run["explore_prs"]
                    or not run["preview_url"] or run["state"] != "finished"):
                return
            done = await (await conn.execute(
                """select 1 from explorations where pull_request_id = %s and commit_sha = %s""",
                (run["pull_request_id"], run["commit_sha"]))).fetchone()
            if done:
                return
            focus = None
            if run["impact_id"]:
                g = await (await conn.execute("select graph from impact_maps where id = %s",
                                              (run["impact_id"],))).fetchone()
                areas = [n for n in ((g[0] if g else None) or {}).get("nodes") or []
                         if n.get("kind") == "area"]
                parts = []
                for a in areas[:6]:
                    pages = ", ".join((a.get("pages") or [])[:4])
                    parts.append(a.get("label", "") + (f" ({pages})" if pages else ""))
                focus = "; ".join(x for x in parts if x) or None
        body = ExploreIn(app=run["app"], address=run["preview_url"], explorers=1, minutes=10,
                         strategy="deep", focus=focus or "The screens this pull request changes",
                         accountId=str(run["test_account_id"]) if run["test_account_id"] else None)
        await start_exploration(run["installation_id"], body, trigger="pull_request",
                                pull_request_id=str(run["pull_request_id"]),
                                commit=run["commit_sha"])
    except CannotExplore as err:
        log.info("no exploration for the pull request of %s: %s", run_id, err)
    except Exception:  # noqa: BLE001
        log.exception("exploring the pull request of %s failed", run_id)


async def pull_request_summary(conn, pr_id: str, commit: str | None) -> dict | None:
    """The pull request's latest exploration, for its comment."""
    cur = await conn.execute(
        """select id, state, summary, app from explorations where pull_request_id = %s
           and (%s::text is null or commit_sha = %s) order by created_at desc limit 1""",
        (pr_id, commit, commit))
    row = await cur.fetchone()
    if not row:
        return None
    eid, state, summary, app = row
    figures = summary or {}
    if state == "running":
        figures = {**figures, **(await exploration_figures(conn, str(eid)))}
    problems = await _rows(conn, """select title, path, severity from map_problems
                                    where exploration_id = %s order by
                                    array_position(array['high','medium','low'], severity)
                                    limit 3""", (eid,))
    return {"state": state, "screens": figures.get("screens") or 0,
            "newScreens": figures.get("newScreens") or [],
            "problems": figures.get("problems") or 0, "top": problems, "app": app}


# ---------------------------------------------------------------- the Confluence page

PAGE_SCREENS = 16
SEVERITY_COLOR = {"high": "red", "medium": "yellow", "low": "neutral"}


async def page_pictures(cf, installation_id: str, app: str, page_id: str, paths: list[str],
                        known: dict) -> dict:
    """A picture of each screen as an attachment of the page: path -> {image, fileId,
    collection, width, height}. A picture already uploaded is not uploaded again."""
    import asyncio
    import io
    async with db.pool.connection() as conn:
        caps = await _rows(conn, """
            select distinct on (path) path, image_path, width, height from screen_captures
            where installation_id = %s and app = %s and path = any(%s)
            order by path, (platform = 'web' and device = 'desktop') desc, created_at desc""",
                           (installation_id, app, paths))
    out: dict = {}

    async def one(c: dict) -> None:
        old = known.get(c["path"]) or {}
        if old.get("image") == c["image_path"] and old.get("fileId"):
            out[c["path"]] = old
            return
        try:
            raw = await asyncio.to_thread(
                lambda: launcher.bucket().blob(c["image_path"]).download_as_bytes())
            from PIL import Image
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            if img.width > 1200:
                img = img.resize((1200, round(img.height * 1200 / img.width)))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=84)
            slug = re.sub(r"[^a-z0-9]+", "-", c["path"].lower()).strip("-") or "home"
            got = await cf.put_attachment(page_id, f"screen-{slug}.jpg", buf.getvalue(),
                                          "image/jpeg")
            if got.get("fileId"):
                out[c["path"]] = {"image": c["image_path"], "fileId": got["fileId"],
                                  "collection": got["collection"], "width": img.width,
                                  "height": img.height}
        except Exception as err:  # noqa: BLE001  (the page goes out without this picture)
            log.info("picture of %s for the page: %s", c["path"], err)
    await asyncio.gather(*(one(c) for c in caps))
    return out


def page_sections(data: dict, pictures: dict, problems: list[dict]) -> list[dict]:
    """The app map's own part of the page: each screen with its picture and what is known
    about it, and the open problems explorers found."""
    from .report_pages import h, p, status_lozenge, t, table
    out: list[dict] = []
    screens = [s for s in data["screens"] if s["path"] in pictures]
    screens.sort(key=lambda s: (s["state"] != "visited", s["path"]))
    if screens:
        out += [h("Screens"), p(t("Each screen as TestNinja last saw it, with what the tests cover "
                                  "and what explorers found there."))]
        for s in screens[:PAGE_SCREENS]:
            pic = pictures[s["path"]]
            name = s.get("title") or s["path"]
            out.append(h(name if name == s["path"] else f"{name}  ({s['path']})", 3))
            facts = []
            if s["state"] == "visited":
                facts.append(f"{s['pct']}% of its interactions tested" if s.get("pct") is not None
                             else "Reached by tests")
                facts.append(f"reached by {len(s.get('tests') or [])} test"
                             f"{'s' if len(s.get('tests') or []) != 1 else ''}")
            else:
                facts.append("No test opens it" + (", found by explorers" if s.get("explored")
                                                    else ""))
            n = sum((s.get("problems") or {}).values())
            if n:
                facts.append(f"{n} open problem{'s' if n != 1 else ''}")
            if s.get("design"):
                d = s["design"]
                facts.append(f"design: {d['differences']} difference{'s' if d['differences'] != 1 else ''}"
                             if d.get("differences") else "matches its design")
            if s.get("compare") and s["compare"].get("differences"):
                facts.append(f"{s['compare']['differences']} differences across platforms")
            out.append(p(t(", ".join(facts)[:1].upper() + ", ".join(facts)[1:] + ".")))
            out.append({"type": "mediaSingle", "attrs": {"layout": "center", "width": 70},
                        "content": [{"type": "media", "attrs": {
                            "type": "file", "id": pic["fileId"], "collection": pic["collection"],
                            "width": pic.get("width"), "height": pic.get("height")}}]})
    if problems:
        out += [h("Open problems"),
                p(t("What TestNinja's explorers ran into, most serious first. File them as bugs "
                    "from the app map in Jira.")),
                table(["Severity", "Problem", "Screen", "Seen"],
                      [[[status_lozenge(x["severity"].capitalize(),
                                        SEVERITY_COLOR.get(x["severity"], "neutral"))],
                        [t(x["title"][:150])] + ([t(f"  Filed as {x['bug_key']}")]
                                                 if x.get("bug_key") else []),
                        [t(x["path"], "code")], [t(f"{x['seen']}×")]]
                       for x in problems[:30]], [110, 360, 180, 70])]
    return out


async def open_problems(installation_id: str, app: str) -> list[dict]:
    async with db.pool.connection() as conn:
        return await _rows(conn, """select title, path, severity, seen, bug_key, kind
                                    from map_problems where installation_id = %s and app = %s
                                    and state in ('open', 'filed')
                                    order by array_position(array['high','medium','low'], severity),
                                             last_seen_at desc limit 30""",
                           (installation_id, app))
