"""Screenshots, clips and the recording, for the pull request comment.

GitHub and Bitbucket show a picture in a comment by fetching its address, without signing in,
so the comment links here: each address carries an HMAC of the run and the file, and is served
only while the team's setting allows pictures for that repository. The setting
(`installations.pr_media`) is "private" by default: pictures and the recording link appear on
private repositories only, because on a public repository anyone can open them. "always" and
"never" are the other choices.

The recording itself is never public: /watch shows a player page and signs a link to the video
for an hour each time it is opened.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html
import json
import logging
import re
from functools import lru_cache

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, Response

from . import db, launcher
from .secrets_box import _root

log = logging.getLogger(__name__)
router = APIRouter()

MEDIA_CHOICES = ("private", "always", "never")
NAME = re.compile(r"^criterion-(\d{1,3})\.(png|gif)$")
TYPES = {"png": "image/png", "gif": "image/gif"}


@lru_cache(maxsize=1)
def _key() -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"testninja-media-v1",
                info=b"pull-request-media").derive(_root())


def sign(run_id: str, name: str) -> str:
    mac = hmac.new(_key(), f"{run_id}/{name}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")[:32]


def media_url(run_id: str, name: str) -> str:
    from .previews import public_url
    return f"{public_url()}/media/{run_id}/{name}?k={sign(str(run_id), name)}"


# Recording links come in two kinds. One posted in a pull request comment (or the Bitbucket
# card) follows the team's picture setting, because on a public repository anyone can read it.
# One posted in Jira, Confluence or a customer reply is signed with its own name and opens for
# whoever has it, like the rest of what TestNinja writes there: runs with no pull request too.
WATCH_PR, WATCH = "watch", "watch-in"


def watch_url(run_id: str, position: int | None = None, screen: str | None = None, *,
              for_pr: bool = False) -> str:
    from .previews import public_url
    name = WATCH_PR if for_pr else WATCH
    url = f"{public_url()}/watch/{run_id}?k={sign(str(run_id), name)}"
    return url + (f"&c={position}" if position else "") + (f"&s={screen}" if screen else "")


def has_recording(run: dict | None) -> bool:
    """Whether a run (as load_run gives it) has a video to watch: the browser's recording or
    a phone's screen recording."""
    ev = (run or {}).get("evidence") or {}
    return bool(ev.get("recordingSeconds") or ev.get("deviceRecordings"))


def allowed(setting: str | None, repo_private: bool | None) -> bool:
    """Whether pictures may go in this repository's comments. An unknown visibility counts as
    public."""
    setting = setting or "private"
    if setting == "always":
        return True
    return setting == "private" and repo_private is True


async def _run_for(conn, run_id: str, key: str, name: str) -> dict:
    """The run a signed address is for. Pull request media (`name` signed for a pull request)
    also needs the team's picture setting to allow it; a link signed for Jira does not."""
    inside = name == WATCH_PR and hmac.compare_digest(key or "", sign(run_id, WATCH))
    if not inside and not hmac.compare_digest(key or "", sign(run_id, name)):
        raise HTTPException(404)
    try:
        cur = await conn.execute(
            """select r.id, r.issue_key, r.ticket_summary, r.commit_sha, r.preview_url,
                      p.repo_private, p.html_url, p.host, p.repo_full_name, p.pr_number,
                      i.pr_media, i.site_url
               from runs r left join pull_requests p on p.id = r.pull_request_id
               left join installations i on i.installation_id = r.installation_id
               where r.id = %s""", (run_id,))
    except Exception as err:  # a malformed id is not found
        raise HTTPException(404) from err
    row = await cur.fetchone()
    if not row:
        raise HTTPException(404)
    run = dict(zip([c.name for c in cur.description], row))
    if not inside and not allowed(run["pr_media"], run["repo_private"]):
        raise HTTPException(404)
    return run


def _read(path: str) -> bytes:
    return launcher._bucket().blob(path).download_as_bytes()


