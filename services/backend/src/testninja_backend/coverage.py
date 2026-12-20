"""The coverage map: where the team's tests go in the app, and where they never go.

Every run's tester reads each page as a list of controls and notes what each action did to them
(the runner's coverage.py). After the run the pages are merged per screen of the app (the
address's path, ids as :id) and kept: the screen and its controls in `app_screens`, what this run
did there in `screen_visits`. Exploring for a suite adds screens and controls but no use: what an
explorer clicks is not tested.

The map is worked out on demand for a period. A control is covered when the tests did everything
a person can do with it: a button or link clicked; a field filled in and also sent empty; a box
turned on and off; two different values picked in a dropdown. Partly covered when they did some
of it. A screen's figure is the share of its interactions the tests did; the app's figure counts
only the screens tests reached, so it is an upper bound ("up to"). Screens a tested screen links
to that no test opened are gaps too. Gaps are ranked: key actions (save, delete, pay), form
fields, screens bugs were filed from, screens that failed checks or that pull requests changed.

An app is the repository a pull request's preview belongs to, or the site's host otherwise.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, forge_tokens

log = logging.getLogger("testninja.coverage")
PAGE_SCREENS = 16       # screens with a picture on the app map's Confluence page
router = APIRouter()

# A path segment that is an id, not a screen: numbers, UUIDs, long hex, long tokens with digits.
ID_SEGMENT = re.compile(r"^(\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
                        r"|[0-9a-f]{12,}|(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{16,}"
                        r"|\[[^\]]+\]|\{[^}]+\}|:[A-Za-z_]\w*)$", re.I)
NOT_A_SCREEN = re.compile(r"\.(pdf|png|jpe?g|gif|svg|zip|csv|xml|json|txt|ico|webp|mp4|css|js)$"
                          r"|(^|/)(log-?out|sign-?out)(/|$)", re.I)
KEY_ACTION = re.compile(r"\b(save|delete|remove|pay|checkout|check out|place order|buy|order|"
                        r"submit|create|add|sign ?in|log ?in|sign ?up|register|send|confirm|"
                        r"archive|publish|upload|transfer|cancel|approve|reject|invite|book|"
                        r"subscribe|reset|update|edit)\b", re.I)
MEASURED = ("action", "field", "toggle", "choice", "slider")
# Controls the hosting adds to previews, and a dropdown's open popup (Firefox shows it as an
# unnamed list): not the app's own controls.
INJECTED = re.compile(r"^(vercel toolbar|open vercel toolbar|netlify drawer|open next\.js dev tools|"
                      r"open tanstack query devtools|react query devtools|toggle devtools)$", re.I)


def ignored(key: str, c: dict) -> bool:
    name = (c.get("name") or "").strip()
    return bool(INJECTED.match(name)) or (c.get("role") == "listbox" and name in ("", "listbox"))
KIND_WORD = {"action": "Button", "field": "Field", "toggle": "Switch", "choice": "Dropdown",
             "slider": "Slider", "upload": "File upload", "external": "Link to another site"}
ROLE_WORD = {"button": "Button", "link": "Link", "menuitem": "Menu item", "tab": "Tab",
             "treeitem": "Tree item", "radio": "Option", "menuitemradio": "Menu option",
             "textbox": "Text field", "searchbox": "Search field", "spinbutton": "Number field",
             "checkbox": "Checkbox", "switch": "Switch", "menuitemcheckbox": "Menu checkbox",
             "combobox": "Dropdown", "listbox": "List", "slider": "Slider"}
MAX_CONTROLS = 250
KEEP_DAYS = 180


# ---------------------------------------------------------------- screens and apps

def _segments(path: str) -> list[str]:
    return [":id" if ID_SEGMENT.match(s) else s for s in path.split("/") if s]


def screen_path(url: str | None) -> str | None:
    """A screen of the app: the address's path with ids as :id; hash routes (#/settings) kept."""
    if not url:
        return None
    if url.startswith("/") or url.startswith("#"):
        url = "https://x" + (url if url.startswith("/") else "/" + url)
    try:
        u = urlparse(url)
    except ValueError:
        return None
    if u.scheme not in ("http", "https"):
        return None
    out = "/" + "/".join(_segments(u.path or "/"))
    frag = u.fragment.lstrip("!") if u.fragment.startswith(("/", "!/")) else ""
    if frag:
        out = (out if out != "/" else "") + "#/" + "/".join(_segments(frag))
    if NOT_A_SCREEN.search(out):
        return None
    return out[:300]


def area_of(path: str) -> str:
    """The area a screen belongs to: its first path segment ("" for the home page)."""
    first = (path.split("#")[-1] if "#" in path else path).strip("/").split("/")[0]
    return "" if first in ("", ":id") else first


def area_label(area: str) -> str:
    return "Home" if not area else re.sub(r"[-_]+", " ", area).strip().capitalize()


def app_label(app: str) -> tuple[str, str]:
    """("ninja-tasks", "bitbucket") from "bitbucket:workspace/ninja-tasks"."""
    kind, _, rest = app.partition(":")
    if kind in ("bitbucket", "github"):
        return rest.split("/")[-1], kind
    return rest or app, "web"


async def resolve_app(conn, installation_id: str, run: dict) -> str:
    """The app a run tested: its pull request's repository; else the repository whose previews
    use this address; else the one repository the work item's project tests; else the host."""
    from .previews import host_of
    if run.get("repository"):
        return f"{run.get('host') or 'web'}:{run['repository'].lower()}"
    if run.get("baseline_of"):
        # A check of the target branch belongs to the app its pull request's run tested.
        row = await (await conn.execute("""select app, repository, host, preview_url, issue_key,
                                                  suite_id from runs where id = %s""",
                                        (run["baseline_of"],))).fetchone()
        if row and row[0]:
            return row[0]
        if row and row[1]:
            return f"{row[2] or 'web'}:{row[1].lower()}"
    host = host_of(run.get("preview_url")) or "unknown"
    row = await (await conn.execute(
        """select host, lower(repo_full_name) from deployments
           where jira_installation = %s and repo_full_name is not null
             and (url like %s or url like %s)
           order by reported_at desc limit 1""",
        (installation_id, f"https://{host}/%", f"https://{host}"))).fetchone()
    if row:
        return f"{row[0]}:{row[1]}"
    project = None
    key = run.get("issue_key") or ""
    if re.match(r"^[A-Z][A-Z0-9]+-\d+$", key):
        project = key.split("-")[0]
    elif run.get("suite_id"):
        found = await (await conn.execute("select project_key from test_suites where id = %s",
                                          (run["suite_id"],))).fetchone()
        project = found[0] if found else None
    if project:
        rows = await (await conn.execute(
            """select distinct host, lower(repository) from runs
               where installation_id = %s and repository is not null and issue_key like %s
               limit 2""", (installation_id, f"{project}-%"))).fetchall()
        if len(rows) == 1:
            return f"{rows[0][0]}:{rows[0][1]}"
    return f"web:{host}"


# ---------------------------------------------------------------- after a run

def merge_controls(old: dict, new: dict, today: str) -> tuple[dict, dict]:
    """A screen's controls with this run's added. Controls repeated per row ("Delete …") take in
    the single ones ("Delete Buy milk") seen when the list was short. Returns the controls and
    the keys that were folded into a row control."""
    out = {k: dict(v) for k, v in (old or {}).items()}
    for k, c in (new or {}).items():
        prev = out.get(k, {})
        out[k] = {**prev, **{x: c[x] for x in ("role", "name", "kind", "row") if x in c},
                  "first": prev.get("first", today), "seen": today}
    rows = [k[:-1] for k, c in out.items() if c.get("row") and k.endswith("…")]
    folded = {}
    for k in list(out):
        if out[k].get("row"):
            continue
        for prefix in rows:
            if k.startswith(prefix) and k != prefix + "…":
                folded[k] = prefix + "…"
                out[prefix + "…"]["first"] = min(out[prefix + "…"].get("first", today),
                                                  out[k].get("first", today))
                del out[k]
                break
    if len(out) > MAX_CONTROLS:
        keep = sorted(out, key=lambda k: out[k].get("seen", ""), reverse=True)[:MAX_CONTROLS]
        out = {k: out[k] for k in keep}
    return out, folded


