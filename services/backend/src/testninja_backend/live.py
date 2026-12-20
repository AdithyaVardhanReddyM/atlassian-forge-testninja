"""Watching a run live, and its step log.

While a run goes, the runner sends each step (an action in words, what the tester says, API
calls and checks, results) and, for each browser, a signed link to a view-only stream of the
page (the relay in the run's sandbox); phones send a small screenshot every few seconds.

- In Jira, the panel asks /forge/jira/runs/live for new steps and shows the screen in a frame
  that loads /live/{run}/screen.
- Anyone with the run's live link (shown in Jira, and in the pull request comment where the
  team's picture setting allows) opens /live/{run}: the steps beside the screen, updating as the
  tester works; once the run ends the same page plays the recording, chaptered by step.

Links are signed per run (media.sign) and show nothing a reviewer of the run could not see.
"""

from __future__ import annotations

import html
import json
import logging
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from . import db, launcher
from .forge_auth import ForgeContext, forge_context
from .media import sign

log = logging.getLogger("testninja.live")
router = APIRouter()

KINDS = {"action", "say", "api", "check", "value", "result", "screen", "page", "proposal",
         "mismatch"}


async def save_steps(conn, run_id: str, steps: list[dict]) -> None:
    rows = []
    for s in steps[:500]:
        kind = s.get("kind") if s.get("kind") in KINDS else "action"
        text = " ".join(str(s.get("text") or "").split())[:400]
        if not text:
            continue
        try:
            ts = datetime.fromtimestamp(int(s.get("ts") or 0) / 1000).astimezone()
        except (ValueError, OSError, OverflowError):
            ts = datetime.now().astimezone()
        at = s.get("at")
        rows.append((run_id, ts, round(float(at), 1) if isinstance(at, (int, float)) else None,
                     (s.get("screen") or None) and str(s["screen"])[:40],
                     s.get("position") if isinstance(s.get("position"), int) else None, kind,
                     text, (s.get("url") or None) and str(s["url"])[:500],
                     s.get("ok") if isinstance(s.get("ok"), bool) else None,
                     json.dumps(s["detail"]) if isinstance(s.get("detail"), dict) else None))
    if not rows:
        return
    async with conn.cursor() as cur:
        await cur.executemany(
            """insert into run_steps (run_id, ts, at_s, screen, position, kind, text, url, ok,
                                      detail)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""", rows)


async def steps_after(conn, run_id: str, after: int = 0, limit: int = 600) -> list[dict]:
    rows = await (await conn.execute(
        """select seq, ts, at_s, screen, position, kind, text, url, ok from run_steps
           where run_id = %s and seq > %s order by seq limit %s""",
        (run_id, after, limit))).fetchall()
    return [{"seq": seq, "ts": ts.isoformat(), "at": float(at) if at is not None else None,
             "screen": screen, "position": position, "kind": kind, "text": text, "url": url,
             "ok": ok} for seq, ts, at, screen, position, kind, text, url, ok in rows]


def live_key(run_id: str) -> str:
    return sign(str(run_id), "live")


def live_url(run_id: str) -> str:
    from .previews import public_url
    return f"{public_url()}/live/{run_id}?k={live_key(run_id)}"


def screen_url(run_id: str) -> str:
    from .previews import public_url
    return f"{public_url()}/live/{run_id}/screen?k={live_key(run_id)}"


async def _frames(conn, run_id: str) -> list[str]:
    rows = await (await conn.execute(
        "select screen from run_frames where run_id = %s and at > now() - interval '2 minutes' "
        "order by screen",
        (run_id,))).fetchall()
    return [r[0] for r in rows]


