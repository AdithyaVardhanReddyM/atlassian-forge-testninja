"""Visual changes and accessibility of the pages a run visited.

The runner checks them (runner pages.py): after the criteria, each page the tester was on is
opened again on the preview and on the address it is compared with, screenshotted, compared, and
audited for accessibility (axe-core, against the team's WCAG level). This module:

- tells the runner what to check (`runner_checks`) and which address to compare with
  (`/runner/runs/{id}/compare`): the pull request's target branch preview, or the team's
  comparison address (the staging address when none is set);
- keeps what the runner found (`page_checks`) and shows it to the results view (`for_run`),
  with a summary per run;
- records a person's call on a visual change (accept it as the new look, or reject it);
- drafts and creates a Jira bug for an accessibility issue, with the elements and how to fix it;
- holds the settings (on or off, the WCAG level, the comparison address, the merge rule).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, launcher
from .accounts import require_settings
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens
from .runs import runner_auth

log = logging.getLogger("testninja.pagechecks")
router = APIRouter()

# The team's WCAG level: its name and the axe-core tags that select its rules.
STANDARDS = {
    "wcag22aa": ("WCAG 2.2 AA", "wcag2a,wcag2aa,wcag21a,wcag21aa,wcag22aa"),
    "wcag21aa": ("WCAG 2.1 AA", "wcag2a,wcag2aa,wcag21a,wcag21aa"),
    "wcag21a": ("WCAG 2.1 A", "wcag2a,wcag21a"),
}
SEVERITIES = ("critical", "serious", "moderate", "minor")
# What "block" means for the merge rule: these severities, new in a pull request, need a reason
# to approve (like a failure new in the pull request).
GATE_SEVERITIES = ("critical", "serious")


# ---------------------------------------------------------------- settings

async def settings(conn, installation_id: str) -> dict:
    row = await (await conn.execute(
        """select visual_checks, a11y_checks, a11y_standard, compare_address, a11y_gate,
                  check_address, ui_review, l10n_review
           from installations where installation_id = %s""",
        (installation_id,))).fetchone()
    if not row:
        return {"visual": True, "a11y": True, "standard": "wcag22aa", "compareAddress": None,
                "gate": "report", "stagingAddress": None, "uiReview": True, "l10n": "auto"}
    return {"visual": bool(row[0]), "a11y": bool(row[1]),
            "standard": row[2] if row[2] in STANDARDS else "wcag22aa",
            "compareAddress": row[3], "gate": row[4] or "report", "stagingAddress": row[5],
            "uiReview": row[6] is not False,
            "l10n": row[7] if row[7] in ("auto", "always", "off") else "auto"}


def view(s: dict) -> dict:
    return {**s, "standards": [{"value": k, "label": v[0]} for k, v in STANDARDS.items()]}


@router.post("/forge/settings/checks")
async def checks_get(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        return view(await settings(conn, ctx.installation_id))


class ChecksSettings(BaseModel):
    visual: bool
    a11y: bool
    standard: Literal["wcag22aa", "wcag21aa", "wcag21a"] = "wcag22aa"
    compareAddress: str | None = Field(default=None, max_length=500)
    gate: Literal["report", "block_new_serious"] = "report"
    uiReview: bool = True
    l10n: Literal["auto", "always", "off"] = "auto"


@router.post("/forge/settings/checks/save")
async def checks_save(body: ChecksSettings,
                      ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    address = (body.compareAddress or "").strip().rstrip("/") or None
    if address and not address.startswith(("https://", "http://")):
        raise HTTPException(400, {"error": "Write the address with https://, for example "
                                           "https://staging.example.com."})
    from .runs import upsert_installation
    await upsert_installation(ctx)
    async with db.pool.connection() as conn:
        await conn.execute(
            """update installations set visual_checks = %s, a11y_checks = %s,
                      a11y_standard = %s, compare_address = %s, a11y_gate = %s,
                      ui_review = %s, l10n_review = %s
               where installation_id = %s""",
            (body.visual, body.a11y, body.standard, address, body.gate, body.uiReview,
             body.l10n, ctx.installation_id))
        return view(await settings(conn, ctx.installation_id))


async def runner_checks(conn, installation_id: str, purpose: str, preview: str | None) -> dict | None:
    """What the runner checks on the pages it visits, or None. Only test runs on a web preview."""
    if purpose != "test" or not preview:
        return None
    s = await settings(conn, installation_id)
    if not (s["visual"] or s["a11y"] or s["uiReview"] or s["l10n"] != "off"):
        return None
    name, tags = STANDARDS[s["standard"]]
    # UI review and localization (runner review.py) look at the same visited pages.
    return {"visual": s["visual"], "a11y": s["a11y"], "tags": tags, "standard": name,
            "compare": s["visual"] or s["a11y"], "ui": s["uiReview"], "l10n": s["l10n"]}


# ---------------------------------------------------------------- the compared address

async def resolve_compare(conn, run_id: str) -> dict:
    """The address a run's pages are compared with: the pull request's target branch preview,
    else the team's comparison address (or the staging address). Kept on the run."""
    from .previews import host_of
    cur = await conn.execute(
        """select installation_id, pull_request_id, compare_url, compare_label, preview_url
           from runs where id = %s""", (run_id,))
    row = await cur.fetchone()
    if not row:
        return {}
    installation_id, pr_id, url, label, preview = row
    if not url:
        if pr_id:
            from .pullrequests import load_pr, target_preview
            pr = await load_pr(conn, str(pr_id))
            if pr:
                found, branch, _ = await target_preview(conn, pr)
                if found:
                    url, label = found, branch or "the target branch"
        if not url:
            s = await settings(conn, installation_id)
            url = s["compareAddress"] or s["stagingAddress"]
            label = "staging" if url else None
        if url and host_of(url) == host_of(preview):
            url, label = None, None
        await conn.execute("update runs set compare_url = %s, compare_label = %s where id = %s",
                           (url or "", label, run_id))
    if not url:
        return {}
    from .previews import access_headers
    return {"url": url, "label": label, "headers": await access_headers(conn, installation_id, url)}