def merge_pages(pages: list[dict], host: str | None) -> dict[str, dict]:
    """The run's pages (per address and browser) merged per screen of the app."""
    from .previews import host_of
    screens: dict[str, dict] = {}
    walls: set[str] = set()           # screens named only after a sign-in form so far
    for page in pages or []:
        if not isinstance(page, dict) or host_of(page.get("url")) != host:
            continue
        path = screen_path(page.get("url"))
        if not path:
            continue
        s = screens.setdefault(path, {"url": page["url"], "title": None, "controls": {},
                                      "used": {}, "links": [], "reached": set(),
                                      "checks": set(), "browsers": set(), "entered": {}})
        # A screen's name: the first heading seen there, unless that was a sign-in form shown
        # before the screen itself (the runner marks those).
        heading = page.get("heading") or None
        if heading and (not s["title"] or (path in walls and not page.get("wall"))):
            s["title"] = heading
            walls.discard(path)
            if page.get("wall"):
                walls.add(path)
        for k, c in (page.get("controls") or {}).items():
            if isinstance(c, dict) and k not in s["controls"] and not ignored(k, c):
                s["controls"][str(k)[:200]] = {x: c.get(x) for x in ("role", "name", "kind", "row")
                                              if c.get(x) is not None}
        for k, u in (page.get("used") or {}).items():
            mine = s["used"].setdefault(str(k)[:200], {"i": [], "p": []})
            for x in (u or {}).get("i") or []:
                if x not in mine["i"]:
                    mine["i"].append(str(x)[:80])
            for x in (u or {}).get("p") or []:
                if isinstance(x, int) and x not in mine["p"]:
                    mine["p"].append(x)
        for link in page.get("links") or []:
            if host_of(link) == host:
                lp = screen_path(link)
                if lp and lp != path and lp not in s["links"] and len(s["links"]) < 100:
                    s["links"].append(lp)
        # How the tester got here: the screen it came from and the control it used.
        for e in page.get("entered") or []:
            if not isinstance(e, dict) or host_of(e.get("from")) != host:
                continue
            fp = screen_path(e.get("from"))
            if fp and fp != path:
                via = " ".join(str(e.get("via") or "").split())[:80]
                mine = s["entered"].setdefault(fp, {})
                mine[via] = mine.get(via, 0) + 1
        s["reached"] |= {x for x in page.get("reached") or [] if isinstance(x, int)}
        s["checks"] |= {x for x in page.get("checks") or [] if isinstance(x, int)}
        if page.get("browser"):
            s["browsers"].add(str(page["browser"])[:20])
    return screens


async def save_run_pages(conn, run_id: str, pages: list[dict]) -> None:
    """Keep what a finished run saw and did, per screen of its app."""
    from .previews import host_of
    cur = await conn.execute(
        """select installation_id, preview_url, repository, host, issue_key, purpose, suite_id,
                  baseline_of, app
           from runs where id = %s""", (run_id,))
    row = await cur.fetchone()
    if not row or row[5] == "login_check" or not pages:
        return
    run = dict(zip([c.name for c in cur.description], row))
    installation = run["installation_id"]
    # An explorer belongs to the app its exploration maps; anything else is worked out.
    app = run.get("app") if run["purpose"] == "map" and run.get("app") else \
        await resolve_app(conn, installation, run)
    await conn.execute("update runs set app = %s where id = %s", (app, run_id))
    screens = merge_pages(pages, host_of(run["preview_url"]))
    today = date.today().isoformat()
    explore = run["purpose"] in ("explore", "map")
    for path, s in list(screens.items())[:80]:
        old = await (await conn.execute(
            """select controls, links, title from app_screens
               where installation_id = %s and app = %s and path = %s for update""",
            (installation, app, path))).fetchone()
        controls, folded = merge_controls(old[0] if old else {}, s["controls"], today)
        links = list(dict.fromkeys([*(old[1] if old else []), *s["links"]]))[:150]
        # An explorer names screens as it captures them; its page log only fills a gap.
        await conn.execute(
            f"""insert into app_screens (installation_id, app, path, title, example_url, controls,
                                        links, found_by)
               values (%s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (installation_id, app, path) do update
                 set title = {"coalesce(app_screens.title, excluded.title)"
                              if run["purpose"] == "map" else
                              "coalesce(excluded.title, app_screens.title)"},
                     example_url = excluded.example_url, controls = excluded.controls,
                     links = excluded.links, last_seen_at = now(),
                     found_by = case when excluded.found_by = 'test' then 'test'
                                     else app_screens.found_by end""",
            (installation, app, path, s["title"], s["url"][:500], json.dumps(controls),
             json.dumps(links), "explore" if explore else "test"))
        if run["purpose"] == "map":
            continue                # explorers report their moves as they make them
        if s["entered"]:
            from .appmap import add_move
            for from_path, vias in list(s["entered"].items())[:20]:
                for via in list(vias)[:3] or [""]:
                    await add_move(conn, installation, app, from_path, path, via,
                                   explore=explore)
        if explore:
            continue
        used: dict = {}
        for k, u in s["used"].items():
            k = folded.get(k, k)
            mine = used.setdefault(k, {"i": [], "p": []})
            mine["i"] = list(dict.fromkeys(mine["i"] + u["i"]))
            mine["p"] = list(dict.fromkeys(mine["p"] + u["p"]))
        await conn.execute(
            """insert into screen_visits (run_id, installation_id, app, path, used, reached,
                                          checks, browsers)
               values (%s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (run_id, path) do update
                 set used = excluded.used, reached = excluded.reached,
                     checks = excluded.checks, browsers = excluded.browsers""",
            (run_id, installation, app, path, json.dumps(used), sorted(s["reached"]),
             sorted(s["checks"]), sorted(s["browsers"])))


# ---------------------------------------------------------------- the rules

def judge(kind: str, did: set[str], role: str | None = None) -> dict:
    """What a control needs to be covered, what the tests did, and what is missing (in words)."""
    picks = sorted(x[5:] for x in did if x.startswith("pick:"))
    if kind == "field" and role == "searchbox":
        # A search box is not part of a form: typing a search is all there is to it.
        done, need = (["Searched"] if "filled" in did else []), 1
        missing = [] if done else ["Never searched"]
    elif kind == "action":
        done, need = (["Clicked"] if "click" in did else []), 1
        missing = [] if done else ["Never clicked"]
    elif kind == "field":
        done = (["Filled in"] if "filled" in did else []) + (["Sent empty"] if "empty" in did else [])
        need = 2
        missing = ([] if "filled" in did else ["Never filled in"]) + \
                  ([] if "empty" in did else ["Never sent empty"])
    elif kind == "toggle":
        done = (["Turned on"] if "on" in did else []) + (["Turned off"] if "off" in did else [])
        need = 2
        missing = ([] if "on" in did else ["Never turned on"]) + \
                  ([] if "off" in did else ["Never turned off"])
    elif kind == "choice":
        done = [f"Picked “{x}”" for x in picks[:3]]
        need = 2
        missing = ["No value picked"] if not picks else (
            [f"Only “{picks[0]}” picked"] if len(picks) == 1 else [])
    elif kind == "slider":
        done, need = (["Moved"] if "change" in did else []), 1
        missing = [] if done else ["Never moved"]
    else:
        return {"measured": False, "done": 0, "need": 0, "did": [], "missing": [],
                "state": "not_measured"}
    got = min(len(picks), 2) if kind == "choice" else len(done)
    state = "covered" if got >= need else "partial" if got else "none"
    return {"measured": True, "done": got, "need": need, "did": done, "missing": missing,
            "state": state}


