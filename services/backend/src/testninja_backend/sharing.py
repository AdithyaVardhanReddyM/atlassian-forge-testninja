"""Results for people outside Jira: read-only share links, and PDF and CSV exports.

A share link shows one work item's results (one run, or always the latest) to anyone who has
the link, until it expires or someone revokes it. Every visit is logged (a hash of the address,
never the address), and the panel shows how often and when the link was opened. The token is
shown once; only its hash is stored.

An export is a file download: the panel asks for it and gets a link that works for ten minutes.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import html
import io
import logging
import secrets
import time
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated, Literal

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from . import db, launcher
from .forge_auth import ForgeContext, forge_context
from .media import ICONS, WORDS
from .secrets_box import _root

log = logging.getLogger("testninja.sharing")
router = APIRouter()

EXPORT_MINUTES = 10


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@lru_cache(maxsize=1)
def _key() -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"testninja-export-v1",
                info=b"exports").derive(_root())


def _sign(text: str) -> str:
    mac = hmac.new(_key(), text.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")[:32]


def public_url() -> str:
    from .previews import public_url as base
    return base()


def export_url(run_id: str, fmt: str, minutes: int = EXPORT_MINUTES) -> str:
    until = int(time.time()) + minutes * 60
    return f"{public_url()}/export/{run_id}.{fmt}?e={until}&k={_sign(f'{run_id}.{fmt}.{until}')}"


# ---------------------------------------------------------------- reading a run for others

async def run_for_others(conn, run_id: str) -> dict:
    """A run with what an outside reader may see: no costs, no account names."""
    cur = await conn.execute(
        """select r.id, r.issue_key, r.ticket_summary, r.commit_sha, r.preview_url, r.state,
                  r.summary, r.created_at, r.finished_at, r.repository, r.pull_request,
                  r.screens, r.viewport, r.preset_name, i.site_url, r.app_builds
           from runs r join installations i using (installation_id) where r.id = %s""",
        (run_id,))
    row = await cur.fetchone()
    if not row:
        raise HTTPException(404)
    run = dict(zip([c.name for c in cur.description], row))
    cur = await conn.execute(
        """select position, criterion, status, expected, observed, blocker, screen, steps,
                  screenshot_path, started_at_s, override_reason
           from criterion_results where run_id = %s order by position""", (run_id,))
    run["results"] = [dict(zip([c.name for c in cur.description], r))
                      for r in await cur.fetchall()]
    ev = await (await conn.execute(
        """select coalesce(recording_path, side_by_side_path,
                           device_recordings -> 0 ->> 'path'), console_errors
           from run_evidence where run_id = %s""",
        (run_id,))).fetchone()
    run["recording_path"] = ev[0] if ev else None
    run["console_errors"] = (ev[1] if ev else None) or []
    return run


def _plain(text: str | None) -> str:
    return (text or "").replace("**", "").replace("`", "")


# ---------------------------------------------------------------- share links (Forge routes)

class ShareRequest(BaseModel):
    issueKey: str
    runId: str | None = None                 # None: always the latest run
    days: int = Field(default=7, ge=1, le=90)


@router.post("/forge/jira/share/create")
async def create_share(body: ShareRequest,
                       ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    token = "tns_" + secrets.token_urlsafe(24)
    async with db.pool.connection() as conn:
        if body.runId:
            ok = await (await conn.execute(
                "select 1 from runs where id = %s and installation_id = %s and issue_key = %s",
                (body.runId, ctx.installation_id, body.issueKey))).fetchone()
            if not ok:
                raise HTTPException(404, {"error": "Run not found"})
        await conn.execute(
            """insert into share_links (installation_id, issue_key, run_id, token_hash, hint,
                                        created_by, expires_at)
               values (%s, %s, %s, %s, %s, %s, now() + make_interval(days => %s))""",
            (ctx.installation_id, body.issueKey, body.runId, _hash(token), token[-4:],
             ctx.account_id, body.days))
        links = await list_links(conn, ctx.installation_id, body.issueKey)
    return {"url": f"{public_url()}/share/{token}", "links": links}


async def list_links(conn, installation_id: str, issue_key: str) -> list[dict]:
    rows = await (await conn.execute(
        """select l.id, l.run_id, l.hint, l.created_by, l.created_at, l.expires_at, l.revoked_at,
                  count(v.link_id), max(v.viewed_at)
           from share_links l left join share_views v on v.link_id = l.id
           where l.installation_id = %s and l.issue_key = %s
           group by l.id order by l.created_at desc limit 20""",
        (installation_id, issue_key))).fetchall()
    now = datetime.now(UTC)
    out = []
    for i, run, hint, by, at, until, revoked, views, last in rows:
        out.append({"id": str(i), "runId": str(run) if run else None, "hint": hint,
                    "createdBy": by, "createdAt": at.isoformat(), "expiresAt": until.isoformat(),
                    "active": revoked is None and until > now,
                    "revokedAt": revoked.isoformat() if revoked else None,
                    "views": views, "lastViewedAt": last.isoformat() if last else None})
    return out


class IssueRef(BaseModel):
    issueKey: str


@router.post("/forge/jira/share/list")
async def share_list(body: IssueRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        return {"links": await list_links(conn, ctx.installation_id, body.issueKey)}


class LinkRef(BaseModel):
    id: str
    issueKey: str


@router.post("/forge/jira/share/revoke")
async def share_revoke(body: LinkRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        await conn.execute(
            """update share_links set revoked_at = now() where id = %s and installation_id = %s
               and revoked_at is null""", (body.id, ctx.installation_id))
        return {"links": await list_links(conn, ctx.installation_id, body.issueKey)}


class ExportRequest(BaseModel):
    runId: str
    format: Literal["pdf", "csv"]


@router.post("/forge/jira/export")
async def export_link(body: ExportRequest,
                      ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        ok = await (await conn.execute(
            "select 1 from runs where id = %s and installation_id = %s",
            (body.runId, ctx.installation_id))).fetchone()
    if not ok:
        raise HTTPException(404, {"error": "Run not found"})
    return {"url": export_url(body.runId, body.format)}


# ---------------------------------------------------------------- the public pages

@router.get("/share/{token}", response_class=HTMLResponse)
async def share_page(token: str, request: Request) -> HTMLResponse:
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select id, installation_id, issue_key, run_id from share_links
               where token_hash = %s and revoked_at is null and expires_at > now()""",
            (_hash(token),))).fetchone()
        if not row:
            return HTMLResponse(_gone(), status_code=404, headers=_headers())
        link_id, installation_id, issue_key, run_id = row
        if not run_id:
            latest = await (await conn.execute(
                """select id from runs where installation_id = %s and issue_key = %s
                   and purpose = 'test' order by created_at desc limit 1""",
                (installation_id, issue_key))).fetchone()
            if not latest:
                return HTMLResponse(_gone("This work item has no test results yet."),
                                    status_code=404, headers=_headers())
            run_id = latest[0]
        visitor = hashlib.sha256(
            f"{request.client.host if request.client else ''}|{link_id}".encode()).hexdigest()[:16]
        await conn.execute(
            "insert into share_views (link_id, visitor, user_agent) values (%s, %s, %s)",
            (link_id, visitor, (request.headers.get("user-agent") or "")[:200]))
        run = await run_for_others(conn, str(run_id))
    video = await launcher.signed_url(run["recording_path"], 120)
    shots = {r["position"]: await launcher.signed_url(r["screenshot_path"], 120)
             for r in run["results"] if r.get("screenshot_path")}
    return HTMLResponse(render_page(run, video, shots, pdf=export_url(str(run_id), "pdf", 120)),
                        headers=_headers())


