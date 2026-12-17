"""The quality report: every run of a period rolled up into one view.

It answers what a team lead asks before a release: how often checks pass and whether that is
getting better; which checks fail every time, which flip between passing and failing, and which
started failing; why things fail (the failure analysis's categories); where (screens, browsers,
devices); how accessible the pages are and how many issues are new; and which pages changed
visually without the work item asking for it.

Shown on the TestNinja page in Jira (the Report view), in a dashboard gadget, and in Confluence: a
"TestNinja quality report" macro with the same charts, and a page TestNinja writes with the
figures as real tables (they export and search), the macro on top.

Work items the viewer cannot open in Jira are left out of what the Jira views show.
"""

from __future__ import annotations

import logging
import os
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, insights
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens

log = logging.getLogger("testninja.quality")
router = APIRouter()

JUDGED = ("passed", "overridden", "failed", "could_not_verify")
OK = ("passed", "overridden")
PROBLEM = ("failed", "could_not_verify")
SEVERITIES = ("critical", "serious", "moderate", "minor")
TRIGGER_WORDS = {
    None: "Started by hand", "manual": "Started by hand", "run": "Started by hand",
    "rerun": "Re-runs", "rerun_failed": "Re-runs", "pr": "Pull requests",
    "confluence": "Confluence checks", "baseline": "Target branch checks",
    "agent": "TestNinja agent", "workflow": "Status change", "comment": "Comments",
    "mcp": "Coding agents", "bulk": "Bulk runs", "automation": "Automation", "suite": "Test suites",
    "schedule": "Schedules", "check": "Confluence checks",
}


class QualityRequest(BaseModel):
    project: str | None = Field(default=None, max_length=30)
    days: int = Field(default=30, ge=7, le=180)


# ---------------------------------------------------------------- reading the period

async def _rows(conn, sql: str, args: tuple) -> list[dict]:
    cur = await conn.execute(sql, args)
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r)) for r in await cur.fetchall()]


async def gather(installation_id: str, project: str | None, days: int) -> dict:
    """Runs of this period and the one before it, with their results, analyses and pages."""
    now = datetime.now(UTC)
    since = now - timedelta(days=days)
    before = since - timedelta(days=days)
    where = ["installation_id = %s", "purpose = 'test'", "state in ('finished', 'error')",
             "created_at >= %s"]
    args: list = [installation_id, before]
    if project:
        where.append("issue_key like %s")
        args.append(f"{project.upper()}-%")
    async with db.pool.connection() as conn:
        runs = await _rows(conn, f"""select id, issue_key, created_at, trigger, commit_sha,
                                            pull_request, suite_id, screens, viewport
                                     from runs where {' and '.join(where)}
                                     order by created_at""", tuple(args))
        ids = [r["id"] for r in runs]
        results = await _rows(conn, """select run_id, position, criterion, status, screen,
                                              attempts, main_status
                                       from criterion_results where run_id = any(%s)""",
                              (ids,)) if ids else []
        analyses = await _rows(conn, """select run_id, position, category,
                                               analysis->>'errorType' as error_type
                                        from failure_analyses where run_id = any(%s)""",
                               (ids,)) if ids else []
        pages = await _rows(conn, """select run_id, path, screen, url, visual_state, triage,
                                            a11y, review
                                     from page_checks where run_id = any(%s)""",
                            (ids,)) if ids else []
        vitals = await _rows(conn, """select run_id, vitals from run_evidence
                                      where run_id = any(%s)""", (ids,)) if ids else []
        names = {}
        suite_ids = list({r["suite_id"] for r in runs if r.get("suite_id")})
        if suite_ids:
            for sid, name in await (await conn.execute(
                    "select id, name from test_suites where id = any(%s)", (suite_ids,))).fetchall():
                names[sid] = name
    for r in runs:
        r["suite_name"] = names.get(r.get("suite_id"))
    return {"now": now, "since": since, "before": before, "runs": runs, "results": results,
            "analyses": analyses, "pages": pages, "vitals": vitals}