def pct(done: int, need: int) -> int | None:
    return round(100 * done / need) if need else None


def gap_score(control: dict, state: str, screen: dict) -> tuple[int, list[str]]:
    """How much a missing interaction matters; the reasons, in words."""
    why: list[str] = []
    kind, name = control.get("kind"), control.get("name") or ""
    score = {"field": 4, "toggle": 3, "choice": 3, "slider": 2}.get(kind, 2)
    if kind == "field" and control.get("role") == "searchbox":
        score = 2
    elif kind == "field":
        why.append("Form field")
    if kind == "action" and control.get("role") == "button" and KEY_ACTION.search(name):
        score += 4
        why.append("Key action")
    elif kind == "action" and control.get("role") in ("link", "tab", "menuitem"):
        score -= 1
    if state == "partial":
        score -= 1
        why.append("Partly covered")
    return score + screen_risk(screen, why), why


def screen_risk(screen: dict, why: list[str]) -> int:
    extra = 0
    if screen.get("bugs"):
        extra += min(4, 2 * len(screen["bugs"]))
        why.append(f"{len(screen['bugs'])} bug{'s' if len(screen['bugs']) != 1 else ''} filed "
                   "from this screen")
    if screen.get("failed"):
        extra += 2
        why.append("Checks failed here")
    if screen.get("changes"):
        extra += 2
        why.append(f"Changed by {screen['changes']} pull request"
                   f"{'s' if screen['changes'] != 1 else ''}")
    return extra


# ---------------------------------------------------------------- the map

def compute(screens: list[dict], visits: list[dict], since: datetime, *,
            prev_visits: list[dict] | None = None, prev_since: datetime | None = None,
            tests: dict | None = None,
            bugs: dict | None = None, failed: dict | None = None,
            changes: dict | None = None) -> dict:
    """The map from the app's screens and the period's visits (pure: everything comes in).

    screens: app_screens rows; visits: screen_visits rows of this period, each with its run's
    `test_ids` {position: test id}; tests: test id -> details; bugs/failed/changes: per path."""
    tests = tests or {}
    cutoff = since.date().isoformat()
    by_path = {s["path"]: s for s in screens}
    seen: dict[str, dict] = {}
    for v in visits:
        s = seen.setdefault(v["path"], {"used": {}, "tests": set(), "checked": set(), "runs": set(),
                                        "last": None, "browsers": set()})
        ids = v.get("test_ids") or {}
        s["runs"].add(str(v["run_id"]))
        s["browsers"] |= set(v.get("browsers") or [])
        s["last"] = max(filter(None, [s["last"], v["created_at"]]), default=None)
        s["tests"] |= {ids[p] for p in v.get("reached") or [] if p in ids}
        s["checked"] |= {ids[p] for p in v.get("checks") or [] if p in ids}
        for k, u in (v.get("used") or {}).items():
            mine = s["used"].setdefault(k, {"i": set(), "by": set()})
            mine["i"] |= set(u.get("i") or [])
            mine["by"] |= {ids[p] for p in u.get("p") or [] if p in ids}

    out_screens: list[dict] = []
    gaps: list[dict] = []
    total_done = total_need = 0

    # Controls on most screens (the header, the footer) are one control of the app, used when
    # any test uses them anywhere: measured once, not on every screen.
    present: dict[str, int] = {}
    for path in seen:
        for key, c in ((by_path.get(path) or {}).get("controls") or {}).items():
            if (c.get("seen") or "") >= cutoff and not ignored(key, c):
                present[key] = present.get(key, 0) + 1
    shared_keys = {k for k, n in present.items() if n >= 3 and n >= 0.6 * len(seen)}
    shared = []
    for key in sorted(shared_keys):
        c = next(r["controls"][key] for p in seen if key in ((r := by_path.get(p) or {})
                                                            .get("controls") or {}))
        did = set().union(*(s["used"].get(key, {}).get("i", set()) for s in seen.values()))
        by = set().union(*(s["used"].get(key, {}).get("by", set()) for s in seen.values()))
        j = judge(c.get("kind"), did, c.get("role"))
        total_done += j["done"]
        total_need += j["need"]
        shared.append({"key": key, "role": c.get("role"), "name": c.get("name") or c.get("role"),
                       "kind": c.get("kind"), "state": j["state"], "done": j["done"],
                       "need": j["need"], "did": j["did"], "missing": j["missing"],
                       "usedBy": sorted(by), "screens": present[key]})
        if j["state"] in ("none", "partial"):
            score, why = gap_score(c, j["state"], {})
            gaps.append({"id": f"*::{key}", "type": "control", "path": "*", "key": key,
                         "name": c.get("name") or c.get("role"), "role": c.get("role"),
                         "kind": c.get("kind"), "state": j["state"], "missing": j["missing"],
                         "score": score, "reasons": ["On every screen", *why], "tests": 0})

    for path, s in seen.items():
        row = by_path.get(path) or {"path": path, "controls": {}, "title": None, "links": []}
        info = {"bugs": (bugs or {}).get(path) or [], "failed": (failed or {}).get(path) or 0,
                "changes": (changes or {}).get(path) or 0}
        controls = []
        done = need = 0
        counts = {"covered": 0, "partial": 0, "none": 0, "not_measured": 0}
        for key, c in (row.get("controls") or {}).items():
            used = s["used"].get(key)
            if key in shared_keys or ignored(key, c):
                continue                        # measured once for the app, or not the app's
            if (c.get("seen") or "") < cutoff and not used:
                continue                        # gone from the app since
            j = judge(c.get("kind"), (used or {}).get("i") or set(), c.get("role"))
            counts[j["state"]] += 1
            done += j["done"]
            need += j["need"]
            item = {"key": key, "role": c.get("role"), "name": c.get("name") or c.get("role"),
                    "kind": c.get("kind"), "state": j["state"], "done": j["done"],
                    "need": j["need"], "did": j["did"], "missing": j["missing"],
                    "usedBy": sorted((used or {}).get("by") or []), "row": bool(c.get("row"))}
            controls.append(item)
            if j["state"] in ("none", "partial"):
                score, why = gap_score(c, j["state"], info)
                gaps.append({"id": f"{path}::{key}", "type": "control", "path": path,
                             "key": key, "name": item["name"], "role": item["role"],
                             "kind": item["kind"], "state": j["state"],
                             "missing": j["missing"], "score": score, "reasons": why,
                             "tests": len(s["tests"])})
        order = {"none": 0, "partial": 1, "covered": 2, "not_measured": 3}
        controls.sort(key=lambda c: (order[c["state"]], c["name"].lower()))
        total_done += done
        total_need += need
        out_screens.append({
            "path": path, "title": row.get("title"), "url": row.get("example_url"),
            "state": "visited", "area": area_of(path), "pct": pct(done, need), "done": done,
            "need": need, "counts": counts, "controls": controls,
            "tests": sorted(s["tests"]), "checked": sorted(s["checked"]),
            "runs": len(s["runs"]), "browsers": sorted(s["browsers"]),
            "lastVisitedAt": s["last"].isoformat() if s["last"] else None,
            "bugs": info["bugs"], "failed": info["failed"], "changes": info["changes"],
            "shared": sum(1 for k in (row.get("controls") or {}) if k in shared_keys)})

    # Screens no test opened: ones the app is known to have (found earlier or by exploring),
    # and ones a tested screen links to. Each hangs under the first tested screen linking to it.
    visited = set(seen)
    parents: dict[str, list[str]] = {}
    for path in sorted(visited):
        for link in (by_path.get(path) or {}).get("links") or []:
            if link not in visited:
                parents.setdefault(link, []).append(path)
    unvisited = set(parents) | {p for p, r in by_path.items() if p not in visited
                                and (r.get("last_seen_at") is None
                                     or r["last_seen_at"] >= since - timedelta(days=KEEP_DAYS))}
    for path in sorted(unvisited):
        if NOT_A_SCREEN.search(path):
            continue
        row = by_path.get(path) or {}
        info = {"bugs": (bugs or {}).get(path) or [], "changes": (changes or {}).get(path) or 0}
        from_ = parents.get(path) or []
        measured = [c for k, c in (row.get("controls") or {}).items()
                    if c.get("kind") in MEASURED and not ignored(k, c)]
        out_screens.append({
            "path": path, "title": row.get("title"), "url": row.get("example_url"),
            "state": "unvisited", "area": area_of(path), "pct": None, "done": 0,
            "need": sum(judge(c["kind"], set(), c.get("role"))["need"] for c in measured),
            "controls": [],
            "known": bool(row), "foundBy": row.get("found_by"), "parent": from_[0] if from_ else None,
            "linkedFrom": from_[:6], "controlCount": len(measured), "tests": [], "checked": [],
            "runs": 0, "bugs": info["bugs"], "changes": info["changes"],
            "lastVisitedAt": row["last_seen_at"].isoformat()
            if row.get("last_seen_at") and row.get("found_by") == "test" else None})
        why = []
        score = 5 + (1 if len(from_) >= 3 else 0) + (1 if len(measured) >= 5 else 0)
        if from_:
            why.append(f"Linked from {len(from_)} tested screen{'s' if len(from_) != 1 else ''}")
        elif row.get("found_by") == "explore":
            why.append("Found by exploring")
        else:
            why.append("No test opened it in this period")
        score += screen_risk(info, why)
        gaps.append({"id": path, "type": "screen", "path": path, "name": row.get("title") or path,
                     "state": "unvisited", "missing": ["No test opened this screen"],
                     "score": score, "reasons": why, "tests": 0})
    gaps.sort(key=lambda g: (-g["score"], g["path"], g["name"].lower()))
    for g in gaps:
        g["high"] = g["score"] >= 8

    # Areas: screens grouped by their first path segment, when an area has more than one.
    areas: dict[str, list[dict]] = {}
    for s in out_screens:
        areas.setdefault(s["area"], []).append(s)
    area_list = []
    for a, items in sorted(areas.items(), key=lambda kv: (kv[0] != "", kv[0])):
        d = sum(x["done"] for x in items if x["state"] == "visited")
        n = sum(x["need"] for x in items if x["state"] == "visited")
        area_list.append({"id": a or "home", "label": area_label(a), "pct": pct(d, n),
                          "screens": [x["path"] for x in items],
                          "visited": sum(1 for x in items if x["state"] == "visited")})
    for s in out_screens:
        s["area"] = s["area"] or "home"
        if len(areas.get("" if s["area"] == "home" else s["area"], [])) < 2:
            s["area"] = None                     # hangs straight under the app

    prev = compute_pct(screens, prev_visits or [], prev_since or since) \
        if prev_visits is not None else None
    unchecked = [s["path"] for s in out_screens if s["state"] == "visited" and not s["checked"]]
    run_ids = {str(v["run_id"]) for v in visits}
    last = max((v["created_at"] for v in visits), default=None)
    return {
        "summary": {
            "pct": pct(total_done, total_need), "previous": prev, "done": total_done,
            "need": total_need, "reached": len(visited),
            "known": len(visited) + len([s for s in out_screens if s["state"] == "unvisited"]),
            "gaps": len(gaps), "high": sum(1 for g in gaps if g["high"]),
            "unchecked": len(unchecked), "runs": len(run_ids),
            "tests": len({t for s in seen.values() for t in s["tests"]}),
            "lastRunAt": last.isoformat() if last else None},
        "areas": area_list, "screens": out_screens, "gaps": gaps[:200],
        "shared": sorted(shared, key=lambda c: ({"none": 0, "partial": 1, "covered": 2,
                                                 "not_measured": 3}[c["state"]], c["name"].lower())),
        "tests": {k: v for k, v in tests.items()
                  if any(k in s["tests"] or any(k in c["usedBy"] for c in s["controls"])
                         for s in out_screens) or any(k in c["usedBy"] for c in shared)}}