def _headers() -> dict:
    return {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "X-Robots-Tag": "noindex", "X-Frame-Options": "DENY"}


def _gone(text: str = "This link has expired or was turned off.") -> str:
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=robots "
            f"content=noindex><title>TestNinja</title><style>body{{font:15px/1.5 system-ui;"
            f"color:#1e1f21;display:grid;place-items:center;min-height:90vh}}</style></head>"
            f"<body><p>{html.escape(text)} Ask the person who shared it for a new one.</p>"
            f"</body></html>")


def _md(text: str | None) -> str:
    """The tester's short Markdown (quotes, `code`, **bold**, "- " lists) as safe HTML."""
    import re
    out = []
    for line in (text or "").splitlines():
        s = html.escape(line)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        out.append(("<li>" + s[2:] + "</li>") if line.startswith("- ") else s + "<br>")
    joined = "".join(out)
    return joined.replace("<li>", "<ul><li>", 1) + "</ul>" if "<li>" in joined else joined


def _clock(seconds) -> str:
    s = int(float(seconds or 0))
    return f"{s // 60}:{s % 60:02d}"


def render_page(run: dict, video: str | None, shots: dict, pdf: str | None = None) -> str:
    e = html.escape
    key = run["issue_key"]
    title = f"{key}: {run['ticket_summary']}" if run.get("ticket_summary") else key
    when = (run.get("finished_at") or run["created_at"]).strftime("%d %b %Y, %H:%M UTC")
    from .builds import describe
    meta = [f"Tested {e(when)}"]
    if run.get("preview_url"):
        meta.append(f'on <a href="{e(run["preview_url"])}">{e(run["preview_url"])}</a>')
    if run.get("app_builds"):
        meta.append(f"on {e(describe(run['app_builds']))}")
    if run.get("commit_sha"):
        meta.append(f"commit <code>{e(run['commit_sha'][:7])}</code>")
    if run.get("pull_request"):
        meta.append(f"pull request #{e(str(run['pull_request']))}")
    rows = []
    for r in run["results"]:
        detail = []
        if r.get("steps"):
            detail.append("<div class=label>Steps</div><ol>" + "".join(
                f"<li>{_md(s)}</li>" for s in r["steps"]) + "</ol>")
        if r.get("expected"):
            detail.append(f"<div class=label>Expected</div><div>{_md(r['expected'])}</div>")
        seen = r.get("observed") or r.get("blocker")
        if seen:
            detail.append(f"<div class=label>What happened</div><div>{_md(seen)}</div>")
        if r.get("override_reason"):
            detail.append(f"<div class=label>Accepted because</div>"
                          f"<div>{_md(r['override_reason'])}</div>")
        if shots.get(r["position"]):
            detail.append(f'<img alt="Screenshot after checking criterion {r["position"]}" '
                          f'loading=lazy src="{e(shots[r["position"]])}">')
        at = r.get("started_at_s")
        jump = (f'<button class=jump data-at="{float(at)}">Watch from {_clock(at)}</button>'
                if at is not None and video else "")
        screen = (f' <span class=tag>{e(r["screen"])}</span>'
                  if r.get("screen") and len(run.get("screens") or []) > 1 else "")
        rows.append(
            f'<details class=row {"open" if r["status"] in ("failed", "could_not_verify") else ""}>'
            f'<summary><span class=mark>{ICONS.get(r["status"], "")}</span>'
            f'<span class=text><b>{r["position"]}.</b> {e(_plain(r["criterion"]))}{screen}</span>'
            f'<span class=status>{e(WORDS.get(r["status"], r["status"]))}</span></summary>'
            f'<div class=detail>{"".join(detail)}{jump}</div></details>')
    player = (f'<div class=card><video id=v controls playsinline preload=metadata '
              f'src="{e(video)}"></video></div>' if video else "")
    pdf_link = f'<a href="{e(pdf)}">Download PDF</a>' if pdf else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{e(title)} · TestNinja results</title>