def only_keys(data: dict, keys: set[str] | None) -> dict:
    """The data without runs of work items the viewer cannot see (suite runs stay)."""
    if keys is None:
        return data
    runs = [r for r in data["runs"] if not r["issue_key"] or r["issue_key"] in keys
            or r.get("suite_id")]
    ids = {r["id"] for r in runs}
    return {**data, "runs": runs,
            **{k: [x for x in data[k] if x["run_id"] in ids]
               for k in ("results", "analyses", "pages", "vitals")}}


# ---------------------------------------------------------------- the figures

def _rate(ok: int, judged: int) -> int | None:
    return round(100 * ok / judged) if judged else None


def _check_id(run: dict, res: dict) -> tuple:
    owner = run["issue_key"] or f"suite:{run.get('suite_id')}"
    screen = res.get("screen") or run.get("viewport") or "desktop"
    return owner, " ".join((res["criterion"] or "").lower().split()), screen


def _latest_pages(pages: list[dict], runs: dict) -> list[dict]:
    """The newest check of each page (per work item, screen and path): what is true now."""
    latest: dict[tuple, dict] = {}
    for p in sorted(pages, key=lambda p: runs[p["run_id"]]["created_at"]):
        run = runs[p["run_id"]]
        latest[(run["issue_key"] or run.get("suite_id"), p["screen"], p["path"])] = p
    return list(latest.values())


def _a11y_totals(pages: list[dict]) -> dict:
    by = Counter()
    new = Counter()
    rules: dict[str, dict] = {}
    known_new = False
    scores = []
    for p in pages:
        a = p.get("a11y") or {}
        if a.get("newElements") is not None:
            known_new = True
        passes, broken = a.get("passes") or 0, len(a.get("rules") or [])
        if passes + broken:
            scores.append((passes, broken))
        for r in a.get("rules") or []:
            by[r.get("impact") or "minor"] += r.get("elements") or 0
            new[r.get("impact") or "minor"] += r.get("newElements") or 0
            x = rules.setdefault(r["id"], {"id": r["id"], "help": r.get("help"),
                                           "impact": r.get("impact"), "wcag": r.get("wcag") or [],
                                           "elements": 0, "pages": set(), "helpUrl": r.get("helpUrl")})
            x["elements"] += r.get("elements") or 0
            x["pages"].add(p["path"])
    top = sorted(rules.values(), key=lambda r: (SEVERITIES.index(r["impact"])
                                                if r["impact"] in SEVERITIES else 9,
                                                -r["elements"]))[:8]
    passes = sum(a for a, _ in scores)
    broken = sum(b for _, b in scores)
    return {"issues": sum(by.values()), "bySeverity": {s: by[s] for s in SEVERITIES},
            "new": sum(new.values()) if known_new else None,
            "newBySeverity": {s: new[s] for s in SEVERITIES},
            "score": _rate(passes, passes + broken), "audited": len(scores),
            "topRules": [{**r, "pages": len(r["pages"])} for r in top]}


def _period(data: dict, start: datetime, end: datetime) -> dict:
    runs = [r for r in data["runs"] if start <= r["created_at"] < end]
    ids = {r["id"] for r in runs}
    res = [x for x in data["results"] if x["run_id"] in ids]
    judged = [x for x in res if x["status"] in JUDGED]
    return {"runs": runs, "ids": ids, "results": res,
            "passRate": _rate(sum(1 for x in judged if x["status"] in OK), len(judged)),
            "checks": len(judged)}