@router.get("/runner/runs/{run_id}/compare")
async def runner_compare(run_id: Annotated[str, Depends(runner_auth)]) -> dict:
    """For the runner while its run is active: the compared address and its access headers."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select state from runs where id = %s", (run_id,))).fetchone()
        if not row or row[0] not in ("queued", "running"):
            raise HTTPException(404, {"error": "run not active"})
        return await resolve_compare(conn, run_id)


# ---------------------------------------------------------------- keeping and showing

async def save_pages(conn, run_id: str, pages: list[dict]) -> None:
    """What the runner found on each page, replacing anything kept for the run before."""
    std = await (await conn.execute(
        """select i.a11y_standard from runs r join installations i
           on i.installation_id = r.installation_id where r.id = %s""", (run_id,))).fetchone()
    standard = STANDARDS.get((std or ["wcag22aa"])[0] or "wcag22aa", STANDARDS["wcag22aa"])[0]
    import json
    await conn.execute("delete from page_checks where run_id = %s", (run_id,))
    for i, p in enumerate(pages[:30]):
        visual = p.get("visual") or {}
        a11y = p.get("a11y")
        if a11y:
            a11y = {**a11y, "standard": standard}
        await conn.execute(
            """insert into page_checks (run_id, seq, screen, url, path, title, capture_path,
                   width, height, compare_url, compare_label, compare_path, compare_height,
                   visual_state, visual_note, diff_percent, regions, triage, a11y)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s)""",
            (run_id, i, str(p.get("screen") or "desktop")[:20], str(p.get("url") or "")[:1000],
             str(p.get("path") or "/")[:300], (p.get("title") or "")[:200] or None,
             p.get("capturePath"), p.get("width"), p.get("height"), p.get("compareUrl"),
             p.get("compareLabel"), p.get("comparePath"), p.get("compareHeight"),
             visual.get("state"), visual.get("note"), visual.get("percent"),
             json.dumps((visual.get("regions") or [])[:30]),
             json.dumps(p["triage"]) if p.get("triage") else None,
             json.dumps(a11y) if a11y else None))


def page_flags(p: dict) -> dict:
    """Whether a page's visual change is unexplained, and its accessibility counts."""
    changes = (p.get("triage") or {}).get("changes") or []
    unexplained = [c for c in changes if not c.get("expected")]
    a = p.get("a11y") or {}
    rules = a.get("rules") or []
    by = {s: sum(r["elements"] for r in rules if r.get("impact") == s) for s in SEVERITIES}
    new_by = {s: sum(r.get("newElements") or 0 for r in rules if r.get("impact") == s)
              for s in SEVERITIES}
    return {"changed": p.get("visual_state") == "changed",
            "unexplained": len(unexplained) if changes else None,
            "issues": sum(by.values()), "bySeverity": by, "newBySeverity": new_by,
            "new": a.get("newElements")}