@router.get("/media/{run_id}/{name}")
async def media(run_id: str, name: str, k: str = "") -> Response:
    m = NAME.match(name)
    if not m:
        raise HTTPException(404)
    position, ext = int(m.group(1)), m.group(2)
    column = "screenshot_path" if ext == "png" else "clip_path"
    async with db.pool.connection() as conn:
        await _run_for(conn, run_id, k, name)
        row = await (await conn.execute(
            f"select {column} from criterion_results where run_id = %s and position = %s",
            (run_id, position))).fetchone()
    if not row or not row[0]:
        raise HTTPException(404)
    try:
        data = await asyncio.to_thread(_read, row[0])
    except Exception as err:
        log.warning("could not read %s: %s", row[0], err)
        raise HTTPException(404) from err
    return Response(data, media_type=TYPES[ext],
                    headers={"Cache-Control": "public, max-age=86400"})


ICONS = {"passed": "✅", "failed": "❌", "could_not_verify": "⚠️", "not_tested": "➖",
         "overridden": "☑️", "pending": "⏳"}
WORDS = {"passed": "Passed", "failed": "Failed", "could_not_verify": "Could not verify",
         "not_tested": "Not tested", "overridden": "Accepted", "pending": "Not reached"}


def _clock(seconds: float | None) -> str:
    s = int(seconds or 0)
    return f"{s // 60}:{s % 60:02d}"


@router.get("/watch/{run_id}", response_class=HTMLResponse)
async def watch(run_id: str, k: str = "", c: int | None = None,
                s: str | None = None) -> HTMLResponse:
    """A player for the run's recording, with a chapter per criterion. A run on phones has one
    recording per phone: `s` (android, ios) or the chosen criterion picks which one plays."""
    async with db.pool.connection() as conn:
        run = await _run_for(conn, run_id, k, WATCH_PR)
        ev = await (await conn.execute(
            """select recording_path, coalesce(device_recordings, '[]'::jsonb)
               from run_evidence where run_id = %s""", (run_id,))).fetchone()
        rows = await (await conn.execute(
            """select position, criterion, status, started_at_s, screen from criterion_results
               where run_id = %s order by position""", (run_id,))).fetchall()
    phones = {rec["screen"]: rec for rec in ((ev[1] if ev else None) or []) if rec.get("path")}
    picked = s if s in phones else next((sc for p, _, _, _, sc in rows if p == c), None)
    if picked not in phones:
        picked = None if ev and ev[0] else next(iter(phones), None)
    path = phones[picked]["path"] if picked else (ev[0] if ev else None)
    video = await launcher.signed_url(path, 120) if path else None
    if not video:
        raise HTTPException(404)
    chapters = [{"position": p, "criterion": t, "status": st,
                 "at": float(a) if a is not None else None}
                for p, t, st, a, sc in rows
                if (sc == picked if picked else sc not in phones)]
    start = next((ch["at"] for ch in chapters if ch["position"] == c and ch["at"] is not None),
                 0.0)
    tabs = []
    if phones:
        names = {"android": "Android", "ios": "iPhone"}
        options = ([(None, "Web")] if ev and ev[0] else []) + \
            [(sc, names.get(sc, sc)) for sc in sorted(phones)]
        pr = not hmac.compare_digest(k or "", sign(run_id, WATCH))
        tabs = [(name, watch_url(run_id, screen=sc, for_pr=pr) if sc
                 else watch_url(run_id, for_pr=pr), sc == picked)
                for sc, name in options]
    return HTMLResponse(_page(run, video, chapters, start, c, tabs),
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                 "X-Robots-Tag": "noindex"})