async def feed(conn, run_id: str, after: int) -> dict | None:
    """What a live viewer needs: the run's state, new steps, where to watch each screen, and
    once it is over, the recordings."""
    row = await (await conn.execute(
        """select r.state, r.issue_key, r.ticket_summary, r.live, r.started_at, r.created_at,
                  r.finished_at, r.purpose, r.screens, r.viewport, r.summary, r.preview_url,
                  e.recording_path, e.recording_seconds, e.browser_recordings,
                  e.device_recordings, r.page_title, r.places, r.installation_id
           from runs r left join run_evidence e on e.run_id = r.id where r.id = %s""",
        (run_id,))).fetchone()
    if not row:
        return None
    (state, issue_key, summary_text, live, started, created, finished, purpose, screens,
     viewport, summary, preview, rec_path, rec_seconds, browser_recs, device_recs,
     page_title, run_places, installation_id) = row
    results = await (await conn.execute(
        """select position, criterion, status, screen, place from criterion_results
           where run_id = %s order by position""", (run_id,))).fetchall()
    # Places: Chrome from the run's first place is the main recording ("chrome@de").
    place_names: dict = {}
    main_place = None
    if run_places:
        from .places import BUILTIN, custom_places
        custom = {p["id"]: p for p in await custom_places(conn, installation_id)}
        for pid in run_places:
            p = BUILTIN.get(pid) or custom.get(pid) or {}
            place_names[pid] = {"name": p.get("name") or pid, "country": p.get("country")}
        chrome_places = {pl for *_, sc, pl in results if sc in ("desktop", "tablet", "phone")}
        main_place = next((p for p in run_places if p in chrome_places), None)
    active = state in ("queued", "running")
    out = {
        "state": state, "active": active, "purpose": purpose,
        "issueKey": None if (issue_key or "").startswith(("page:", "suite:", "map:")) else issue_key,
        "title": summary_text or page_title or "Test run", "summary": summary,
        "previewUrl": preview,
        "startedAt": (started or created).isoformat() if (started or created) else None,
        "finishedAt": finished.isoformat() if finished else None,
        "screens": screens or [viewport or "desktop"],
        "results": [{"position": p, "criterion": c[:300], "status": s, "screen": sc,
                     "place": pl} for p, c, s, sc, pl in results],
        "places": place_names,
        "steps": await steps_after(conn, run_id, after),
        "streams": (live or {}) if active else {},
        "frames": await _frames(conn, run_id) if active else [],
        "recordings": [],
    }
    if not active:
        recs = []
        if rec_path:
            recs.append({"screen": f"chrome@{main_place}" if main_place else "chrome",
                         "url": await launcher.signed_url(rec_path, 120),
                         "seconds": float(rec_seconds) if rec_seconds is not None else None})
        for r in (browser_recs or []) + (device_recs or []):
            key = f"{r.get('screen')}@{r['place']}" if r.get("place") else r.get("screen")
            recs.append({"screen": key, "seconds": r.get("seconds"),
                         "device": r.get("device"),
                         "url": await launcher.signed_url(r.get("path"), 120)})
        out["recordings"] = [r for r in recs if r["url"]]
    return out


# ---------------------------------------------------------------- Jira

class LiveRequest(BaseModel):
    runId: str
    after: int = Field(default=0, ge=0)


@router.post("/forge/jira/runs/live")
async def jira_live(body: LiveRequest,
                    ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """New steps of a run, and the addresses of its live screen, for the Jira panel."""
    async with db.pool.connection() as conn:
        ok = await (await conn.execute(
            "select 1 from runs where id = %s and installation_id = %s",
            (body.runId, ctx.installation_id))).fetchone()
        if not ok:
            raise HTTPException(404, {"error": "Run not found"})
        data = await feed(conn, body.runId, body.after)
    return {"state": data["state"], "steps": data["steps"],
            "screens": sorted(set(data["streams"]) | set(data["frames"])),
            "liveUrl": live_url(body.runId), "screenUrl": screen_url(body.runId)}


# ---------------------------------------------------------------- public, signed

def _check(run_id: str, k: str) -> None:
    import hmac
    if not hmac.compare_digest(k or "", live_key(run_id)):
        raise HTTPException(404)


@router.get("/live/{run_id}/feed")
async def public_feed(run_id: str, k: str = "", after: int = 0) -> JSONResponse:
    _check(run_id, k)
    async with db.pool.connection() as conn:
        try:
            data = await feed(conn, run_id, max(0, after))
        except Exception as err:  # a malformed id is not found
            raise HTTPException(404) from err
    if not data:
        raise HTTPException(404)
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.get("/live/{run_id}/frame/{screen}")
async def public_frame(run_id: str, screen: str, k: str = "") -> Response:
    _check(run_id, k)
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select jpeg from run_frames where run_id = %s and screen = %s",
            (run_id, screen))).fetchone()
    if not row:
        return Response(status_code=204)
    return Response(bytes(row[0]), media_type="image/jpeg",
                    headers={"Cache-Control": "no-store"})


@router.get("/live/{run_id}", response_class=HTMLResponse)
async def live_page(run_id: str, k: str = "") -> HTMLResponse:
    _check(run_id, k)
    return HTMLResponse(PAGE.replace("__RUN__", html.escape(run_id))
                        .replace("__KEY__", html.escape(k)).replace("__EMBED__", "false"),
                        headers={"Cache-Control": "no-store",
                                 "Content-Security-Policy": CSP})


@router.get("/live/{run_id}/screen", response_class=HTMLResponse)
async def live_screen(run_id: str, k: str = "") -> HTMLResponse:
    """The screen alone, for the frame in the Jira panel."""
    _check(run_id, k)
    return HTMLResponse(PAGE.replace("__RUN__", html.escape(run_id))
                        .replace("__KEY__", html.escape(k)).replace("__EMBED__", "true"),
                        headers={"Cache-Control": "no-store",
                                 "Content-Security-Policy": CSP_EMBED})


_BASE_CSP = ("default-src 'self'; img-src 'self' data: https://storage.googleapis.com; "
             "media-src https://storage.googleapis.com; style-src 'self' 'unsafe-inline' "
             "https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
             # The stream comes from the run's sandbox through Daytona's signed link, whose
             # domain Daytona may change; the page holds nothing beyond that link.
             "script-src 'unsafe-inline'; connect-src 'self' https:")