def summarise(pages: list[dict], compare_label: str | None) -> dict:
    """One run's visual and accessibility totals, as the panel's headers and the comment say."""
    flags = [page_flags(p) for p in pages]
    changed = [p for p, f in zip(pages, flags) if f["changed"]]
    reviewed = [p for p in changed if p.get("review")]
    # A change a reviewer accepted as the new look no longer needs explaining.
    still_open = [f for p, f in zip(pages, flags) if f["changed"] and p.get("review") != "accepted"]
    unexplained = sum((f["unexplained"] or 0) for f in still_open)
    # Changed pages the model could not read: nobody has said yet whether the work item
    # explains them.
    unreviewed = sum(1 for f in still_open if f["unexplained"] is None)
    audited = [p for p in pages if p.get("a11y")]
    passes = sum((p["a11y"].get("passes") or 0) for p in audited)
    broken = sum(len(p["a11y"].get("rules") or []) for p in audited)
    elements = {(p["path"], n.get("target")) for p in audited for r in p["a11y"].get("rules") or []
                for n in r.get("nodes") or []}
    news = [f["new"] for f in flags if f["new"] is not None]
    by = {s: sum(f["bySeverity"][s] for f in flags) for s in SEVERITIES}
    new_by = {s: sum(f["newBySeverity"][s] for f in flags) for s in SEVERITIES}
    befores = [p["a11y"].get("before") for p in audited if p["a11y"].get("before")]
    standard = next((p["a11y"].get("standard") for p in audited if p["a11y"].get("standard")),
                    None)
    compared = [p for p in pages if p.get("visual_state") in ("changed", "same")]
    return {
        "compareLabel": compare_label,
        "visual": {"pages": len(pages), "compared": len(compared), "changed": len(changed),
                   "unexplained": unexplained, "unreviewed": unreviewed,
                   "reviewed": len(reviewed),
                   "accepted": sum(1 for p in changed if p.get("review") == "accepted"),
                   "rejected": sum(1 for p in changed if p.get("review") == "rejected")},
        "a11y": {"audited": len(audited), "issues": sum(by.values()),
                 "rules": len({r["id"] for p in audited for r in p["a11y"].get("rules") or []}),
                 "elements": len(elements),
                 "pagesWithIssues": sum(1 for p in audited if p["a11y"].get("rules")),
                 "bySeverity": by, "new": sum(news) if news else None, "newBySeverity": new_by,
                 "before": sum(b.get("elements") or 0 for b in befores) if befores else None,
                 "score": round(100 * passes / (passes + broken)) if passes + broken else None,
                 "standard": standard} if audited else None,
    }