def compute(data: dict, days: int) -> dict:
    """Everything the report shows, from gather()'s rows."""
    runs_by_id = {r["id"]: r for r in data["runs"]}
    now, since, before = data["now"], data["since"], data["before"]
    cur = _period(data, since, now + timedelta(seconds=1))
    prev = _period(data, before, since)

    # Each check's results in time order (both periods, for "new failures" and trends).
    history: dict[tuple, list[tuple]] = defaultdict(list)
    for x in sorted(data["results"], key=lambda x: runs_by_id[x["run_id"]]["created_at"]):
        if x["status"] not in JUDGED:
            continue
        run = runs_by_id[x["run_id"]]
        history[_check_id(run, x)].append((run["created_at"], x["status"], run["commit_sha"],
                                           x["run_id"], x["position"]))
    analysis_of = {(a["run_id"], a["position"]): a for a in data["analyses"]}

    def stats(start: datetime) -> dict:
        flaky, always, fresh = [], [], []
        for cid, seq in history.items():
            inside = [s for s in seq if s[0] >= start and (start != before or s[0] < since)]
            if not inside:
                continue
            statuses = [s[1] in OK for s in inside]
            flips = sum(1 for a, b in zip(statuses, statuses[1:]) if a != b)
            same_commit = defaultdict(set)
            for s in inside:
                if s[2]:
                    same_commit[s[2]].add(s[1] in OK)
            if flips >= 2 or any(len(v) > 1 for v in same_commit.values()):
                flaky.append(cid)
            if len(inside) >= 2 and not any(statuses):
                always.append(cid)
            earlier = [s for s in seq if s[0] < inside[0][0]]
            last_before = (earlier[-1][1] in OK) if earlier else None
            for i, s in enumerate(inside):
                prior = (inside[i - 1][1] in OK) if i else last_before
                if s[1] not in OK and prior:
                    fresh.append(cid)
                    break
        return {"flaky": flaky, "always": always, "new": fresh}

    now_stats, prev_stats = stats(since), stats(before)

    # Day by day.
    day_list = [(since + timedelta(days=i)).date() for i in range(days + 1)]
    per_day = {d: Counter() for d in day_list}
    cats_day = {d: Counter() for d in day_list}
    for x in cur["results"]:
        d = runs_by_id[x["run_id"]]["created_at"].date()
        if d in per_day:
            per_day[d][x["status"]] += 1
    for a in data["analyses"]:
        if a["run_id"] in cur["ids"]:
            d = runs_by_id[a["run_id"]]["created_at"].date()
            if d in cats_day:
                cats_day[d][a["category"] or "app_bug"] += 1
    runs_day = Counter(r["created_at"].date() for r in cur["runs"])
    pages_now = [p for p in data["pages"] if p["run_id"] in cur["ids"]]
    a11y_day, visual_day = Counter(), Counter()
    for p in pages_now:
        d = runs_by_id[p["run_id"]]["created_at"].date()
        a11y_day[d] += sum(r.get("elements") or 0 for r in (p.get("a11y") or {}).get("rules") or [])
        visual_day[d] += p.get("visual_state") == "changed"
    series = []
    for d in day_list:
        c = per_day[d]
        ok, bad, cnv = c["passed"] + c["overridden"], c["failed"], c["could_not_verify"]
        series.append({"date": d.isoformat(), "passed": ok, "failed": bad, "couldNotVerify": cnv,
                       "runs": runs_day[d], "passRate": _rate(ok, ok + bad + cnv),
                       "categories": dict(cats_day[d]), "a11y": a11y_day[d],
                       "visual": visual_day[d]})

    # Run history: the last runs, one bar each.
    recent = sorted(cur["runs"], key=lambda r: r["created_at"])[-24:]
    res_by_run = defaultdict(Counter)
    for x in cur["results"]:
        res_by_run[x["run_id"]][x["status"]] += 1
    run_history = [{"id": str(r["id"]), "key": r["issue_key"], "suite": r.get("suite_name"),
                    "at": r["created_at"].isoformat(), "pr": r.get("pull_request"),
                    "passed": res_by_run[r["id"]]["passed"] + res_by_run[r["id"]]["overridden"],
                    "failed": res_by_run[r["id"]]["failed"],
                    "couldNotVerify": res_by_run[r["id"]]["could_not_verify"]}
                   for r in recent]

    # Why, where and by whom.
    cats = Counter(a["category"] or "app_bug" for a in data["analyses"] if a["run_id"] in cur["ids"])
    cats_prev = Counter(a["category"] or "app_bug" for a in data["analyses"]
                        if a["run_id"] in prev["ids"])
    error_types = Counter((a.get("error_type") or "Other").strip() or "Other"
                          for a in data["analyses"] if a["run_id"] in cur["ids"])
    screens = defaultdict(Counter)
    for x in cur["results"]:
        if x["status"] in JUDGED:
            sc = x.get("screen") or runs_by_id[x["run_id"]]["viewport"] or "desktop"
            screens[sc]["checks"] += 1
            screens[sc]["failed"] += x["status"] in PROBLEM
    triggers = Counter(TRIGGER_WORDS.get(r["trigger"], "Other") for r in cur["runs"])

    # The checks behind the tiles, worst first.
    def describe(cid: tuple) -> dict:
        seq = history[cid]
        inside = [s for s in seq if s[0] >= since]
        last = inside[-1] if inside else seq[-1]
        a = analysis_of.get((last[3], last[4]))
        run = runs_by_id[last[3]]
        criterion = next((x["criterion"] for x in data["results"]
                          if x["run_id"] == last[3] and x["position"] == last[4]), cid[1])
        return {"key": run["issue_key"], "suite": run.get("suite_name"), "criterion": criterion,
                "screen": None if cid[2] == "desktop" else cid[2], "runs": len(inside),
                "failed": sum(1 for s in inside if s[1] in PROBLEM),
                "results": [s[1] for s in inside][-10:],
                "category": (a or {}).get("category"), "runId": str(last[3]),
                "at": last[0].isoformat()}

    failing = [cid for cid, seq in history.items()
               if any(s[0] >= since and s[1] in PROBLEM for s in seq)]
    top_failing = sorted((describe(c) for c in failing),
                         key=lambda d: (-d["failed"], -d["runs"]))[:8]

    # Accessibility and visual changes: the newest check of each page.
    latest_now = _latest_pages(pages_now, runs_by_id)
    latest_prev = _latest_pages([p for p in data["pages"] if p["run_id"] in prev["ids"]],
                                runs_by_id)
    a11y_now, a11y_prev = _a11y_totals(latest_now), _a11y_totals(latest_prev)
    standard = next(((p.get("a11y") or {}).get("standard") for p in latest_now
                     if (p.get("a11y") or {}).get("standard")), None)
    changed = [p for p in latest_now if p.get("visual_state") == "changed"]
    unexplained = []
    for p in changed:
        if p.get("review") == "accepted":
            continue
        if not (p.get("triage") or {}).get("changes"):
            run = runs_by_id[p["run_id"]]
            unexplained.append({"key": run["issue_key"], "path": p["path"],
                                "screen": p["screen"], "what": None, "unreviewed": True,
                                "runId": str(p["run_id"]), "at": run["created_at"].isoformat()})
            continue
        for c in (p.get("triage") or {}).get("changes") or []:
            if not c.get("expected"):
                run = runs_by_id[p["run_id"]]
                unexplained.append({"key": run["issue_key"], "path": p["path"],
                                    "screen": p["screen"], "what": c.get("what"),
                                    "runId": str(p["run_id"]),
                                    "at": run["created_at"].isoformat()})
    slow = []
    for v in data["vitals"]:
        if v["run_id"] not in cur["ids"]:
            continue
        for x in v.get("vitals") or []:
            if x.get("lcp") and x["lcp"] > 2500:
                slow.append({"url": x.get("url"), "lcp": round(x["lcp"]),
                             "key": runs_by_id[v["run_id"]]["issue_key"]})
    seen, slow_pages = set(), []
    for s in sorted(slow, key=lambda s: -s["lcp"]):
        if s["url"] not in seen:
            seen.add(s["url"])
            slow_pages.append(s)

    def was(value):
        return value if prev["runs"] else None

    return {
        "period": {"days": days, "from": since.isoformat(), "to": now.isoformat()},
        "tiles": {
            "passRate": {"value": cur["passRate"], "previous": prev["passRate"]},
            "runs": {"value": len(cur["runs"]), "previous": was(len(prev["runs"]))},
            "checks": {"value": cur["checks"], "previous": was(prev["checks"])},
            "flaky": {"value": len(now_stats["flaky"]), "previous": was(len(prev_stats["flaky"]))},
            "alwaysFailing": {"value": len(now_stats["always"]),
                              "previous": was(len(prev_stats["always"]))},
            "newFailures": {"value": len(now_stats["new"]), "previous": was(len(prev_stats["new"]))},
            "a11y": {"value": a11y_now["issues"], "previous": was(a11y_prev["issues"]),
                     "new": a11y_now["new"], "score": a11y_now["score"]},
            "visual": {"value": len(changed), "unexplained": len(unexplained),
                       "previous": was(sum(1 for p in latest_prev
                                           if p.get("visual_state") == "changed"))},
        },
        "days": series,
        "runHistory": run_history,
        "categories": [{"category": k, "count": cats[k], "previous": cats_prev[k]}
                       for k in ("app_bug", "api_error", "test_issue", "environment",
                                 "intended_change", "flaky")],
        "errorTypes": [{"label": k, "count": v} for k, v in error_types.most_common(5)],
        "screens": [{"screen": k, "checks": v["checks"], "failed": v["failed"]}
                    for k, v in sorted(screens.items(), key=lambda kv: -kv[1]["checks"])],
        "triggers": [{"label": k, "count": v} for k, v in triggers.most_common(6)],
        "topFailing": top_failing,
        "flaky": [describe(c) for c in now_stats["flaky"]][:6],
        "a11y": {**a11y_now, "standard": standard, "pages": len(latest_now)},
        "visual": {"changed": len(changed), "unexplained": unexplained[:8],
                   "pages": len(latest_now)},
        "slowPages": slow_pages[:5],
        "hasData": bool(cur["runs"]),
    }