def compute_pct(screens: list[dict], visits: list[dict], since: datetime) -> int | None:
    """The app's figure alone (for the period before, and the quality report)."""
    if not visits:
        return None
    res = compute(screens, visits, since)
    return res["summary"]["pct"]


# ---------------------------------------------------------------- reading the database

async def _rows(conn, sql: str, args: tuple) -> list[dict]:
    cur = await conn.execute(sql, args)
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r)) for r in await cur.fetchall()]


def _project_clause(project: str | None) -> tuple[str, tuple]:
    if not project:
        return "", ()
    return (""" and (r.issue_key like %s or r.suite_id in
                     (select id from test_suites where project_key = %s))""",
            (f"{project}-%", project))


async def list_apps(conn, installation_id: str, project: str | None = None) -> list[dict]:
    """The apps the team's tests reached, then apps only explorers have mapped so far."""
    clause, args = _project_clause(project)
    rows = await _rows(conn, f"""
        select v.app, count(distinct v.path) as screens, max(v.created_at) as last
        from screen_visits v join runs r on r.id = v.run_id
        where v.installation_id = %s {clause}
        group by v.app order by max(v.created_at) desc limit 20""", (installation_id, *args))
    known = {r["app"] for r in rows}
    mapped: dict[str, int] = {}
    if not project:
        listed = await _rows(conn, """
            select app, count(*) as screens, max(last_seen_at) as last from app_screens
            where installation_id = %s group by app order by max(last_seen_at) desc limit 20""",
            (installation_id,))
        mapped = {r["app"]: r["screens"] for r in listed}
        rows += [r for r in listed if r["app"] not in known]
    out = []
    for r in rows:
        label, host = app_label(r["app"])
        # Every screen on the map (tests and explorers); for one project, the ones its tests reach.
        screens = max(r["screens"], mapped.get(r["app"], 0))
        out.append({"id": r["app"], "label": label, "host": host,
                    "repo": r["app"].split(":", 1)[1] if host != "web" else None,
                    "screens": screens, "lastRunAt": r["last"].isoformat()})
    return out


async def _visits(conn, installation_id: str, app: str, start: datetime, end: datetime,
                  project: str | None, run_id: str | None = None) -> list[dict]:
    clause, args = _project_clause(project)
    one = " and v.run_id = %s" if run_id else ""
    return await _rows(conn, f"""
        select v.*, r.issue_key, r.suite_id, r.pull_request from screen_visits v
        join runs r on r.id = v.run_id
        where v.installation_id = %s and v.app = %s and v.created_at >= %s
          and v.created_at < %s {clause}{one}
        order by v.created_at""",
        (installation_id, app, start, end, *args, *((run_id,) if run_id else ())))