async def for_run(conn, run_id: str, with_links: bool = True) -> dict | None:
    """The run's page checks for the results view, with signed image links."""
    cur = await conn.execute(
        "select * from page_checks where run_id = %s order by screen, seq", (run_id,))
    cols = [c.name for c in cur.description]
    rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
    if not rows:
        return None
    label = next((r["compare_label"] for r in rows if r.get("compare_label")), None)
    out = []
    for r in rows:
        out.append({
            "id": str(r["id"]), "screen": r["screen"], "url": r["url"], "path": r["path"],
            "title": r["title"], "width": r["width"], "height": r["height"],
            "imageUrl": await launcher.signed_url(r["capture_path"]) if with_links
            and r.get("capture_path") else None,
            "compareUrl": r["compare_url"], "compareLabel": r["compare_label"],
            "compareImageUrl": await launcher.signed_url(r["compare_path"]) if with_links
            and r.get("compare_path") else None,
            "compareHeight": r["compare_height"],
            "visual": {"state": r["visual_state"], "note": r["visual_note"],
                       "percent": float(r["diff_percent"]) if r["diff_percent"] is not None
                       else None, "regions": r["regions"] or []},
            "triage": r["triage"], "a11y": r["a11y"],
            "review": {"decision": r["review"], "note": r["review_note"],
                       "by": r["reviewed_by"], "at": r["reviewed_at"].isoformat()}
            if r.get("review") else None,
            **{k: v for k, v in page_flags(r).items() if k in ("unexplained",)},
        })
    return {"pages": out, "summary": summarise(rows, label)}


async def run_summary(conn, run_id: str) -> dict | None:
    """The totals alone (PR comment, report pages, the quality report)."""
    cur = await conn.execute(
        """select path, screen, visual_state, triage, a11y, review, review_note, compare_label
           from page_checks where run_id = %s order by screen, seq""", (run_id,))
    cols = [c.name for c in cur.description]
    rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
    if not rows:
        return None
    out = summarise(rows, next((r["compare_label"] for r in rows if r["compare_label"]), None))
    out["unexplainedChanges"] = [
        {"path": r["path"], "screen": r["screen"], "what": c.get("what")}
        for r in rows if r["visual_state"] == "changed" and not r.get("review")
        for c in (r.get("triage") or {}).get("changes") or [] if not c.get("expected")][:5]
    # What reviewers decided on the work item, so the developer reads it on the pull request.
    out["reviews"] = [{"path": r["path"], "screen": r["screen"], "decision": r["review"],
                       "note": r.get("review_note")}
                      for r in rows if r["visual_state"] == "changed" and r.get("review")][:5]
    # One line per rule, with every page it is on: the same broken button on two pages is one
    # thing to fix, not two.
    by_rule: dict[str, dict] = {}
    for r in rows:
        for x in (r.get("a11y") or {}).get("rules") or []:
            if not x.get("newElements"):
                continue
            g = by_rule.setdefault(x.get("id"), {"rule": x.get("id"), "help": x.get("help"),
                                                 "impact": x.get("impact"), "count": 0,
                                                 "paths": []})
            g["count"] += x["newElements"]
            if r["path"] not in g["paths"]:
                g["paths"].append(r["path"])
    order = {s: i for i, s in enumerate(SEVERITIES)}
    out["newIssues"] = sorted(by_rule.values(),
                              key=lambda g: (order.get(g["impact"], 9), -g["count"]))[:8]
    return out


async def gate_reason(conn, run_id: str) -> str | None:
    """With the "block new serious issues" rule: why approving needs a reason (None if not)."""
    row = await (await conn.execute(
        """select i.a11y_gate from runs r join installations i
           on i.installation_id = r.installation_id where r.id = %s""", (run_id,))).fetchone()
    if not row or row[0] != "block_new_serious":
        return None
    s = await run_summary(conn, run_id)
    a = (s or {}).get("a11y") or {}
    n = sum((a.get("newBySeverity") or {}).get(k, 0) for k in GATE_SEVERITIES)
    if not n:
        return None
    return (f"{n} new critical or serious accessibility issue{'s' if n != 1 else ''} in this "
            "pull request")


# ---------------------------------------------------------------- a person's call