async def report_for(installation_id: str, project: str | None, days: int,
                     jira: JiraClient | None) -> dict:
    data = await gather(installation_id, project, days)
    if jira is not None:
        keys = list({r["issue_key"] for r in data["runs"] if r["issue_key"]})
        visible = set(await insights.visible(jira, keys)) if keys else set()
        data = only_keys(data, visible)
    out = compute(data, days)
    out["project"] = project
    # Interactions tested on the screens tests reach (coverage.py), against the period before.
    from . import coverage
    now = datetime.now(UTC)
    since = now - timedelta(days=days)
    try:
        cur = await coverage.overall(installation_id, project, since, now)
        before = await coverage.overall(installation_id, project, since - timedelta(days=days),
                                        since)
        out["tiles"]["coverage"] = {"value": cur["pct"], "previous": before["pct"],
                                    "reached": cur["reached"], "known": cur["known"],
                                    "reachedBefore": before["reached"] if before["known"] else None}
    except Exception as err:  # the report shows without it
        log.warning("coverage tile: %s", err)
        out["tiles"]["coverage"] = {"value": None, "previous": None}
    return out


# ---------------------------------------------------------------- routes

def _jira(ctx: ForgeContext, tokens: ForgeTokens) -> JiraClient | None:
    token = tokens.user or tokens.system
    return JiraClient(ctx.cloud_id, token) if token and ctx.cloud_id else None