<style>
  :root {{ --bg:#f9f8f8; --card:#fff; --border:#edeae9; --text:#1e1f21; --muted:#6d6e6f;
          --accent:#c4420a; --link:#2f5bb7; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg:#1e1f21; --card:#2a2b2d; --border:#3a3b3d; --text:#f5f4f3; --muted:#a2a0a2;
            --accent:#f1773f; --link:#8fb2f5; }} }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--text);
         font:14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  main {{ max-width:960px; margin:0 auto; padding:28px 20px 48px; }}
  h1 {{ font-size:20px; margin:0 0 4px; }}
  .brand {{ color:var(--accent); font-weight:600; margin-right:8px; }}
  .sub {{ color:var(--muted); font-size:13px; }}
  .summary {{ font-size:16px; font-weight:600; margin:18px 0; }}
  a {{ color:var(--link); text-decoration:none; }} a:hover {{ text-decoration:underline; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px;
          overflow:hidden; margin-bottom:16px; }}
  video {{ display:block; width:100%; background:#000; }}
  .row {{ background:var(--card); border:1px solid var(--border); border-radius:12px;
         margin-bottom:8px; }}
  summary {{ display:flex; gap:10px; padding:12px 14px; cursor:pointer; list-style:none; }}
  summary::-webkit-details-marker {{ display:none; }}
  .mark {{ flex:none; width:20px; }} .text {{ flex:1; }}
  .status {{ flex:none; color:var(--muted); font-size:13px; }}
  .tag {{ font-size:12px; color:var(--muted); border:1px solid var(--border); border-radius:6px;
         padding:0 6px; margin-left:6px; }}
  .detail {{ padding:0 14px 14px 44px; }}
  .label {{ font-size:12px; font-weight:600; color:var(--muted); margin-top:10px; }}
  .detail img {{ display:block; max-width:100%; border:1px solid var(--border);
                border-radius:8px; margin-top:12px; }}
  ol, ul {{ margin:4px 0; padding-left:20px; }}
  code {{ font:12.5px ui-monospace, Menlo, monospace; background:var(--bg); padding:1px 4px;
         border-radius:4px; }}
  .jump {{ margin-top:12px; font:inherit; font-size:13px; border:1px solid var(--border);
          background:var(--card); color:var(--text); border-radius:8px; padding:5px 10px;
          cursor:pointer; }}
  footer {{ margin-top:24px; color:var(--muted); font-size:12px; display:flex;
           justify-content:space-between; gap:12px; flex-wrap:wrap; }}
</style></head>
<body><main>
<h1><span class="brand">TestNinja</span>{e(title)}</h1>
<div class="sub">{', '.join(meta)}</div>
<div class="summary">{e(run.get('summary') or '')}</div>
{player}
{''.join(rows)}
<footer><span>Shared read-only from Jira. Recordings and screenshots load through links that
expire after two hours; reload the page to renew them.</span>{pdf_link}</footer>
</main>
<script>
  const v = document.getElementById('v');
  for (const b of document.querySelectorAll('.jump')) b.addEventListener('click', () => {{
    if (!v) return; v.currentTime = parseFloat(b.dataset.at); v.play();
    v.scrollIntoView({{behavior: 'smooth', block: 'center'}});
  }});
</script>
</body></html>"""


@router.get("/export/{name}")
async def export_file(name: str, e: int = 0, k: str = "") -> Response:
    run_id, _, fmt = name.rpartition(".")
    if fmt not in ("pdf", "csv") or e < time.time() or not hmac.compare_digest(
            k, _sign(f"{run_id}.{fmt}.{e}")):
        raise HTTPException(404)
    async with db.pool.connection() as conn:
        run = await run_for_others(conn, run_id)
    stamp = (run.get("finished_at") or run["created_at"]).strftime("%Y-%m-%d")
    filename = f"testninja-{run['issue_key']}-{stamp}.{fmt}"
    if fmt == "csv":
        data, kind = to_csv(run).encode("utf-8-sig"), "text/csv; charset=utf-8"
    else:
        data, kind = await to_pdf(run), "application/pdf"
    return Response(data, media_type=kind, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store"})


def to_csv(run: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Work item", "Criterion number", "Criterion", "Result", "Screen", "Expected",
                "What happened", "Accepted because", "Steps", "Commit", "Preview", "Tested at"])
    when = (run.get("finished_at") or run["created_at"]).isoformat()
    for r in run["results"]:
        w.writerow([run["issue_key"], r["position"], _plain(r["criterion"]),
                    WORDS.get(r["status"], r["status"]), r.get("screen") or run["viewport"],
                    _plain(r.get("expected")), _plain(r.get("observed") or r.get("blocker")),
                    _plain(r.get("override_reason")),
                    " / ".join(_plain(s) for s in (r.get("steps") or [])),
                    run.get("commit_sha") or "", run["preview_url"], when])
    return buf.getvalue()


LATIN = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'",
                       "–": "-", "—": "-", "…": "...", "→": "->",
                       "×": "x", "•": "-", " ": " "})


def _latin(text: str | None) -> str:
    return _plain(text).translate(LATIN).encode("latin-1", "replace").decode("latin-1")


async def to_pdf(run: dict) -> bytes:
    """A printable report: summary, a table of results, then the details of every check that
    did not pass, with its screenshot."""
    from fpdf import FPDF
    shots = {}
    async with httpx.AsyncClient(timeout=20) as http:
        for r in run["results"]:
            if r.get("screenshot_path") and r["status"] not in ("passed",):
                url = await launcher.signed_url(r["screenshot_path"], 10)
                try:
                    res = await http.get(url)
                    if res.status_code == 200:
                        shots[r["position"]] = res.content
                except Exception:
                    log.info("screenshot for the PDF failed", exc_info=True)
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(196, 66, 10)
    pdf.cell(0, 6, "TESTNINJA TEST REPORT", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(30, 31, 33)
    pdf.set_font("Helvetica", "B", 16)
    title = f"{run['issue_key']}: {run.get('ticket_summary') or ''}"
    pdf.multi_cell(0, 8, _latin(title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(109, 110, 111)
    when = (run.get("finished_at") or run["created_at"]).strftime("%d %b %Y, %H:%M UTC")
    from .builds import where_tested
    meta = f"Tested {when} on {where_tested(run.get('preview_url'), run.get('app_builds'))}"
    if run.get("commit_sha"):
        meta += f", commit {run['commit_sha'][:7]}"
    if run.get("pull_request"):
        meta += f", pull request #{run['pull_request']} in {run.get('repository') or ''}"
    pdf.multi_cell(0, 5, _latin(meta), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_text_color(30, 31, 33)
    pdf.set_font("Helvetica", "B", 12)
    pdf.multi_cell(0, 6, _latin(run.get("summary") or ""), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", "", 9)
    with pdf.table(col_widths=(8, 112, 34, 26), text_align=("LEFT", "LEFT", "LEFT", "LEFT"),
                   line_height=5, borders_layout="HORIZONTAL_LINES") as table:
        head = table.row()
        for h in ("#", "Criterion", "Result", "Screen"):
            head.cell(h)
        for r in run["results"]:
            row = table.row()
            row.cell(str(r["position"]))
            row.cell(_latin(r["criterion"]))
            row.cell(WORDS.get(r["status"], r["status"]))
            row.cell(_latin(r.get("screen") or run["viewport"]))
    problems = [r for r in run["results"] if r["status"] != "passed"]
    for r in problems:
        pdf.ln(4)
        if pdf.get_y() > 230:
            pdf.add_page()
        pdf.set_font("Helvetica", "B", 11)
        pdf.multi_cell(0, 6, _latin(f"{r['position']}. {r['criterion']} "
                                    f"({WORDS.get(r['status'], r['status'])})"),
                       new_x="LMARGIN", new_y="NEXT")
        for label, text in (("Steps", "\n".join(f"{i}. {s}" for i, s in
                                                 enumerate(r.get("steps") or [], 1))),
                            ("Expected", r.get("expected")),
                            ("What happened", r.get("observed") or r.get("blocker")),
                            ("Accepted because", r.get("override_reason"))):
            if not text:
                continue
            pdf.set_font("Helvetica", "B", 8)
            pdf.set_text_color(109, 110, 111)
            pdf.cell(0, 5, label.upper(), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 9)
            pdf.set_text_color(30, 31, 33)
            pdf.multi_cell(0, 5, _latin(text), new_x="LMARGIN", new_y="NEXT")
        if r["position"] in shots:
            try:
                pdf.ln(2)
                if pdf.get_y() > 200:
                    pdf.add_page()
                pdf.image(io.BytesIO(shots[r["position"]]), w=150)
            except Exception:
                log.info("could not place a screenshot", exc_info=True)
    pdf.ln(6)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(109, 110, 111)
    stamp = datetime.now(UTC).strftime("%d %b %Y %H:%M UTC")
    pdf.multi_cell(0, 4, _latin(f"Exported {stamp}. The recording is in the TestNinja panel on "
                                f"{run['issue_key']}."), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())