async def _page(conn, installation_id: str, page_id: str) -> dict:
    try:
        cur = await conn.execute(
            """select p.*, r.issue_key, r.preview_url, r.commit_sha, r.pull_request,
                      r.installation_id, i.site_url
               from page_checks p join runs r on r.id = p.run_id
               join installations i on i.installation_id = r.installation_id
               where p.id = %s and r.installation_id = %s""", (page_id, installation_id))
    except Exception as err:   # not a uuid
        raise HTTPException(404, {"error": "That page check no longer exists."}) from err
    row = await cur.fetchone()
    if not row:
        raise HTTPException(404, {"error": "That page check no longer exists."})
    return dict(zip([c.name for c in cur.description], row))


class PageReview(BaseModel):
    pageId: str = Field(max_length=40)
    decision: Literal["accepted", "rejected", "clear"]
    note: str | None = Field(default=None, max_length=1000)


@router.post("/forge/jira/pages/review")
async def review_page(body: PageReview,
                      ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Accept a visual change as the new look, or reject it as a slip. Kept with the run."""
    async with db.pool.connection() as conn:
        page = await _page(conn, ctx.installation_id, body.pageId)
        if body.decision == "clear":
            await conn.execute(
                """update page_checks set review = null, review_note = null, reviewed_by = null,
                          reviewed_at = null where id = %s""", (body.pageId,))
        else:
            await conn.execute(
                """update page_checks set review = %s, review_note = %s, reviewed_by = %s,
                          reviewed_at = %s where id = %s""",
                (body.decision, (body.note or "").strip() or None, ctx.account_id,
                 datetime.now(UTC), body.pageId))
        out = await for_run(conn, str(page["run_id"]))
    if page.get("pull_request"):
        from .pullrequests import in_background
        async with db.pool.connection() as conn:
            pr = await (await conn.execute("select pull_request_id from runs where id = %s",
                                           (page["run_id"],))).fetchone()
        if pr and pr[0]:
            in_background(_refresh_pr(ctx.installation_id, page["issue_key"], str(pr[0])))
    return out or {"pages": [], "summary": None}


async def _refresh_pr(installation_id: str, issue_key: str, pr_id: str) -> None:
    from .feedback import after_change
    async with db.pool.connection() as conn:
        await after_change(conn, installation_id, issue_key, pr_id)


# ---------------------------------------------------------------- a bug for an issue

class IssueRef(BaseModel):
    pageId: str = Field(max_length=40)
    ruleId: str = Field(max_length=80)


def _rule(page: dict, rule_id: str) -> dict:
    rule = next((r for r in (page.get("a11y") or {}).get("rules") or []
                 if r.get("id") == rule_id), None)
    if not rule:
        raise HTTPException(404, {"error": "That accessibility issue is no longer on the page."})
    return rule


def issue_summary(page: dict, rule: dict) -> str:
    where = page.get("title") or page["path"]
    return f"Accessibility: {(rule.get('help') or rule['id']).rstrip('.')} on {where}"[:240]


def issue_adf(page: dict, rule: dict) -> dict:
    """The bug's description: the rule, the WCAG criteria, where, each element and its fix."""
    from .feedback import _h, _p, _t
    site = (page.get("site_url") or "").rstrip("/")
    key = page["issue_key"]
    standard = (page.get("a11y") or {}).get("standard") or "WCAG"
    criteria = ", ".join(f"WCAG {c}" for c in rule.get("wcag") or [])
    doc = [_p(_t("Found by TestNinja's accessibility audit while testing "),
              _t(key, href=f"{site}/browse/{key}"), _t(" on "),
              _t(page["url"], href=page["url"]),
              _t(f" ({page['screen']} screen" + (f", commit {page['commit_sha'][:7]}"
                                                 if page.get("commit_sha") else "") + ").")),
           _h("The rule"),
           _p(_t(f"{(rule.get('impact') or '').capitalize()}: ", "strong"),
              _t(rule.get("help") or rule["id"])),
           _p(_t(rule.get("description") or "")),
           _p(_t(f"{criteria} · " if criteria else ""), _t(f"Checked against {standard}. "),
              _t("How to fix it (Deque University)", href=rule["helpUrl"])
              if rule.get("helpUrl") else _t(""))]
    nodes = rule.get("nodes") or []
    if nodes:
        doc.append(_h(f"Elements ({rule.get('elements') or len(nodes)})"))
        for n in nodes[:10]:
            doc.append({"type": "codeBlock", "attrs": {"language": "html"},
                        "content": [_t(n.get("html") or n.get("target") or "")]})
            doc.append(_p(_t("Selector: ", "strong"), _t(n.get("target") or "", "code")))
            if n.get("summary"):
                doc.append(_p(_t(" ".join(n["summary"].split()))))
    if rule.get("newElements"):
        doc.append(_p(_t("New in this change: ", "strong"),
                      _t(f"{rule['newElements']} of these elements are not on "
                         f"{page.get('compare_label') or 'the compared address'}.")))
    return {"type": "doc", "version": 1, "content": [x for x in doc if x.get("content")]}


async def _issue_types(jira: JiraClient, project: str) -> list[dict]:
    try:
        meta = await jira.get(f"/rest/api/3/issue/createmeta/{project}/issuetypes")
    except HTTPException as err:
        log.info("createmeta for %s: %s", project, err.detail)
        return []
    types = [{"id": t["id"], "name": t["name"]}
             for t in meta.get("issueTypes") or meta.get("values") or [] if not t.get("subtask")]
    types.sort(key=lambda t: (t["name"].lower() != "bug", t["name"]))
    return types


@router.post("/forge/jira/a11y/draft")
async def a11y_draft(body: IssueRef, ctx: Annotated[ForgeContext, Depends(forge_context)],
                     tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    async with db.pool.connection() as conn:
        page = await _page(conn, ctx.installation_id, body.pageId)
        rule = _rule(page, body.ruleId)
        existing = await (await conn.execute(
            """select bug_key, created_at from bug_links where installation_id = %s
               and issue_key = %s and criterion = %s order by created_at desc""",
            (ctx.installation_id, page["issue_key"], f"a11y:{rule['id']}:{page['path']}"))
        ).fetchall()
    project = page["issue_key"].split("-")[0]
    token = tokens.user or tokens.system
    types = await _issue_types(JiraClient(ctx.cloud_id, token), project) \
        if token and ctx.cloud_id else []
    return {"project": project, "summary": issue_summary(page, rule), "issueTypes": types,
            "existing": [{"key": k, "at": t.isoformat()} for k, t in existing]}


class IssueBug(IssueRef):
    summary: str = Field(min_length=3, max_length=250)
    issueTypeId: str = Field(max_length=40)


@router.post("/forge/jira/a11y/bug")
async def a11y_bug(body: IssueBug, ctx: Annotated[ForgeContext, Depends(forge_context)],
                   tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    if not tokens.user:
        raise HTTPException(403, {"error": "Jira did not let TestNinja act for you. Reload "
                                           "the page and allow access when asked."})
    async with db.pool.connection() as conn:
        page = await _page(conn, ctx.installation_id, body.pageId)
    rule = _rule(page, body.ruleId)
    project = page["issue_key"].split("-")[0]
    jira = JiraClient(ctx.cloud_id, tokens.user)
    created = await jira.post("/rest/api/3/issue", {"fields": {
        "project": {"key": project}, "issuetype": {"id": body.issueTypeId},
        "summary": body.summary.strip(), "description": issue_adf(page, rule),
        "labels": ["testninja", "accessibility"]}})
    key = created["key"]
    try:
        await jira.post("/rest/api/3/issueLink", {
            "type": {"name": "Relates"}, "inwardIssue": {"key": key},
            "outwardIssue": {"key": page["issue_key"]}})
    except HTTPException as err:
        log.info("could not link %s: %s", key, err.detail)
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into bug_links (installation_id, issue_key, run_id, position, criterion,
                                      bug_key, created_by)
               values (%s, %s, %s, %s, %s, %s, %s)""",
            (ctx.installation_id, page["issue_key"], page["run_id"], -1,
             f"a11y:{rule['id']}:{page['path']}", key, ctx.account_id))
    site = (ctx.site_url or page.get("site_url") or "").rstrip("/")
    return {"key": key, "url": f"{site}/browse/{key}"}