@router.post("/forge/jira/quality")
async def quality(body: QualityRequest, ctx: Annotated[ForgeContext, Depends(forge_context)],
                  tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    from .runs import upsert_installation
    await upsert_installation(ctx)
    project = (body.project or "").strip().upper() or None
    out = await report_for(ctx.installation_id, project, body.days, _jira(ctx, tokens))
    out["site"] = ctx.site_url
    return out


@router.post("/forge/confluence/quality")
async def quality_in_confluence(body: QualityRequest,
                                ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """The same report for the Confluence macro, read with the site's Jira connection."""
    from .report_pages import jira_for
    found = await jira_for(ctx.installation_id)
    if not found:
        raise HTTPException(409, {"error": "TestNinja is not connected to Jira on this site yet."})
    jira, site = found
    project = (body.project or "").strip().upper() or None
    out = await report_for(ctx.installation_id, project, body.days, jira)
    out["site"] = site
    return out


# ---------------------------------------------------------------- Confluence page

def macro_node(installation_env: str | None, project: str | None, days: int) -> dict | None:
    """The "TestNinja quality report" macro as an ADF node, so the page carries live charts."""
    app = os.environ.get("FORGE_APP_ID", "").strip().split("/")[-1]
    # Installations keep the environment as an ARI (ari:cloud:ecosystem::environment/<app>/<id>);
    # the macro's key takes the id alone.
    env = (installation_env or "").strip().split("/")[-1]
    if not app or not env:
        return None
    key = f"{app}/{env}/static/testninja-cf-quality"
    local = str(uuid.uuid4())
    return {"type": "extension", "attrs": {
        "extensionType": "com.atlassian.ecosystem", "extensionKey": key,
        "text": "TestNinja quality report", "layout": "default", "localId": local,
        "parameters": {"localId": local, "extensionTitle": "TestNinja quality report",
                       "extensionId": f"ari:cloud:ecosystem::extension/{key}",
                       "layout": "extension",
                       "guestParams": {"project": project or "", "days": str(days)}}}}


def page_adf(report: dict, site: str, macro: dict | None) -> dict:
    from .report_pages import card, h, p, panel, status_lozenge, t, table
    tiles = report["tiles"]
    days = report["period"]["days"]
    now = datetime.now(UTC).strftime("%d %b %Y, %H:%M UTC")

    def delta(cur, prev, pct=False, good_up=True):
        if cur is None or prev is None:
            return "-"
        d = cur - prev
        if not d:
            return "no change"
        word = ("up" if d > 0 else "down") + f" {abs(d)}{' points' if pct else ''}"
        return word

    rows = [
        ["Pass rate", f"{tiles['passRate']['value']}%" if tiles["passRate"]["value"] is not None
         else "-", delta(tiles["passRate"]["value"], tiles["passRate"]["previous"], True)],
        ["Test runs", str(tiles["runs"]["value"]), delta(tiles["runs"]["value"], tiles["runs"]["previous"])],
        ["Checks", str(tiles["checks"]["value"]), delta(tiles["checks"]["value"], tiles["checks"]["previous"])],
        ["New failures", str(tiles["newFailures"]["value"]),
         delta(tiles["newFailures"]["value"], tiles["newFailures"]["previous"])],
        ["Always failing", str(tiles["alwaysFailing"]["value"]),
         delta(tiles["alwaysFailing"]["value"], tiles["alwaysFailing"]["previous"])],
        ["Flaky checks", str(tiles["flaky"]["value"]),
         delta(tiles["flaky"]["value"], tiles["flaky"]["previous"])],
        ["Accessibility issues", str(tiles["a11y"]["value"]),
         delta(tiles["a11y"]["value"], tiles["a11y"]["previous"])],
        ["Pages changed visually", str(tiles["visual"]["value"]),
         f"{tiles['visual']['unexplained']} not explained or accepted yet"],
    ]
    cov = tiles.get("coverage") or {}
    if cov.get("value") is not None:
        rows.append(["Interactions tested (coverage map)", f"{cov['value']}%",
                     delta(cov["value"], cov.get("previous"), True)])
    content = [
        panel("info", p(t(f"TestNinja's quality report for "
                          f"{report.get('project') or 'every project'}, the last {days} days. "
                          f"Written {now}; publishing again updates this page, and the page "
                          "history keeps each version."))),
    ]
    if macro:
        content += [h("Charts"), macro]
    content += [h("Summary"),
                table(["Measure", f"Last {days} days", f"Against the {days} days before"],
                      [[[t(a)], [t(b, "strong")], [t(c)]] for a, b, c in rows], [260, 160, 300])]
    from .analysis import CATEGORIES
    cats = [c for c in report["categories"] if c["count"] or c["previous"]]
    if cats:
        content += [h("Why checks failed"),
                    p(t("From TestNinja's failure analysis of each failed or unverified check.")),
                    table(["Cause", "Checks", "Before"],
                          [[[t(CATEGORIES.get(c["category"], c["category"]))],
                            [t(str(c["count"]), "strong")], [t(str(c["previous"]))]]
                           for c in cats], [260, 120, 120])]
    if report["topFailing"]:
        content += [h("Checks that fail most"),
                    table(["Work item", "Check", "Failed", "Cause"],
                          [[[card(f"{site}/browse/{x['key']}")] if x.get("key")
                            else [t(x.get("suite") or "Suite")],
                            [t((x["criterion"] or "")[:200])],
                            [t(f"{x['failed']} of {x['runs']}", "strong")],
                            [t(CATEGORIES.get(x.get("category") or "", "-"))]]
                           for x in report["topFailing"]], [180, 380, 100, 140])]
    a = report["a11y"]
    if a.get("audited"):
        sev = a["bySeverity"]
        content += [h("Accessibility"),
                    p(t(f"{a['issues']} issues on {a['pages']} pages", "strong"),
                      t(f" against {a.get('standard') or 'WCAG'}: {sev['critical']} critical, "
                        f"{sev['serious']} serious, {sev['moderate']} moderate, "
                        f"{sev['minor']} minor."
                        + (f" {a['new']} came in with pull requests in this period."
                           if a.get("new") else "")
                        + (f" Score {a['score']}%." if a.get("score") is not None else "")))]
        if a["topRules"]:
            content.append(table(
                ["Issue", "Severity", "WCAG", "Elements", "Pages"],
                [[[t(r["help"] or r["id"], href=r.get("helpUrl")) if r.get("helpUrl")
                   else t(r["help"] or r["id"])],
                  [status_lozenge((r["impact"] or "minor").upper(),
                                  {"critical": "red", "serious": "red", "moderate": "yellow"}
                                  .get(r["impact"], "neutral"))],
                  [t(", ".join(r["wcag"]) or "-")], [t(str(r["elements"]))],
                  [t(str(r["pages"]))]] for r in a["topRules"]],
                [320, 120, 110, 100, 90]))
    v = report["visual"]
    if v["changed"]:
        content += [h("Visual changes"),
                    p(t(f"{v['changed']} of {v['pages']} "
                        f"{'page' if v['pages'] == 1 else 'pages'} looked different from the "
                        "address they were compared with."))]
        if v["unexplained"]:
            from .report_pages import bullets
            content.append(bullets([([card(f"{site}/browse/{x['key']}")] if x.get("key")
                                     else []) + [t(f" {x['path']}: " + (
                                        x.get("what") or "changed; TestNinja could not review "
                                        "it, so it needs a person's look."))]
                                    for x in v["unexplained"]]))
    if report["slowPages"]:
        content += [h("Slow pages"),
                    table(["Page", "Largest content shown after"],
                          [[[t(x["url"] or "-")], [t(f"{x['lcp'] / 1000:.1f} s")]]
                           for x in report["slowPages"]], [460, 200])]
    return {"type": "doc", "version": 1, "content": content}


@router.post("/forge/jira/quality/publish")
async def publish(body: QualityRequest, ctx: Annotated[ForgeContext, Depends(forge_context)],
                  tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Write (or update) the Confluence page for this project's quality report."""
    from .confluence import Confluence, ConfluenceUnavailable
    from .report_pages import ensure_parent, page_settings
    project = (body.project or "").strip().upper() or None
    settings = await page_settings(ctx.installation_id)
    if not settings.get("spaceId"):
        raise HTTPException(409, {"error": "Choose a Confluence space for TestNinja's reports in "
                                           "TestNinja's settings first (Confluence tab)."})
    report = await report_for(ctx.installation_id, project, body.days, _jira(ctx, tokens))
    async with db.pool.connection() as conn:
        env = await (await conn.execute(
            "select environment_id, site_url from installations where installation_id = %s",
            (ctx.installation_id,))).fetchone()
    site = (ctx.site_url or (env[1] if env else "") or "").rstrip("/")
    adf = page_adf(report, site, macro_node(env[0] if env else ctx.environment_id, project,
                                            body.days))
    title = f"TestNinja quality report: {project or 'all projects'}"
    try:
        cf = await Confluence.for_installation(ctx.installation_id)
        parent = await ensure_parent(cf, ctx.installation_id, settings)
        found = await cf.find_page(settings["spaceId"], title)
        if found:
            page = await cf.page(found["id"], body=False)
            await cf.update_page(found["id"], title, adf, page["version"],
                                 f"Quality report for the last {body.days} days")
            url = page.get("url")
        else:
            made = await cf.create_page(settings["spaceId"], title, adf, parent)
            url = made.get("url")
    except ConfluenceUnavailable as err:
        raise HTTPException(409, {"error": str(err)}) from err
    except RuntimeError as err:
        log.warning("quality page failed: %s", err)
        raise HTTPException(502, {"error": "Confluence did not take the page: "
                                           + str(err)[:200]}) from err
    return {"url": url, "title": title}