CSP = _BASE_CSP + "; frame-ancestors 'none'"
CSP_EMBED = _BASE_CSP + "; frame-ancestors https://*.atlassian.net https://*.jira.com " \
    "https://*.atlassian-dev.net https://*.atl-paas.net"


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TestNinja, live</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
:root{--fg:#1e1f21;--fg2:#3d3f42;--muted:#6d6e6f;--faint:#9a9b9c;--line:#edeae9;--line2:#e0dcda;
--bg:#f9f8f8;--card:#fff;--brand:#c4420a;--ok:#0f7b4f;--bad:#c9372c;--warn:#a05a00;--info:#1d63b8}
*{box-sizing:border-box}html,body{margin:0;height:100%}
body{font:14px/1.45 Inter,system-ui,-apple-system,Segoe UI,sans-serif;color:var(--fg);background:var(--bg)}
body.embed{background:transparent}
header{display:flex;align-items:center;gap:12px;padding:14px 22px;border-bottom:1px solid var(--line);background:var(--card)}
.mark{width:28px;height:28px;border-radius:8px;background:var(--brand);display:flex;align-items:center;justify-content:center;color:#fff;font-weight:800;font-size:15px}
.title{font-weight:700;font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sub{color:var(--muted);font-size:13px}
.pill{display:inline-flex;align-items:center;gap:6px;height:24px;padding:0 10px;border-radius:999px;border:1px solid var(--line2);font-size:12px;font-weight:600;color:var(--fg2);white-space:nowrap}
.pill.live{color:var(--brand);border-color:#f0cdbd}.pill.ok{color:var(--ok)}.pill.bad{color:var(--bad)}
.grow{flex:1;min-width:0}
main{display:grid;grid-template-columns:minmax(320px,400px) 1fr;gap:18px;padding:18px 22px;height:calc(100% - 57px)}
body.embed main{display:block;padding:0;height:100%}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;overflow:hidden}
.steps{display:flex;flex-direction:column;min-height:0}
.steps h2{margin:0;padding:14px 16px 10px;font-size:15px;display:flex;align-items:center;justify-content:space-between;gap:8px}
.follow{font:600 12px Inter,sans-serif;border:1px solid var(--line2);background:#fff;border-radius:8px;height:26px;padding:0 10px;cursor:pointer;color:var(--fg2)}
.follow[aria-pressed=true]{color:var(--brand);border-color:#f0cdbd}
.list{overflow:auto;padding:0 8px 12px;flex:1}
.crit{border-top:1px solid var(--line);padding:10px 8px 6px}
.crit:first-child{border-top:0}
.shead{display:flex;align-items:center;gap:7px;padding:12px 8px 2px;border-top:1px solid var(--line);color:var(--muted);font-size:12px;font-weight:600}
.shead:first-child{border-top:0;padding-top:4px}.shead+.crit{border-top:0}.shead svg{width:14px;height:14px}
.chead{display:flex;gap:10px;align-items:flex-start;font-weight:600;font-size:13px}
.num{flex:none;width:22px;height:22px;border-radius:50%;border:1.5px solid var(--line2);display:flex;align-items:center;justify-content:center;font-size:11px;color:var(--muted)}
.num.passed{border-color:var(--ok);background:var(--ok);color:#fff}.num.failed{border-color:var(--bad);background:var(--bad);color:#fff}
.num.could_not_verify{border-color:var(--warn);background:var(--warn);color:#fff}.num.now{border-color:var(--brand);color:var(--brand)}
.step{display:flex;gap:9px;padding:4px 4px 4px 32px;font-size:13px;color:var(--fg2);border-radius:8px;cursor:default}
.step.seek{cursor:pointer}.step.seek:hover{background:var(--bg)}
.step .t{flex:none;width:38px;color:var(--faint);font:12px ui-monospace,SFMono-Regular,Menlo,monospace;padding-top:1px}
.step .k{flex:none;width:14px;height:14px;margin-top:3px;color:var(--faint)}
.step.say{color:var(--fg);font-style:italic}.step.bad{color:var(--bad)}.step.good .k{color:var(--ok)}.step.bad .k{color:var(--bad)}
.step.result{font-weight:600;color:var(--fg)}
.step.screen{padding-left:8px;color:var(--muted);font-weight:600;font-size:12px;text-transform:none}
.screen{display:flex;flex-direction:column;min-height:0}
.tabs{display:flex;gap:2px;padding:8px 10px 0;border-bottom:1px solid var(--line);overflow-x:auto;scrollbar-width:none}
.tab{display:inline-flex;align-items:center;gap:7px;font:600 13px Inter,sans-serif;border:0;background:none;padding:8px 12px;color:var(--muted);border-bottom:2px solid transparent;cursor:pointer;white-space:nowrap}
.tab svg,.shead svg{flex:none;width:15px;height:15px}
.tab[aria-selected=true]{color:var(--fg);border-color:var(--fg)}
.bar{display:flex;align-items:center;gap:10px;padding:9px 12px;border-bottom:1px solid var(--line)}
.url{flex:1;min-width:0;height:28px;display:flex;align-items:center;padding:0 10px;border-radius:8px;background:var(--bg);color:var(--fg2);font:12px ui-monospace,SFMono-Regular,Menlo,monospace;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.stage{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;background:#f4f4f2;position:relative;container-type:size}
.stage img,.stage video{max-width:100%;max-height:100%;display:block}
.stage [hidden]{display:none!important}
.stage>div{height:100%;max-width:100%;display:flex;align-items:center;justify-content:center}
/* Phones are drawn as the device: --H is the screen's height, everything else follows it, so the
   phone fits the stage whatever its size (the Jira panel's frame is small). */
.stage .phone{--H:min(calc(100cqh - 44px),780px)}
.dev{position:relative;flex:none;background:#0c0c0e;padding:calc(var(--H)*.017);border-radius:calc(var(--H)*.083);box-shadow:inset 0 0 0 1px #2c2c2e,0 0 0 2px #8f8c86,0 0 0 3px #5e5c58,0 6px 18px rgba(30,31,33,.12)}
.dev.android{padding:calc(var(--H)*.019);border-radius:calc(var(--H)*.06);box-shadow:inset 0 0 0 1px #2c2c2e,0 0 0 2px #3a3b3d,0 6px 18px rgba(30,31,33,.12)}
.dev .scr{position:relative;height:var(--H);aspect-ratio:var(--ar,1206/2622);border-radius:calc(var(--H)*.066);overflow:hidden;background:#000}
.dev.android .scr{aspect-ratio:var(--ar,1080/2400);border-radius:calc(var(--H)*.043)}
.dev .scr img,.dev .scr video{position:absolute;inset:0;width:100%;height:100%;max-width:none;max-height:none;object-fit:cover;background:#000}
.dev .island{position:absolute;z-index:1;top:calc(var(--H)*.0125);left:50%;transform:translateX(-50%);width:31%;height:calc(var(--H)*.042);border-radius:999px;background:#000;pointer-events:none}
.dev.android .island{width:calc(var(--H)*.024);height:calc(var(--H)*.024);top:calc(var(--H)*.016)}
.dev .key{position:absolute;width:3px;border-radius:2px;background:#77746e}
.dev.android .key{background:#3a3b3d}
.dev .key.l{left:-4px;border-radius:2px 0 0 2px}.dev .key.r{right:-4px;border-radius:0 2px 2px 0}
.dev .wait{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#8e8e93;font-size:12px;text-align:center;padding:0 16%}
.empty{color:var(--muted);font-size:13px;text-align:center;padding:40px}
.foot{padding:8px 12px;color:var(--muted);font-size:12px;border-top:1px solid var(--line);display:flex;gap:10px;justify-content:space-between}
body.embed .card{border:0;border-radius:0;height:100%}
@media (max-width:860px){main{grid-template-columns:1fr;height:auto}.screen{height:70vh}}
</style></head>
<body>
<header id="hdr"><div class="mark">N</div><div class="grow"><div class="title" id="title">TestNinja</div><div class="sub" id="sub">Connecting…</div></div><span class="pill" id="state">…</span></header>
<main>
<section class="card steps" id="stepsCard"><h2><span>Steps</span><button class="follow" id="follow" aria-pressed="true">Following live</button></h2><div class="list" id="list"></div></section>
<section class="card screen"><div class="tabs" id="tabs"></div><div class="bar"><span class="pill" id="badge">Live</span><span class="url" id="url"></span></div><div class="stage" id="stage"><div class="empty" id="wait">Starting the browser…</div></div><div class="foot"><span id="note"></span><span id="clock"></span></div></section>
</main>
<script>
const RUN="__RUN__",KEY="__KEY__",EMBED=__EMBED__;
if(EMBED){document.body.classList.add('embed');document.getElementById('hdr').remove();document.getElementById('stepsCard').remove()}
const NAMES={chrome:'Chrome',desktop:'Desktop',tablet:'Tablet',phone:'Phone',firefox:'Firefox',edge:'Edge',android:'Android',ios:'iPhone',safari:'Safari on iPhone'};
const PHONES=['android','ios','safari'],CHROME=['chrome','desktop','tablet','phone'];
const PL={},base=s=>String(s||'').split('@')[0],plc=s=>String(s||'').split('@')[1]||'';
const flag=c=>c&&/^[A-Za-z]{2}$/.test(c)?String.fromCodePoint(...[...c.toUpperCase()].map(x=>0x1F1A5+x.charCodeAt(0))):'';
const from=s=>{const p=PL[plc(s)];return p?' from '+p.name:''};
const nm=s=>(NAMES[base(s)]||base(s))+from(s);
const lg=s=>{const p=PL[plc(s)];return (LOGO[base(s)]||'')+(p&&flag(p.country)?'<span class="flag">'+flag(p.country)+'</span>':'')};
const grad=(id,stops,x1,y1,x2,y2)=>`<defs><linearGradient id="${id}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}">${stops.map(([o,c])=>`<stop offset="${o}" stop-color="${c}"/>`).join('')}</linearGradient></defs>`;
const svg=(body,box='0 0 24 24')=>`<svg viewBox="${box}" aria-hidden="true" focusable="false">${body}</svg>`;
const CHROME_MARK=svg('<path fill="#EA4335" d="M24 13.99h19.59A22 22 0 0 0 5.54 12.04l9.79 16.97A10.01 10.01 0 0 1 24 13.99Z"/><path fill="#34A853" d="M15.33 29 5.54 12.04a22 22 0 0 0 17.33 33.93L32.67 29a10.01 10.01 0 0 1-17.34 0Z"/><path fill="#FBBC04" d="M32.67 29 22.87 45.97A22 22 0 0 0 43.59 13.99H24A10.01 10.01 0 0 1 32.67 29Z"/><circle cx="24" cy="24" r="10.01" fill="#fff"/><circle cx="24" cy="24" r="7.92" fill="#1A73E8"/>','0 0 48 48');
const LOGO={
  chrome:CHROME_MARK,desktop:CHROME_MARK,tablet:CHROME_MARK,phone:CHROME_MARK,
  firefox:svg(grad('tn-ff',[[0,'#FFE226'],[.45,'#FF7139'],[1,'#E31587']],.8,.05,.2,.95)+'<path fill="url(#tn-ff)" d="M8.824 7.287c.008 0 .004 0 0 0zm-2.8-1.4c.006 0 .003 0 0 0zm16.754 2.161c-.505-1.215-1.53-2.528-2.333-2.943.654 1.283 1.033 2.57 1.177 3.53l.002.02c-1.314-3.278-3.544-4.6-5.366-7.477-.091-.147-.184-.292-.273-.446a3.545 3.545 0 01-.13-.24 2.118 2.118 0 01-.172-.46.03.03 0 00-.027-.03.038.038 0 00-.021 0l-.006.001a.037.037 0 00-.01.005L15.624 0c-2.585 1.515-3.657 4.168-3.932 5.856a6.197 6.197 0 00-2.305.587.297.297 0 00-.147.37c.057.162.24.24.396.17a5.622 5.622 0 012.008-.523l.067-.005a5.847 5.847 0 011.957.222l.095.03a5.816 5.816 0 01.616.228c.08.036.16.073.238.112l.107.055a5.835 5.835 0 01.368.211 5.953 5.953 0 012.034 2.104c-.62-.437-1.733-.868-2.803-.681 4.183 2.09 3.06 9.292-2.737 9.02a5.164 5.164 0 01-1.513-.292 4.42 4.42 0 01-.538-.232c-1.42-.735-2.593-2.121-2.74-3.806 0 0 .537-2 3.845-2 .357 0 1.38-.998 1.398-1.287-.005-.095-2.029-.9-2.817-1.677-.422-.416-.622-.616-.8-.767a3.47 3.47 0 00-.301-.227 5.388 5.388 0 01-.032-2.842c-1.195.544-2.124 1.403-2.8 2.163h-.006c-.46-.584-.428-2.51-.402-2.913-.006-.025-.343.176-.389.206-.406.29-.787.616-1.136.974-.397.403-.76.839-1.085 1.303a9.816 9.816 0 00-1.562 3.52c-.003.013-.11.487-.19 1.073-.013.09-.026.181-.037.272a7.8 7.8 0 00-.069.667l-.002.034-.023.387-.001.06C.386 18.795 5.593 24 12.016 24c5.752 0 10.527-4.176 11.463-9.661.02-.149.035-.298.052-.448.232-1.994-.025-4.09-.753-5.844z"/>'),
  edge:svg(grad('tn-ed',[[0,'#0C59A4'],[.55,'#1B9DE2'],[1,'#54D88B']],.1,.95,.9,.05)+'<path fill="url(#tn-ed)" d="M21.86 17.86q.14 0 .25.12.1.13.1.25t-.11.33l-.32.46-.43.53-.44.5q-.21.25-.38.42l-.22.23q-.58.53-1.34 1.04-.76.51-1.6.91-.86.4-1.74.64t-1.67.24q-.9 0-1.69-.28-.8-.28-1.48-.78-.68-.5-1.22-1.17-.53-.66-.92-1.44-.38-.77-.58-1.6-.2-.83-.2-1.67 0-1 .32-1.96.33-.97.87-1.8.14.95.55 1.77.41.82 1.02 1.5.6.68 1.38 1.21.78.54 1.64.9.86.36 1.77.56.92.2 1.8.2 1.12 0 2.18-.24 1.06-.23 2.06-.72l.2-.1.2-.05zm-15.5-1.27q0 1.1.27 2.15.27 1.06.78 2.03.51.96 1.24 1.77.74.82 1.66 1.4-1.47-.2-2.8-.74-1.33-.55-2.48-1.37-1.15-.83-2.08-1.9-.92-1.07-1.58-2.33T.36 14.94Q0 13.54 0 12.06q0-.81.32-1.49.31-.68.83-1.23.53-.55 1.2-.96.66-.4 1.35-.66.74-.27 1.5-.39.78-.12 1.55-.12.7 0 1.42.1.72.12 1.4.35.68.23 1.32.57.63.35 1.16.83-.35 0-.7.07-.33.07-.65.23v-.02q-.63.28-1.2.74-.57.46-1.05 1.04-.48.58-.87 1.26-.38.67-.65 1.39-.27.71-.42 1.44-.15.72-.15 1.38zM11.96.06q1.7 0 3.33.39 1.63.38 3.07 1.15 1.43.77 2.62 1.93 1.18 1.16 1.98 2.7.49.94.76 1.96.28 1 .28 2.08 0 .89-.23 1.7-.24.8-.69 1.48-.45.68-1.1 1.22-.64.53-1.45.88-.54.24-1.11.36-.58.13-1.16.13-.42 0-.97-.03-.54-.03-1.1-.12-.55-.1-1.05-.28-.5-.19-.84-.5-.12-.09-.23-.24-.1-.16-.1-.33 0-.15.16-.35.16-.2.35-.5.2-.28.36-.68.16-.4.16-.95 0-1.06-.4-1.96-.4-.91-1.06-1.64-.66-.74-1.52-1.28-.86-.55-1.79-.89-.84-.3-1.72-.44-.87-.14-1.76-.14-1.55 0-3.06.45T.94 7.55q.71-1.74 1.81-3.13 1.1-1.38 2.52-2.35Q6.68 1.1 8.37.58q1.7-.52 3.58-.52Z"/>'),
  safari:svg(grad('tn-sf',[[0,'#1E64F0'],[1,'#19D7FF']],.5,1,.5,0)+'<circle cx="12" cy="12" r="11.5" fill="url(#tn-sf)"/><circle cx="12" cy="12" r="9.4" fill="none" stroke="#fff" stroke-width="1.2" stroke-dasharray=".5 1.47" opacity=".9"/><path fill="#fff" d="m12 12-5.2 5.2 4.1-6.3z"/><path fill="#FF3B30" d="m12 12 5.2-5.2-4.1 6.3z"/>'),
  ios:svg('<path fill="currentColor" d="M16.37 12.62c-.02-2.4 1.96-3.55 2.05-3.6-1.12-1.64-2.86-1.86-3.47-1.88-1.47-.15-2.88.87-3.63.87-.76 0-1.9-.85-3.13-.83a4.63 4.63 0 0 0-3.9 2.38c-1.68 2.9-.43 7.18 1.19 9.53.8 1.15 1.74 2.44 2.97 2.39 1.2-.05 1.65-.77 3.1-.77 1.43 0 1.85.77 3.11.75 1.29-.02 2.1-1.16 2.88-2.32a10.1 10.1 0 0 0 1.31-2.69 4.18 4.18 0 0 1-2.48-3.83ZM14 5.58A4.2 4.2 0 0 0 14.97 2.5a4.3 4.3 0 0 0-2.8 1.45 4 4 0 0 0-1 2.98A3.56 3.56 0 0 0 14 5.58Z"/>'),
  android:svg('<path fill="#3DDC84" d="M17.6 9.48 19.44 6.3a.38.38 0 0 0-.66-.38l-1.86 3.22a11.4 11.4 0 0 0-9.84 0L5.22 5.92a.38.38 0 1 0-.66.38L6.4 9.48A10.8 10.8 0 0 0 1 18h22a10.8 10.8 0 0 0-5.4-8.52ZM7 15.25a1.25 1.25 0 1 1 0-2.5 1.25 1.25 0 0 1 0 2.5Zm10 0a1.25 1.25 0 1 1 0-2.5 1.25 1.25 0 0 1 0 2.5Z"/>'),
};
const ICON={action:'M5 3l14 9-6 1-3 6z',say:'M4 5h16v10H9l-5 4z',api:'M7 7h10M7 7l3-3M7 7l3 3M17 17H7m10 0l-3-3m3 3l-3 3',check:'M5 12l4 4L19 6',value:'M6 4h12v16l-6-4-6 4z',result:'M12 3a9 9 0 100 18 9 9 0 000-18z',screen:'M3 5h18v12H3zM8 21h8',page:'M6 3h9l4 4v14H6z',proposal:'M12 5v14M5 12h14',mismatch:'M12 4l9 16H3zM12 10v4M12 17v.5'};
let after=0,data=null,steps=[],current=null,sources={},latest={},follow=true,video=null,timer=null,shown=null,shownTabs=null;
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const clock=s=>s==null?'':`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,'0')}`;
if($('follow'))$('follow').onclick=()=>{follow=!follow;$('follow').setAttribute('aria-pressed',follow);$('follow').textContent=follow?'Following live':'Follow live'};
async function poll(){
  try{
    const r=await fetch(`/live/${RUN}/feed?k=${KEY}&after=${after}`,{cache:'no-store'});
    if(r.ok){const d=await r.json();data=d;Object.assign(PL,d.places||{});if(d.steps.length){steps=steps.concat(d.steps);after=d.steps[d.steps.length-1].seq}render()}
  }catch(e){}
  timer=setTimeout(poll,data&&!data.active?15000:1500);
}
function screensOf(d){
  if(!d)return[];
  if(!d.active)return d.recordings.map(r=>r.screen);
  // Always in the run's own screen order (Android before iPhone, say), whatever order the
  // streams and pictures arrive in, so the tabs never swap places between updates.
  const order=(d.screens||[]).map(base),rank=s=>{const i=order.indexOf(base(s));return i<0?99:i};
  return [...new Set([...Object.keys(d.streams),...d.frames])].sort((a,b)=>rank(a)-rank(b)||(a<b?-1:a>b?1:0));
}
// The phone as a device: an iPhone (the app on iOS, Safari on iPhone) or an Android phone, with its
// screen inside. `inner` is the screen's picture or video.
function device(screen,inner){
  const ios=base(screen)!=='android';
  const keys=ios?'<i class="key l" style="top:16%;height:4%"></i><i class="key l" style="top:24%;height:7.5%"></i><i class="key l" style="top:33.5%;height:7.5%"></i><i class="key r" style="top:27%;height:11%"></i>'
    :'<i class="key r" style="top:20%;height:6%"></i><i class="key r" style="top:31%;height:12%"></i>';
  return `<div class="phone"><div class="dev ${ios?'ios':'android'}" id="dev">${keys}<div class="scr">${inner}<i class="island"></i></div></div></div>`;
}
// Sizes the device to the picture's own shape once it is known.
function fit(w,h){const d=$('dev');if(d&&w&&h)d.style.setProperty('--ar',w+'/'+h)}
function waitText(d){
  if(d.results.length&&d.results.every(r=>r.status!=='pending'))return 'Finishing up: saving the recordings…';
  const s=(d.screens||[]).map(base);
  return s.length&&s.every(x=>PHONES.includes(x))?'Starting the phones…':'Starting the browser…';
}
function render(){
  const d=data;if(!d)return;
  if(!EMBED){
    $('title').textContent=(d.issueKey?d.issueKey+'  ':'')+d.title;
    const done=d.results.filter(r=>r.status!=='pending').length,passed=d.results.filter(r=>r.status==='passed'||r.status==='overridden').length;
    $('sub').textContent=d.active?`Checked ${done} of ${d.results.length}`:(d.summary||'');
    const st=$('state');
    if(d.active){st.textContent='Testing now';st.className='pill live'}
    else{const bad=d.results.some(r=>r.status==='failed');st.textContent=d.state==='finished'?(bad?'Failed':`Passed ${passed} of ${d.results.length}`):d.state;st.className='pill '+(bad?'bad':'ok')}
    renderSteps(d);
  }
  const screens=screensOf(d);
  if(!current||!screens.includes(current))current=screens[0]||null;
  const tabsKey=screens.join(',')+'|'+current;
  if(tabsKey!==shownTabs){
    shownTabs=tabsKey;
    $('tabs').innerHTML=screens.map(s=>`<button class="tab" role="tab" aria-selected="${s===current}" data-s="${s}">${lg(s)}${esc(nm(s))}</button>`).join('');
    $('tabs').querySelectorAll('.tab').forEach(b=>b.onclick=()=>{current=b.dataset.s;video=null;render()});
  }
  $('tabs').style.display=screens.length>1?'flex':'none';
  connect(d);show();
  if(d.startedAt){const end=d.finishedAt?new Date(d.finishedAt):new Date();$('clock').textContent='Duration '+clock((end-new Date(d.startedAt))/1000)}
}
function renderSteps(d){
  const by={};for(const s of steps){(by[s.position??0]=by[s.position??0]||[]).push(s)}
  const pending=d.results.find(r=>r.status==='pending');
  const nums={};for(const r of d.results)if(!(r.criterion in nums))nums[r.criterion]=Object.keys(nums).length+1;
  const first=(d.screens||[])[0]||'desktop',scr=r=>(r.screen||first)+(r.place?'@'+r.place:'');
  const several=new Set(d.results.map(scr)).size>1,chromes=(d.screens||[]).filter(s=>CHROME.includes(s)).length;
  const head=s=>CHROME.includes(base(s))?CHROME_MARK+(chromes>1?'Chrome '+esc((NAMES[base(s)]||s).toLowerCase()):'Chrome')+esc(from(s)):lg(s)+esc(nm(s));
  const blocks=[];let last=null;
  if(by[0])blocks.push(`<div class="crit">${by[0].map(stepHtml).join('')}</div>`);
  for(const r of d.results){
    if(several&&scr(r)!==last){blocks.push(`<div class="shead">${head(scr(r))}</div>`);last=scr(r)}
    const now=d.active&&pending&&pending.position===r.position;
    const cls=r.status==='pending'?(now?'now':''):r.status;
    blocks.push(`<div class="crit"><div class="chead"><span class="num ${cls}">${nums[r.criterion]}</span><span>${esc(r.criterion.split('\n')[0])}</span></div>${(by[r.position]||[]).map(stepHtml).join('')}</div>`);
  }
  const list=$('list');list.innerHTML=blocks.join('');
  list.querySelectorAll('.step.seek').forEach(el=>el.onclick=()=>seek(el.dataset.screen,+el.dataset.at));
  if(follow&&d.active)list.scrollTop=list.scrollHeight;
}
function stepHtml(s){
  const cls=[s.kind,s.ok===true?'good':'',s.ok===false?'bad':'',!data.active&&s.at!=null?'seek':''].join(' ');
  return `<div class="step ${cls}" data-at="${s.at??''}" data-screen="${esc(s.screen||'')}"><span class="t">${s.at!=null?clock(s.at):''}</span><svg class="k" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${ICON[s.kind]||ICON.action}"/></svg><span>${esc(s.text)}</span></div>`;
}
function connect(d){
  for(const [s,url] of Object.entries(d.streams||{})){
    if(sources[s])continue;
    try{
      const es=new EventSource(url+'/events');sources[s]=es;
      es.onmessage=e=>{const m=JSON.parse(e.data);if(m.type==='frame'){latest[s]={...(latest[s]||{}),img:'data:image/jpeg;base64,'+m.data}}else if(m.type==='url'){latest[s]={...(latest[s]||{}),url:m.url}}if(s===current&&data.active)paint()};
    }catch(e){}
  }
  if(!d.active)for(const s in sources){sources[s].close();delete sources[s]}
}
// Builds the screen only when what it shows changes (another tab, live to recording); every poll
// after that only updates it, so the picture never blinks.
function show(){
  const d=data,stage=$('stage');
  if(!current){
    const text=d&&d.active?waitText(d):'No recording for this run.';
    if(shown!=='wait:'+text){shown='wait:'+text;stage.innerHTML=`<div class="empty">${esc(text)}</div>`}
    $('badge').style.display='none';return;
  }
  const phone=PHONES.includes(base(current)),key=(d.active?'live:':'rec:')+current;
  if(d.active){
    $('badge').textContent='Live';$('badge').className='pill live';$('badge').style.display='';
    const picture=phone&&!(current in d.streams);
    if(shown!==key){
      shown=key;
      if(phone){
        stage.innerHTML=device(current,`<div class="wait" id="pwait">Waiting for the first picture…</div><img id="frame" alt="${esc(nm(current))} screen" hidden>`);
      }else{
        stage.innerHTML=`<img id="frame" alt="The page being tested">`;
      }
      if(picture){$('url').textContent=nm(current);refreshPhone()}
    }
    if(picture)$('note').textContent='Updates every few seconds';
    else{paint();$('note').textContent=phone?'Live view of the phone':'Live view of the browser TestNinja is driving'}
  }else{
    const rec=d.recordings.find(r=>r.screen===current);
    $('badge').textContent='Recording';$('badge').className='pill';$('badge').style.display='';
    if(shown!==key){
      shown=key;
      const v=rec?`<video id="video" src="${esc(rec.url)}" controls playsinline preload="metadata"></video>`:'';
      stage.innerHTML=!rec?'<div class="empty">No recording for this screen.</div>':phone?device(current,v):v;
      video=$('video');
      if(video&&phone)video.addEventListener('loadedmetadata',()=>fit(video.videoWidth,video.videoHeight));
    }
    $('url').textContent=phone?nm(current):(d.previewUrl||'');$('note').textContent=EMBED?'':'Click a step to watch it';
  }
}
function paint(){
  const f=latest[current]||{};const img=$('frame');
  if(img&&f.img&&img.src!==f.img){
    img.onload=()=>{img.hidden=false;const w=$('pwait');if(w)w.remove();if(PHONES.includes(base(current)))fit(img.naturalWidth,img.naturalHeight)};
    img.src=f.img;
  }
  if(f.url)$('url').textContent=f.url;
}
// A phone's next picture loads off screen and replaces the shown one only once it is ready.
function refreshPhone(){
  const img=$('frame');if(!img||!current)return;
  const want=current,next=new Image();
  next.onload=()=>{
    if($('frame')!==img||current!==want)return;
    img.src=next.src;img.hidden=false;const w=$('pwait');if(w)w.remove();fit(next.naturalWidth,next.naturalHeight);
  };
  next.src=`/live/${RUN}/frame/${encodeURIComponent(want)}?k=${KEY}&t=${Date.now()}`;
}
function seek(screen,at){
  const b=base(screen),s=b&&['desktop','tablet','phone'].includes(b)?'chrome'+(plc(screen)?'@'+plc(screen):''):screen;
  if(s&&data.recordings.some(r=>r.screen===s)&&s!==current){current=s;video=null;render()}
  const v=$('video');if(v){v.currentTime=Math.max(0,at-0.5);v.play().catch(()=>{})}
}
setInterval(()=>{if(data&&data.active&&PHONES.includes(base(current))&&!(current in data.streams))refreshPhone()},2000);
setInterval(()=>{if(data&&data.active&&data.startedAt)$('clock').textContent='Duration '+clock((new Date()-new Date(data.startedAt))/1000)},1000);
poll();
</script></body></html>
"""


class RequestDetail(BaseModel):
    runId: str
    index: int = Field(ge=0, le=5000)


@router.post("/forge/jira/runs/request")
async def request_detail(body: RequestDetail,
                         ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """One request of a run's network log with its headers and bodies (secrets were masked in
    the sandbox before they were sent)."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select e.network -> %s from run_evidence e join runs r on r.id = e.run_id
               where r.id = %s and r.installation_id = %s""",
            (body.index, body.runId, ctx.installation_id))).fetchone()
    if not row or not row[0]:
        raise HTTPException(404, {"error": "Request not found"})
    return {"request": row[0]}