async def _tests(conn, visits: list[dict]) -> dict:
    """Each visit's criterion positions as test ids, and the tests' details: a suite test, or a
    work item's acceptance criterion (the same criterion over runs is one test)."""
    run_ids = list({str(v["run_id"]) for v in visits})
    if not run_ids:
        return {}
    rows = await _rows(conn, """
        select c.run_id, c.position, c.criterion, c.status, c.test_id, r.issue_key,
               r.created_at, t.title, t.group_name, s.name as suite_name, s.id as suite_id
        from criterion_results c join runs r on r.id = c.run_id
        left join suite_tests t on t.id = c.test_id
        left join test_suites s on s.id = t.suite_id
        where c.run_id = any(%s::uuid[]) order by r.created_at""", (run_ids,))
    tests: dict[str, dict] = {}
    pos: dict[tuple[str, int], str] = {}
    for r in rows:
        if r["test_id"]:
            tid = f"t:{r['test_id']}"
            entry = {"kind": "suite", "title": r["title"] or r["criterion"].split("\n")[0],
                     "suite": r["suite_name"], "suiteId": str(r["suite_id"]) if r["suite_id"]
                     else None, "group": r["group_name"]}
        else:
            text = (r["criterion"] or "").split("\n")[0]
            digest = hashlib.sha1(text.strip().lower().encode()).hexdigest()[:10]
            tid = f"c:{r['issue_key']}:{digest}"
            entry = {"kind": "criterion", "title": text[:300], "key": r["issue_key"]}
        pos[(str(r["run_id"]), r["position"])] = tid
        if r["status"] not in ("pending",):
            tests[tid] = {**entry, "status": r["status"], "runId": str(r["run_id"]),
                          "at": r["created_at"].isoformat()}
        else:
            tests.setdefault(tid, {**entry, "status": None, "runId": str(r["run_id"]),
                                   "at": r["created_at"].isoformat()})
    for v in visits:
        rid = str(v["run_id"])
        v["test_ids"] = {p: t for (r, p), t in pos.items() if r == rid}
    return tests


async def _risks(conn, installation_id: str, app: str, visits: list[dict], since: datetime
                 ) -> tuple[dict, dict, dict]:
    """Per screen: bugs filed from checks judged there, failed checks, and pull requests whose
    blast radius names it."""
    where: dict[tuple[str, int], str] = {}
    for v in visits:
        for p in v.get("checks") or []:
            where[(str(v["run_id"]), p)] = v["path"]
    bugs: dict[str, list[str]] = {}
    failed: dict[str, int] = {}
    run_ids = list({r for r, _ in where})
    if run_ids:
        for r in await _rows(conn, """select run_id, position, bug_key from bug_links
                                      where run_id = any(%s::uuid[])""", (run_ids,)):
            path = where.get((str(r["run_id"]), r["position"]))
            if path and r["bug_key"] not in bugs.setdefault(path, []):
                bugs[path].append(r["bug_key"])
        for r in await _rows(conn, """select run_id, position from criterion_results
                                      where run_id = any(%s::uuid[]) and status = 'failed'""",
                             (run_ids,)):
            path = where.get((str(r["run_id"]), r["position"]))
            if path:
                failed[path] = failed.get(path, 0) + 1
    changes: dict[str, int] = {}
    host, _, repo = app.partition(":")
    if host in ("bitbucket", "github"):
        for r in await _rows(conn, """
                select distinct on (m.pull_request_id) m.graph from impact_maps m
                join pull_requests p on p.id = m.pull_request_id
                where m.installation_id = %s and p.host = %s and lower(p.repo_full_name) = %s
                  and m.created_at >= %s
                order by m.pull_request_id, m.created_at desc""",
                (installation_id, host, repo, since)):
            for path in {p for p in area_pages(r["graph"])}:
                changes[path] = changes.get(path, 0) + 1
    return bugs, failed, changes


def area_pages(graph: dict | None) -> list[str]:
    """The screens a blast radius's areas name, as screen paths."""
    out = []
    for n in (graph or {}).get("nodes") or []:
        if n.get("kind") == "area":
            for p in n.get("pages") or []:
                sp = screen_path(p if str(p).startswith(("/", "#", "http")) else f"/{p}")
                if sp and sp not in out:
                    out.append(sp)
    return out


async def build_map(installation_id: str, app: str | None, days: int,
                    project: str | None = None) -> dict:
    now = datetime.now(UTC)
    since = now - timedelta(days=days)
    async with db.pool.connection() as conn:
        apps = await list_apps(conn, installation_id, project)
        if not app or app not in {a["id"] for a in apps}:
            app = apps[0]["id"] if apps else None
        if not app:
            return {"apps": [], "app": None, "period": {"days": days}, "summary": None,
                    "areas": [], "screens": [], "gaps": [], "tests": {}}
        screens = await _rows(conn, """select * from app_screens where installation_id = %s
                                       and app = %s""", (installation_id, app))
        visits = await _visits(conn, installation_id, app, since, now, project)
        prev = await _visits(conn, installation_id, app, since - timedelta(days=days), since,
                             project)
        tests = await _tests(conn, visits)
        bugs, failed, changes = await _risks(conn, installation_id, app, visits, since)
        page = await (await conn.execute(
            "select page_id from coverage_pages where installation_id = %s and app = %s",
            (installation_id, app))).fetchone()
        from .appmap import map_layers
        layers = await map_layers(conn, installation_id, app, [s["path"] for s in screens])
    data = compute(screens, visits, since, prev_visits=prev,
                   prev_since=since - timedelta(days=days), tests=tests, bugs=bugs,
                   failed=failed, changes=changes)
    # The map's other layers on each screen: its picture, platforms, open problems, its design
    # and how it compares across platforms.
    per = layers["perScreen"]
    by_path = {s["path"]: s for s in screens}
    for s in data["screens"]:
        s.update(per.get(s["path"]) or {})
        s["platform"] = (by_path.get(s["path"]) or {}).get("platform") or "web"
    shown = {s["path"] for s in data["screens"]}
    moves = [m for m in layers["moves"] if m["from"] in shown and m["to"] in shown]
    problems = {"high": 0, "medium": 0, "low": 0}
    for s in data["screens"]:
        for k, v in (s.get("problems") or {}).items():
            problems[k] = problems.get(k, 0) + v
    data["summary"]["problems"] = problems
    data["summary"]["explored"] = sum(1 for s in data["screens"] if s.get("explored"))
    info = next(a for a in apps if a["id"] == app)
    try:
        cover_state = await covering(installation_id, app)
    except Exception:  # noqa: BLE001  (before the table exists the map still loads)
        cover_state = {}
    for g in data["gaps"]:
        if g["id"] in cover_state:
            g["covering"] = cover_state[g["id"]]
    return {"apps": apps, "app": app, "appInfo": info,
            "period": {"days": days, "from": since.isoformat(), "to": now.isoformat()},
            "published": bool(page), "moves": moves, **data}


