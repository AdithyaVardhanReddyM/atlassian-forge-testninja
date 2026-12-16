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
        "select screen from run_frames where run_id = %s and at > now() - interval '2 minutes'",
        (run_id,))).fetchall()
    return [r[0] for r in rows]


async def feed(conn, run_id: str, after: int) -> dict | None:
    """What a live viewer needs: the run's state, new steps, where to watch each screen, and
    once it is over, the recordings."""
    row = await (await conn.execute(
        """select r.state, r.issue_key, r.ticket_summary, r.live, r.started_at, r.created_at,
                  r.finished_at, r.purpose, r.screens, r.viewport, r.summary, r.preview_url,
                  e.recording_path, e.recording_seconds, e.browser_recordings,
                  e.device_recordings, r.page_title
           from runs r left join run_evidence e on e.run_id = r.id where r.id = %s""",
        (run_id,))).fetchone()
    if not row:
        return None
    (state, issue_key, summary_text, live, started, created, finished, purpose, screens,
     viewport, summary, preview, rec_path, rec_seconds, browser_recs, device_recs,
     page_title) = row
    results = await (await conn.execute(
        """select position, criterion, status, screen from criterion_results where run_id = %s
           order by position""", (run_id,))).fetchall()
    active = state in ("queued", "running")
    out = {
        "state": state, "active": active, "purpose": purpose,
        "issueKey": None if (issue_key or "").startswith(("page:", "suite:")) else issue_key,
        "title": summary_text or page_title or "Test run", "summary": summary,
        "previewUrl": preview,
        "startedAt": (started or created).isoformat() if (started or created) else None,
        "finishedAt": finished.isoformat() if finished else None,
        "screens": screens or [viewport or "desktop"],
        "results": [{"position": p, "criterion": c[:300], "status": s, "screen": sc}
                    for p, c, s, sc in results],
        "steps": await steps_after(conn, run_id, after),
        "streams": (live or {}) if active else {},
        "frames": await _frames(conn, run_id) if active else [],
        "recordings": [],
    }
    if not active:
        recs = []
        if rec_path:
            recs.append({"screen": "chrome", "url": await launcher.signed_url(rec_path, 120),
                         "seconds": float(rec_seconds) if rec_seconds is not None else None})
        for r in (browser_recs or []) + (device_recs or []):
            recs.append({"screen": r.get("screen"), "seconds": r.get("seconds"),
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
.tabs{display:flex;gap:2px;padding:8px 10px 0;border-bottom:1px solid var(--line)}
.tab{font:600 13px Inter,sans-serif;border:0;background:none;padding:8px 12px;color:var(--muted);border-bottom:2px solid transparent;cursor:pointer}
.tab[aria-selected=true]{color:var(--fg);border-color:var(--fg)}
.bar{display:flex;align-items:center;gap:10px;padding:9px 12px;border-bottom:1px solid var(--line)}
.url{flex:1;min-width:0;height:28px;display:flex;align-items:center;padding:0 10px;border-radius:8px;background:var(--bg);color:var(--fg2);font:12px ui-monospace,SFMono-Regular,Menlo,monospace;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.stage{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;background:#f4f4f2;position:relative}
.stage img,.stage video{max-width:100%;max-height:100%;display:block}
.stage .phone img{max-height:calc(100vh - 220px);border-radius:28px;border:8px solid #1e1f21}
body.embed .stage .phone img{max-height:520px}
.empty{color:var(--muted);font-size:13px;text-align:center;padding:40px}
.foot{padding:8px 12px;color:var(--muted);font-size:12px;border-top:1px solid var(--line);display:flex;gap:10px;justify-content:space-between}
body.embed .card{border-radius:12px;height:100%}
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
const PHONES=['android','ios','safari'];
const ICON={action:'M5 3l14 9-6 1-3 6z',say:'M4 5h16v10H9l-5 4z',api:'M7 7h10M7 7l3-3M7 7l3 3M17 17H7m10 0l-3-3m3 3l-3 3',check:'M5 12l4 4L19 6',value:'M6 4h12v16l-6-4-6 4z',result:'M12 3a9 9 0 100 18 9 9 0 000-18z',screen:'M3 5h18v12H3zM8 21h8',page:'M6 3h9l4 4v14H6z',proposal:'M12 5v14M5 12h14',mismatch:'M12 4l9 16H3zM12 10v4M12 17v.5'};
let after=0,data=null,steps=[],current=null,sources={},latest={},follow=true,video=null,timer=null;
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const clock=s=>s==null?'':`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,'0')}`;
if($('follow'))$('follow').onclick=()=>{follow=!follow;$('follow').setAttribute('aria-pressed',follow);$('follow').textContent=follow?'Following live':'Follow live'};
async function poll(){
  try{
    const r=await fetch(`/live/${RUN}/feed?k=${KEY}&after=${after}`,{cache:'no-store'});
    if(r.ok){const d=await r.json();data=d;if(d.steps.length){steps=steps.concat(d.steps);after=d.steps[d.steps.length-1].seq}render()}
  }catch(e){}
  timer=setTimeout(poll,data&&!data.active?15000:1500);
}
function screensOf(d){
  if(!d)return[];
  if(!d.active)return d.recordings.map(r=>r.screen);
  return [...new Set([...Object.keys(d.streams),...d.frames])];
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
  $('tabs').innerHTML=screens.map(s=>`<button class="tab" role="tab" aria-selected="${s===current}" data-s="${s}">${esc(NAMES[s]||s)}</button>`).join('');
  $('tabs').querySelectorAll('.tab').forEach(b=>b.onclick=()=>{current=b.dataset.s;video=null;show()});
  $('tabs').style.display=screens.length>1?'flex':'none';
  connect(d);show();
  if(d.startedAt){const end=d.finishedAt?new Date(d.finishedAt):new Date();$('clock').textContent='Duration '+clock((end-new Date(d.startedAt))/1000)}
}
function renderSteps(d){
  const by={};for(const s of steps){(by[s.position??0]=by[s.position??0]||[]).push(s)}
  const pending=d.results.find(r=>r.status==='pending');
  const blocks=[];
  if(by[0])blocks.push(`<div class="crit">${by[0].map(stepHtml).join('')}</div>`);
  for(const r of d.results){
    const now=d.active&&pending&&pending.position===r.position;
    const cls=r.status==='pending'?(now?'now':''):r.status;
    blocks.push(`<div class="crit"><div class="chead"><span class="num ${cls}">${r.position}</span><span>${esc(r.criterion.split('\n')[0])}</span></div>${(by[r.position]||[]).map(stepHtml).join('')}</div>`);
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
function show(){
  const d=data,stage=$('stage');
  if(!current){stage.innerHTML=`<div class="empty">${d&&d.active?'Starting the browser…':'No recording for this run.'}</div>`;$('badge').style.display='none';return}
  const phone=PHONES.includes(current);
  if(d.active){
    $('badge').textContent='Live';$('badge').className='pill live';$('badge').style.display='';
    if(phone&&!(current in d.streams)){
      stage.innerHTML=`<div class="phone"><img id="frame" alt="${esc(NAMES[current])} screen"></div>`;
      $('frame').src=`/live/${RUN}/frame/${current}?k=${KEY}&t=${Date.now()}`;$('url').textContent=NAMES[current];
      $('note').textContent='Updates every few seconds';
    }else{
      stage.innerHTML=`<img id="frame" alt="The page being tested">`;paint();$('note').textContent='Live view of the browser TestNinja is driving';
    }
  }else{
    const rec=d.recordings.find(r=>r.screen===current);
    $('badge').textContent='Recording';$('badge').className='pill';
    stage.innerHTML=rec?`<div class="${phone?'phone':''}"><video id="video" src="${esc(rec.url)}" controls playsinline preload="metadata"></video></div>`:'<div class="empty">No recording for this screen.</div>';
    video=$('video');$('url').textContent=d.previewUrl||'';$('note').textContent=EMBED?'':'Click a step to watch it';
  }
}
function paint(){
  const f=latest[current]||{};const img=$('frame');
  if(img&&f.img){img.src=f.img}
  if(f.url)$('url').textContent=f.url;
}
function seek(screen,at){
  const s=screen&&['desktop','tablet','phone'].includes(screen)?'chrome':screen;
  if(s&&data.recordings.some(r=>r.screen===s)&&s!==current){current=s;render()}
  const v=$('video');if(v){v.currentTime=Math.max(0,at-0.5);v.play().catch(()=>{})}
}
setInterval(()=>{if(data&&data.active&&PHONES.includes(current)&&!(current in data.streams)){const img=$('frame');if(img)img.src=`/live/${RUN}/frame/${current}?k=${KEY}&t=${Date.now()}`}},2500);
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