def _page(run: dict, video: str, chapters: list[dict], start: float, current: int | None,
          tabs: list[tuple[str, str, bool]] | None = None) -> str:
    e = html.escape
    key = run.get("issue_key") or ""
    title = f"{key}: {run['ticket_summary']}" if run.get("ticket_summary") else key
    jira = f"{run['site_url'].rstrip('/')}/browse/{key}" if run.get("site_url") and key else None
    pr = run.get("html_url")
    links = []
    if jira:
        links.append(f'<a href="{e(jira)}">Open {e(key)} in Jira</a>')
    if pr:
        links.append(f'<a href="{e(pr)}">Pull request #{e(str(run.get("pr_number") or ""))}</a>')
    items = []
    for ch in chapters:
        at = ch["at"]
        cls = "chapter" + (" current" if ch["position"] == current else "")
        attr = f'data-at="{at}"' if at is not None else "disabled"
        items.append(
            f'<button class="{cls}" {attr}><span class="mark">{ICONS.get(ch["status"], "")}</span>'
            f'<span class="text"><b>{ch["position"]}.</b> {e(ch["criterion"])}</span>'
            f'<span class="meta">{e(WORDS.get(ch["status"], ch["status"]))}'
            f'{" · " + _clock(at) if at is not None else ""}</span></button>')
    commit = (run.get("commit_sha") or "")[:7]
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{e(title)} · TestNinja recording</title>
<style>
  :root {{ --bg:#f9f8f8; --card:#fff; --border:#edeae9; --text:#1e1f21; --muted:#6d6e6f;
          --accent:#c4420a; --link:#2f5bb7; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg:#1e1f21; --card:#2a2b2d; --border:#3a3b3d; --text:#f5f4f3; --muted:#a2a0a2;
            --accent:#f1773f; --link:#8fb2f5; }} }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--text);
         font:14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  main {{ max-width:1040px; margin:0 auto; padding:24px 20px 40px; }}
  header {{ display:flex; justify-content:space-between; align-items:baseline; gap:16px;
           flex-wrap:wrap; margin-bottom:16px; }}
  h1 {{ font-size:18px; font-weight:600; margin:0; }}
  .brand {{ color:var(--accent); font-weight:600; margin-right:8px; }}
  .sub {{ color:var(--muted); font-size:13px; }}
  a {{ color:var(--link); text-decoration:none; }} a:hover {{ text-decoration:underline; }}
  .links a + a {{ margin-left:16px; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:10px;
          overflow:hidden; }}
  video {{ display:block; width:100%; background:#000; }}
  .chapters {{ margin-top:16px; padding:6px; }}
  .chapter {{ display:flex; width:100%; gap:10px; align-items:flex-start; text-align:left;
             background:none; border:0; border-radius:8px; padding:10px 12px; color:inherit;
             font:inherit; cursor:pointer; }}
  .chapter:hover:not([disabled]) {{ background:var(--bg); }}
  .chapter[disabled] {{ cursor:default; opacity:.7; }}
  .chapter.current {{ box-shadow: inset 3px 0 0 var(--accent); }}
  .chapter:focus-visible {{ outline:2px solid var(--accent); outline-offset:1px; }}
  .mark {{ flex:none; width:20px; }}
  .text {{ flex:1; }}
  .meta {{ flex:none; color:var(--muted); font-size:13px; white-space:nowrap; }}
  .tabs {{ display:flex; gap:6px; margin-bottom:12px; }}
  .tab {{ border:1px solid var(--border); border-radius:8px; padding:4px 12px; color:var(--text);
         background:var(--card); }}
  .tab.on {{ border-color:var(--text); font-weight:600; }}
  video {{ max-height:78vh; }}
</style></head>
<body><main>
<header>
  <div><h1><span class="brand">TestNinja</span>{e(title)}</h1>
  <div class="sub">Recording of the test run on commit <code>{e(commit)}</code></div></div>
  <div class="links">{''.join(links)}</div>
</header>
{('<nav class="tabs">' + "".join(f'<a class="tab{" on" if on else ""}" href="{e(url)}">{e(name)}</a>' for name, url, on in tabs) + "</nav>") if tabs else ""}
<div class="card"><video id="v" controls playsinline preload="metadata"
  src="{e(video)}#t={start:.1f}"></video></div>
<div class="card chapters">{''.join(items)}</div>
</main>
<script>
  const v = document.getElementById('v');
  const start = {json.dumps(start)};
  v.addEventListener('loadedmetadata', () => {{ if (start) v.currentTime = start; }}, {{ once: true }});
  for (const b of document.querySelectorAll('.chapter[data-at]')) {{
    b.addEventListener('click', () => {{
      document.querySelectorAll('.chapter').forEach((x) => x.classList.remove('current'));
      b.classList.add('current');
      v.currentTime = parseFloat(b.dataset.at); v.play();
    }});
  }}
</script>
</body></html>"""