async def run_view(conn, run: dict) -> dict | None:
    """One run's share of the map, for its results: the screens it reached with what it covered
    there, and the screens its pull request's changes reach that it never opened."""
    run_id = str(run["id"])
    app = run.get("app")
    if not app:
        return None
    visits = await _rows(conn, """select v.*, null as issue_key from screen_visits v
                                  where v.run_id = %s""", (run_id,))
    if not visits:
        return None
    paths = [v["path"] for v in visits]
    screens = await _rows(conn, """select * from app_screens where installation_id = %s
                                   and app = %s and path = any(%s)""",
                          (run["installation_id"], app, paths))
    since = (run.get("created_at") or datetime.now(UTC)) - timedelta(days=1)
    tests = await _tests(conn, visits)
    data = compute(screens, visits, since, tests=tests)
    reached = [{"path": s["path"], "title": s["title"], "pct": s["pct"], "done": s["done"],
                "need": s["need"], "checks": len(s["checked"]), "counts": s["counts"],
                "missing": [{"name": c["name"], "role": c["role"], "missing": c["missing"]}
                            for c in s["controls"] if c["state"] in ("none", "partial")][:6]}
               for s in data["screens"] if s["state"] == "visited"]
    reached.sort(key=lambda s: (-(s["checks"]), s["path"]))
    not_reached = []
    if run.get("impact_id"):
        row = await (await conn.execute("select graph from impact_maps where id = %s",
                                        (run["impact_id"],))).fetchone()
        graph = row[0] if row else {}
        titles = {r["path"]: r["title"] for r in await _rows(
            conn, "select path, title from app_screens where installation_id = %s and app = %s",
            (run["installation_id"], app))}
        for n in (graph or {}).get("nodes") or []:
            if n.get("kind") != "area":
                continue
            for p in area_pages({"nodes": [n]}):
                if p not in paths and p not in {x["path"] for x in not_reached}:
                    not_reached.append({"path": p, "title": titles.get(p), "area": n["label"]})
    label, host = app_label(app)
    from .suites import hub_url
    site = await (await conn.execute("select site_url from installations where installation_id = %s",
                                     (run["installation_id"],))).fetchone()
    hub = hub_url(site[0] if site else None)
    return {"app": app, "appLabel": label, "host": host, "pct": data["summary"]["pct"],
            "done": data["summary"]["done"], "need": data["summary"]["need"],
            "screens": reached, "notReached": not_reached[:8],
            "mapUrl": f"{hub}/coverage" if hub else None}


async def run_summary(conn, run_id: str) -> dict | None:
    """The same, for the pull request comment."""
    cur = await conn.execute("select * from runs where id = %s", (run_id,))
    row = await cur.fetchone()
    if not row:
        return None
    return await run_view(conn, dict(zip([c.name for c in cur.description], row)))


async def known_screens(conn, installation_id: str, app: str, limit: int = 60) -> list[dict]:
    """The app's screens, most tested first, for the blast radius prompt."""
    return await _rows(conn, """
        select s.path, s.title from app_screens s
        left join lateral (select count(*) as n from screen_visits v
                           where v.installation_id = s.installation_id and v.app = s.app
                             and v.path = s.path) c on true
        where s.installation_id = %s and s.app = %s
        order by c.n desc, s.path limit %s""", (installation_id, app, limit))


async def overall(installation_id: str, project: str | None, start: datetime,
                  end: datetime) -> dict:
    """Every app's interactions tested (weighted) and screens reached, for the quality report."""
    async with db.pool.connection() as conn:
        apps = await list_apps(conn, installation_id, project)
        done = need = reached = known = 0
        for a in apps[:6]:
            screens = await _rows(conn, """select * from app_screens where installation_id = %s
                                           and app = %s""", (installation_id, a["id"]))
            visits = await _visits(conn, installation_id, a["id"], start, end, project)
            if visits:
                s = compute(screens, visits, start)["summary"]
                done, need = done + s["done"], need + s["need"]
                reached, known = reached + s["reached"], known + s["known"]
    return {"pct": pct(done, need), "reached": reached, "known": known}


# ---------------------------------------------------------------- acting on gaps

def gap_lines(data: dict, ids: list[str]) -> list[dict]:
    """The chosen gaps, grouped by screen, in words."""
    by_id = {g["id"]: g for g in data["gaps"]}
    screens = {s["path"]: s for s in data["screens"]}
    out: dict[str, dict] = {}
    for gid in ids:
        g = by_id.get(gid)
        if not g:
            continue
        s = screens.get(g["path"]) or ({"title": "on every screen"} if g["path"] == "*" else {})
        entry = out.setdefault(g["path"], {"path": g["path"], "title": s.get("title"),
                                           "url": s.get("url"), "items": [],
                                           "linkedFrom": s.get("linkedFrom") or []})
        if g["type"] == "screen":
            entry["items"].append("No test opens this screen"
                                  + (f" (linked from {', '.join(entry['linkedFrom'][:3])})"
                                     if entry["linkedFrom"] else ""))
        else:
            what = ROLE_WORD.get(g.get("role") or "", KIND_WORD.get(g.get("kind"), "Control"))
            entry["items"].append(f"{what} “{control_name(g['name'])}”: {sentence(g['missing'])[:1].lower()}"
                                  f"{sentence(g['missing'])[1:]}")
    return list(out.values())


def control_name(name: str) -> str:
    """"Delete …" (a control repeated on each row of a list) in words: "Delete (each row)"."""
    return f"{name[:-2]} (each row)" if name.endswith(" …") else name


def where(path: str, title: str | None = None) -> str:
    """A screen in words: its path and title, or "every screen" for shared controls."""
    if path == "*":
        return "every screen (the header, navigation or footer)"
    return f"{path} ({title})" if title else path


def steering_text(lines: list[dict]) -> str:
    parts = ["Cover only these gaps that TestNinja's coverage map found, and propose nothing "
             "else. For each gap, propose one test that uses the control the way described "
             "(for a field sent empty, check the message the app shows), or that opens the "
             "screen and checks what it shows:"]
    for s in lines:
        name = where(s["path"], s.get("title"))
        for item in s["items"]:
            parts.append(f"- {name}: {item}")
    return "\n".join(parts)[:3500]


async def best_address(conn, installation_id: str, app: str) -> str | None:
    """Where to explore an app: staging when it is this app, else its latest address outside a
    pull request, else its latest preview."""
    from .previews import host_of
    row = await (await conn.execute(
        "select check_address from installations where installation_id = %s",
        (installation_id,))).fetchone()
    latest = await (await conn.execute(
        """select preview_url, pull_request is null from runs where installation_id = %s
           and app = %s order by (pull_request is null) desc, created_at desc limit 1""",
        (installation_id, app))).fetchone()
    if row and row[0] and latest:
        stage = await resolve_app(conn, installation_id, {"preview_url": row[0]})
        if stage == app or host_of(row[0]) == host_of(latest[0]):
            return row[0]
    return latest[0] if latest else (row[0] if row else None)


class MapIn(BaseModel):
    app: str | None = Field(default=None, max_length=300)
    days: int = Field(default=30, ge=1, le=365)
    project: str | None = Field(default=None, max_length=20)


def _project(value: str | None) -> str | None:
    value = (value or "").strip().upper()
    return value if re.fullmatch(r"[A-Z][A-Z0-9_]{0,19}", value) else None


@router.post("/forge/coverage/map")
async def coverage_map(body: MapIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    return await build_map(ctx.installation_id, body.app, body.days, _project(body.project))


class CoverIn(MapIn):
    gaps: list[str] = Field(min_length=1, max_length=40)
    suiteId: str | None = Field(default=None, max_length=60)
    suiteName: str | None = Field(default=None, max_length=120)
    projectKey: str | None = Field(default=None, max_length=20)


@router.post("/forge/coverage/cover")
async def cover(body: CoverIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Have TestNinja explore for tests that cover the chosen gaps, in a suite (new or kept).
    The proposals arrive in the suite for someone to keep or drop."""
    from .suites import CannotRun, URL, load_suite, start_explore
    data = await build_map(ctx.installation_id, body.app, body.days, _project(body.project))
    if not data["app"]:
        raise HTTPException(404, {"error": "No coverage map yet: run a test first."})
    lines = gap_lines(data, body.gaps)
    if not lines:
        raise HTTPException(409, {"error": "Those gaps are no longer on the map. Reload it."})
    label, _ = app_label(data["app"])
    async with db.pool.connection() as conn:
        if body.suiteId:
            suite = await load_suite(conn, ctx.installation_id, body.suiteId)
            if not suite:
                raise HTTPException(404, {"error": "That test suite no longer exists."})
            suite_id = str(suite["id"])
            if not URL.match(suite["target_url"] or ""):
                address = await best_address(conn, ctx.installation_id, data["app"])
                await conn.execute("update test_suites set target_url = %s where id = %s",
                                   (address, suite_id))
        else:
            address = await best_address(conn, ctx.installation_id, data["app"])
            if not address:
                raise HTTPException(409, {"error": "TestNinja does not know an address for "
                                                   f"{label} yet."})
            from .accounts import default_account_id
            account = await default_account_id(conn, ctx.installation_id)
            name = (body.suiteName or "").strip() or f"{label}: coverage gaps"
            screens = ", ".join(s["path"] for s in lines[:6])
            row = await (await conn.execute(
                """insert into test_suites (installation_id, name, project_key, goal, target_url,
                                            test_account_id, kinds, created_by)
                   values (%s, %s, %s, %s, %s, %s, '{web}', %s) returning id""",
                (ctx.installation_id, name[:120], _project(body.projectKey or body.project),
                 f"Cover what the team's tests never do on {screens}, as found by the coverage "
                 "map.", address, account, ctx.account_id))).fetchone()
            suite_id = str(row[0])
    try:
        run_id = await start_explore(ctx.installation_id, suite_id, triggered_by=ctx.account_id,
                                     steering=steering_text(lines))
    except CannotRun as err:
        raise HTTPException(409, {"error": str(err)}) from err
    # Which gaps this run is for, so the map shows them as being covered.
    known = {g["id"] for g in data["gaps"]}
    async with db.pool.connection() as conn, conn.cursor() as cur:
        await cur.executemany(
            """insert into gap_covers (installation_id, app, gap_id, run_id, suite_id, asked_by)
               values (%s, %s, %s, %s, %s, %s) on conflict do nothing""",
            [(ctx.installation_id, data["app"], g, run_id, suite_id, ctx.account_id)
             for g in dict.fromkeys(body.gaps) if g in known])
    return {"suiteId": suite_id, "runId": run_id, "gaps": sum(len(s["items"]) for s in lines),
            "covering": await covering(ctx.installation_id, data["app"])}


async def covering(installation_id: str, app: str) -> dict[str, dict]:
    """Gaps being covered: {gap id: {state, runId, suiteId, suite, at}}. "exploring" while the
    run goes on, "proposed" once it has finished with tests waiting in the suite (two weeks at
    most; a gap that tests now cover has left the map anyway)."""
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select distinct on (g.gap_id) g.gap_id, r.id, r.state, g.suite_id, s.name,
                      g.created_at
               from gap_covers g join runs r on r.id = g.run_id
               left join test_suites s on s.id = g.suite_id
               where g.installation_id = %s and g.app = %s
                 and g.created_at > now() - interval '14 days'
               order by g.gap_id, g.created_at desc""", (installation_id, app))).fetchall()
    out = {}
    for gap_id, run_id, state, suite_id, suite, at in rows:
        if state in ("queued", "running"):
            word = "exploring"
        elif state == "finished":
            word = "proposed"
        else:
            continue                      # stopped or failed: the gap is open again
        out[gap_id] = {"state": word, "runId": str(run_id),
                       "suiteId": str(suite_id) if suite_id else None, "suite": suite,
                       "at": at.isoformat()}
    return out


def task_adf(app: str, lines: list[dict], hub: str | None) -> dict:
    from .report_pages import bullets, h, p, t
    label, _ = app_label(app)
    content = [p(t(f"TestNinja's coverage map found what the team's tests never do in {label}. "
                   "Add tests for these, for example by keeping the ones TestNinja proposes "
                   "(Cover with TestNinja on the map)."))]
    for s in lines:
        title = where(s["path"], s.get("title"))
        content.append(h(title[0].upper() + title[1:], 3))
        content.append(bullets([[t(x)] for x in s["items"]]))
    if hub:
        content.append(p(t("Open the coverage map", href=f"{hub}/coverage")))
    return {"type": "doc", "version": 1, "content": content}


class TaskIn(CoverIn):
    projectKey: str = Field(min_length=1, max_length=20)
    summary: str | None = Field(default=None, max_length=250)


@router.post("/forge/coverage/task")
async def create_task(body: TaskIn, ctx: Annotated[ForgeContext, Depends(forge_context)],
                      tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """A Jira work item listing the chosen gaps, for a team that plans test work in Jira."""
    from .jira import JiraClient
    from .suites import hub_url
    if not tokens.user:
        raise HTTPException(403, {"error": "Jira did not let TestNinja act for you. Reload "
                                           "the page and allow access when asked."})
    project = _project(body.projectKey)
    if not project:
        raise HTTPException(400, {"error": "Give the key of the Jira project, such as KAN."})
    data = await build_map(ctx.installation_id, body.app, body.days, _project(body.project))
    lines = gap_lines(data, body.gaps)
    if not lines:
        raise HTTPException(409, {"error": "Those gaps are no longer on the map. Reload it."})
    jira = JiraClient(ctx.cloud_id, tokens.user)
    try:
        meta = await jira.get(f"/rest/api/3/issue/createmeta/{project}/issuetypes")
    except HTTPException as err:
        raise HTTPException(409, {"error": f"TestNinja cannot create work items in {project}."}
                            ) from err
    types = [x for x in meta.get("issueTypes") or meta.get("values") or [] if not x.get("subtask")]
    if not types:
        raise HTTPException(409, {"error": f"{project} has no work type TestNinja can use."})
    kind = next((x for x in types if x["name"].lower() == "task"), types[0])
    count = sum(len(s["items"]) for s in lines)
    label, _ = app_label(data["app"])
    summary = (body.summary or "").strip() or (
        f"Add tests for {count} coverage gap{'s' if count != 1 else ''} in {label}"
        if len(lines) > 1 else f"Add tests for {lines[0]['path']} in {label}")
    created = await jira.post("/rest/api/3/issue", {"fields": {
        "project": {"key": project}, "issuetype": {"id": kind["id"]}, "summary": summary[:250],
        "description": task_adf(data["app"], lines, hub_url(ctx.site_url)),
        "labels": ["testninja", "test-coverage"]}})
    site = (ctx.site_url or "").rstrip("/")
    return {"key": created["key"], "url": f"{site}/browse/{created['key']}"}


# ---------------------------------------------------------------- Confluence

def sentence(parts: list[str]) -> str:
    """["Never filled in", "Never sent empty"] -> "Never filled in, never sent empty"."""
    return ", ".join(p if i == 0 else p[:1].lower() + p[1:] for i, p in enumerate(parts))


def page_adf(data: dict, site: str, hub: str | None, extra: list[dict] | None = None) -> dict:
    from .report_pages import bullets, h, p, panel, status_lozenge, t, table
    label, host = app_label(data["app"])
    sm = data["summary"]
    days = data["period"]["days"]
    now = datetime.now(UTC).strftime("%d %b %Y, %H:%M UTC")

    def figure(v):
        return "-" if v is None else f"{v}%"

    def lozenge(v):
        if v is None:
            return status_lozenge("Not visited", "neutral")
        return status_lozenge(f"{v}%", "red" if v < 50 else "yellow" if v < 80 else "green")

    trend = "-"
    if sm["pct"] is not None and sm["previous"] is not None:
        d = sm["pct"] - sm["previous"]
        trend = "no change" if not d else f"{'up' if d > 0 else 'down'} {abs(d)} points"
    content = [panel("info", p(t(
        f"Every screen of {label} TestNinja knows: what its tests do there over the last {days} "
        f"days and what they never do, and what its explorers found. Written {now}; TestNinja "
        "updates this page after runs and explorations, and the page history keeps each "
        "version."
        + (" " if hub else "")), *( [t("Open the app map", href=f"{hub}/map")]
                                    if hub else [])))]
    content += [h("Summary"), table(["Measure", "Now", f"Against the {days} days before"], [
        [[t("Interactions tested, on the screens tests reach")], [t(figure(sm["pct"]), "strong")],
         [t(trend)]],
        [[t("Screens reached")], [t(f"{sm['reached']} of {sm['known']}", "strong")], [t("-")]],
        [[t("Gaps")], [t(str(sm["gaps"]), "strong")],
         [t(f"{sm['high']} to cover first" if sm["high"] else "None stand out")]],
        [[t("Screens reached but nothing checked")], [t(str(sm["unchecked"]), "strong")], [t("-")]],
        [[t("Test runs read")], [t(str(sm["runs"]), "strong")], [t("-")]],
    ], [320, 140, 260])]
    content += extra or []
    visited = [s for s in data["screens"] if s["state"] == "visited"]
    visited.sort(key=lambda s: (s["pct"] if s["pct"] is not None else 101, s["path"]))
    if visited:
        content += [h("Coverage per screen"), p(t("Weakest first. Covered means every way to use a control "
                                      "was tried: a button clicked, a field filled in and sent "
                                      "empty, a switch turned on and off, two values picked.")),
                    table(["Screen", "Coverage", "Controls not covered", "Tests", "Checks"],
                          [[[t(s["path"], "code")] + ([t(f"  {s['title']}")] if s["title"] else []),
                            [lozenge(s["pct"])],
                            [t(str(s["counts"]["none"] + s["counts"]["partial"]))],
                            [t(str(len(s["tests"])))], [t(str(len(s["checked"])))]]
                           for s in visited[:60]], [260, 110, 160, 80, 80])]
    gaps = [g for g in data["gaps"]][:25]
    if gaps:
        content += [h("Cover these first" if any(g["high"] for g in gaps) else "Gaps, weakest first"),
                    table(["Gap", "Screen", "What is missing", "Why it matters"],
                          [[[t(control_name(g["name"])[:120])],
                            [t(g["path"], "code") if g["path"] != "*" else t("Every screen")],
                            [t(sentence(g["missing"]))], [t(sentence(g["reasons"]) or "-")]]
                           for g in gaps], [200, 180, 200, 200])]
    unvisited = [s for s in data["screens"] if s["state"] == "unvisited"]
    if unvisited:
        content += [h("Screens no test opened"),
                    bullets([[t(s["path"], "code")]
                             + ([t(f" {s['title']}")] if s.get("title") else [])
                             + ([t(f", linked from {', '.join(s['linkedFrom'][:3])}")]
                                if s.get("linkedFrom") else [])
                             for s in unvisited[:40]])]
    return {"type": "doc", "version": 1, "content": content}


async def publish_page(installation_id: str, app: str, days: int, project: str | None,
                       site: str, hub: str | None) -> dict:
    from .confluence import Confluence
    from .report_pages import ensure_parent, page_settings
    settings = await page_settings(installation_id)
    if not settings.get("spaceId"):
        raise HTTPException(409, {"error": "Choose a Confluence space for TestNinja's reports in "
                                           "TestNinja's settings first (Confluence tab)."})
    data = await build_map(installation_id, app, days, project)
    if not data["app"]:
        raise HTTPException(404, {"error": "No app map yet: explore the app or run a test first."})
    label, _ = app_label(data["app"])
    title = f"App map: {label}"
    from .appmap import open_problems, page_pictures, page_sections
    problems = await open_problems(installation_id, data["app"])
    cf = await Confluence.for_installation(installation_id)
    async with db.pool.connection() as conn:
        known = await (await conn.execute(
            """select page_id, pictures from coverage_pages where installation_id = %s
               and app = %s""", (installation_id, data["app"]))).fetchone()
    page_id = known[0] if known else None
    old_pictures = (known[1] if known else None) or {}
    if not page_id:
        found = await cf.find_page(settings["spaceId"], title) or \
            await cf.find_page(settings["spaceId"], f"Test coverage: {label}")
        page_id = found["id"] if found else None
    url = None
    page = None
    if page_id:
        try:
            page = await cf.page(page_id, body=False)
            if not page or page.get("status") not in (None, "current"):
                page_id, page, old_pictures = None, None, {}      # deleted or archived
        except RuntimeError as err:
            log.info("map page %s could not be read, writing a new one: %s", page_id, err)
            page_id, page, old_pictures = None, None, {}
    if not page_id:
        parent = await ensure_parent(cf, installation_id, settings)
        made = await cf.create_page(settings["spaceId"], title,
                                    page_adf(data, site, hub, page_sections(data, {}, problems)),
                                    parent)
        page_id, url = str(made.get("id")), made.get("url")
        page = {"title": title, "version": made.get("version") or 1, "url": url}
    # Pictures of the screens go on the page as attachments, then the page shows them.
    pictures = {}
    try:
        wanted = [s["path"] for s in sorted(data["screens"], key=lambda s: (
            s["state"] != "visited", s["path"])) if s.get("capture")][:PAGE_SCREENS]
        pictures = await page_pictures(cf, installation_id, data["app"], page_id, wanted,
                                       old_pictures)
    except Exception as err:  # noqa: BLE001  (the page goes out without pictures)
        log.info("pictures for the map page: %s", err)
    adf = page_adf(data, site, hub, page_sections(data, pictures, problems))
    # The page keeps a title someone gave it; the old default title follows the new name.
    keep = page.get("title") if page.get("title") not in (None, f"Test coverage: {label}") \
        else title
    try:
        fresh = await cf.page(page_id, body=False)
        await cf.update_page(page_id, keep, adf, (fresh or page)["version"],
                             "The app map after the latest runs and explorations")
        url = url or (fresh or page).get("url")
    except RuntimeError as err:
        log.warning("map page %s not updated: %s", page_id, err)
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into coverage_pages (installation_id, app, page_id, days, project,
                                           pictures)
               values (%s, %s, %s, %s, %s, %s)
               on conflict (installation_id, app) do update
                 set page_id = excluded.page_id, days = excluded.days,
                     project = excluded.project, pictures = excluded.pictures,
                     updated_at = now()""",
            (installation_id, data["app"], page_id, days, project, json.dumps(pictures)))
    return {"url": url, "title": keep}


@router.post("/forge/coverage/publish")
async def publish(body: MapIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .confluence import ConfluenceUnavailable
    from .suites import hub_url
    try:
        return await publish_page(ctx.installation_id, body.app or "", body.days,
                                  _project(body.project), (ctx.site_url or "").rstrip("/"),
                                  hub_url(ctx.site_url))
    except ConfluenceUnavailable as err:
        raise HTTPException(409, {"error": str(err)}) from err
    except RuntimeError as err:
        log.warning("coverage page failed: %s", err)
        raise HTTPException(502, {"error": "Confluence did not take the page: "
                                           + str(err)[:200]}) from err


async def on_run_finished(run_id: str) -> None:
    """Keep a published coverage page current: rewritten after runs, at most every 10 minutes."""
    try:
        async with db.pool.connection() as conn:
            row = await (await conn.execute(
                """select c.installation_id, c.app, c.days, c.project, i.site_url
                   from runs r join coverage_pages c on c.installation_id = r.installation_id
                                                    and c.app = r.app
                   join installations i on i.installation_id = r.installation_id
                   where r.id = %s and c.updated_at < now() - interval '10 minutes'""",
                (run_id,))).fetchone()
        if not row:
            return
        from .suites import hub_url
        await publish_page(row[0], row[1], row[2], row[3], (row[4] or "").rstrip("/"),
                           hub_url(row[4]))
    except Exception as err:  # a page that cannot be written must not disturb the run
        log.info("coverage page refresh after %s failed: %s", run_id, err)
