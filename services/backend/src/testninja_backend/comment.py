"""The TestNinja comment on a pull request (the GitHub check repeats it).

One comment per pull request, edited in place. It reads top to bottom:

  1. The status, and the work item it tests, with its linked Confluence pages.
  2. One callout: the result in a sentence and the one thing to do next.
  3. The criteria table.
  4. For each failed or unverified criterion: what was expected, what the tester saw, and a clip
     or screenshot of that step that opens the recording there (see media.py for when pictures
     may appear).
  5. Earlier rounds (folded away on GitHub) and the commands.

GitHub renders callouts (> [!NOTE]), <details> and <sub>. Bitbucket's Markdown has no HTML and
no callouts, so its form uses plain quotes and lists.

What the tester wrote comes from the page under test, so it is cleaned before it is posted: no
mentions, images, links or HTML.
"""

from __future__ import annotations

import logging
import re
import time

from .jira import JiraClient
from .summary import counts, summary_sentence

log = logging.getLogger(__name__)

ICON = {"passed": "✅", "failed": "❌", "could_not_verify": "⚠️", "not_tested": "➖",
        "overridden": "☑️", "pending": "⏳"}

SOURCE_WORDS = {"pipeline": "reported by your pipeline",
                "deployment": "from the commit's GitHub deployment", "vercel": "from Vercel",
                "build_status": "from the commit's build status",
                "address_rule": "from your address rule", "comment": "from a comment",
                "description": "from the description"}

# Callout kinds and how Bitbucket, which has none, labels them.
CALLOUT = {"NOTE": "Note", "TIP": "Next", "IMPORTANT": "Important", "WARNING": "Warning",
           "CAUTION": "Failed"}

MAX_SECTIONS = 4


def status_icon(status: str) -> str:
    s = status.lower()
    if s.startswith("approved"):
        return "✅"
    if s.startswith("changes requested") or s == "preview build failed":
        return "❌"
    if s in ("testing", "queued", "waiting for preview") or s.startswith("waiting for the app build"):
        return "⏳"
    if s == "awaiting approval":
        return "👀"
    if s.startswith("pull request is a draft"):
        return "📝"
    return "⚠️"


# ---------------------------------------------------------------- cleaning tester text

_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
# The tester's element references (@e41) mean nothing to a reader.
_REF = re.compile(r"\s*\(`?@e\d+`?\)|`@e\d+`\s*|@e\d+\b\s*")
_MENTION = re.compile(r"@(?=[A-Za-z0-9_-])")
_TAG = re.compile(r"<(?=[A-Za-z/!?])")


def clean(text: str | None, limit: int = 700) -> str:
    """Tester or ticket text made safe to post: links and images become their text, mentions
    and HTML are disarmed, and long text is cut."""
    if not text:
        return ""
    t = _REF.sub("", text.strip()).replace('\\"', '"')
    t = _LINK.sub(lambda m: m.group(1), t)
    t = _MENTION.sub("@\u200b", t)
    t = _TAG.sub("\\<", t)
    if len(t) > limit:
        t = t[:limit].rsplit(" ", 1)[0] + "…"
    return t


def cell(text: str | None) -> str:
    """Text for one table cell: one line, no pipes."""
    return clean(text, 300).replace("\n", " ").replace("|", "\\|")


def _n(n: int, word: str) -> str:
    plural = {"criterion": "criteria", "more criterion": "more criteria"}.get(word, word + "s")
    return f"{n} {word}" if n == 1 else f"{n} {plural}"


def _clock(seconds) -> str:
    s = int(float(seconds or 0))
    return f"{s // 60}:{s % 60:02d}"


# ---------------------------------------------------------------- what the comment needs

_ticket_cache: dict[tuple[str, str], tuple[dict, float]] = {}


async def _jira(conn, installation: str | None) -> tuple[JiraClient | None, str | None]:
    if not installation:
        return None, None
    row = await (await conn.execute(
        "select cloud_id, system_token, site_url from installations where installation_id = %s",
        (installation,))).fetchone()
    if not row:
        return None, None
    client = JiraClient(row[0], row[1]) if row[0] and row[1] else None
    return client, row[2]


async def ticket_info(jira: JiraClient | None, installation: str, key: str) -> dict:
    """The work item's title and its Confluence pages (and other web links), for ten minutes."""
    cached = _ticket_cache.get((installation, key))
    if cached and time.time() - cached[1] < 600:
        return cached[0]
    info: dict = {"summary": None, "links": []}
    if not jira:
        return info
    try:
        issue = await jira.get(f"/rest/api/3/issue/{key}", fields="summary")
        info["summary"] = (issue.get("fields") or {}).get("summary")
        remote = await jira.get(f"/rest/api/3/issue/{key}/remotelink")
        for link in remote if isinstance(remote, list) else []:
            obj = link.get("object") or {}
            url, title = obj.get("url"), obj.get("title")
            if not url or not url.startswith("https://"):
                continue
            app = ((link.get("application") or {}).get("type") or "").lower()
            confluence = "confluence" in app or "/wiki/" in url
            info["links"].append({"url": url, "title": title or url, "confluence": confluence})
        info["links"].sort(key=lambda x: not x["confluence"])
    except Exception as err:  # noqa: BLE001  (the comment goes out without them)
        log.info("could not read %s for the comment: %s", key, err)
    _ticket_cache[(installation, key)] = (info, time.time())
    return info


async def context(conn, pr: dict, st: dict) -> dict:
    """Everything the comment shows beyond the pull request and its state."""
    from .media import allowed
    jira, site = await _jira(conn, pr.get("jira_installation"))
    ctx: dict = {"site": site, "ticket": {"summary": None, "links": []}, "details": {},
                 "evidence": {}, "media": False, "approver": None, "account": None,
                 "run_id": None, "flavor": "github" if pr.get("host") == "github" else "bitbucket"}
    if pr.get("jira_installation"):
        row = await (await conn.execute(
            "select pr_media from installations where installation_id = %s",
            (pr["jira_installation"],))).fetchone()
        ctx["media"] = allowed(row[0] if row else None, pr.get("repo_private"))
    if pr.get("issue_key") and pr.get("jira_installation"):
        ctx["ticket"] = await ticket_info(jira, pr["jira_installation"], pr["issue_key"])
    run = st.get("current")
    if run:
        ctx["run_id"] = str(run["id"])
        if ctx["media"]:
            from .live import live_url
            ctx["live"] = live_url(str(run["id"]))
        impact_row = await (await conn.execute(
            """select m.id, m.graph from runs r join impact_maps m on m.id = r.impact_id
               where r.id = %s""", (run["id"],))).fetchone()
        if impact_row:
            from .impact import image_url
            g = impact_row[1] or {}
            ctx["impact"] = {"image": image_url(str(impact_row[0])), "summary": g.get("summary"),
                             "areas": g.get("areas") or [], "picked": g.get("pickedSuite") or 0,
                             "files": g.get("files") or 0}
        ctx["screens"] = run.get("screens") or [run.get("viewport") or "desktop"]
        from . import analysis, coverage, pagechecks, reviews
        if run.get("places"):
            from .places import labels
            ctx["places"] = await labels(conn, pr["jira_installation"], run["places"])
        try:
            from .aichecks import comment_line as ai_line
            ctx["ai"] = await ai_line(conn, str(pr["id"]), pr.get("head_commit"))
        except Exception as err:  # the comment goes out without it
            log.info("AI checks for the comment: %s", err)
        try:
            ctx["reviews"] = reviews.comment_line(
                await reviews.for_run(conn, str(run["id"]), with_links=False))
        except Exception as err:  # the comment goes out without it
            log.info("page review for the comment: %s", err)
        ctx["pages"] = await pagechecks.run_summary(conn, str(run["id"]))
        try:
            ctx["coverage"] = await coverage.run_summary(conn, str(run["id"]))
        except Exception as err:  # the comment goes out without it
            log.info("coverage for the comment: %s", err)
        ctx["analyses"] = await analysis.for_run(conn, str(run["id"]))
        try:
            ctx["designs"] = await design_summary(conn, str(run["id"]))
            ctx["platforms"] = await platform_summary(conn, str(run["id"]))
        except Exception as err:  # the comment goes out without them
            log.info("design and platforms for the comment: %s", err)
        cur = await conn.execute(
            """select position, expected, observed, started_at_s, judged_at_s,
                      screenshot_path is not null as shot, clip_path is not null as clip
               from criterion_results where run_id = %s""", (run["id"],))
        for r in await cur.fetchall():
            ctx["details"][r[0]] = dict(zip(
                ("position", "expected", "observed", "started", "judged", "shot", "clip"), r))
        row = await (await conn.execute(
            """select r.ticket_summary, a.label, r.error,
                      e.recording_path is not null
                        or jsonb_array_length(coalesce(e.device_recordings, '[]'::jsonb)) > 0,
                      jsonb_array_length(coalesce(e.console_errors, '[]'::jsonb)),
                      jsonb_array_length(coalesce(e.failed_requests, '[]'::jsonb)),
                      r.app_builds, coalesce(e.app_problems, '[]'::jsonb)
               from runs r left join test_accounts a on a.id = r.test_account_id
               left join run_evidence e on e.run_id = r.id where r.id = %s""",
            (run["id"],))).fetchone()
        if row:
            if row[0] and not ctx["ticket"].get("summary"):
                ctx["ticket"] = {**ctx["ticket"], "summary": row[0]}
            ctx["account"], ctx["error"] = row[1], row[2]
            problems = row[7] or []
            ctx["evidence"] = {"recording": bool(row[3]), "console": row[4] or 0,
                               "requests": row[5] or 0,
                               "crashes": sum(1 for p in problems if p.get("kind") == "crash"),
                               "appErrors": sum(1 for p in problems if p.get("kind") != "crash")}
            ctx["builds"] = row[6] or {}
    approval = st.get("approval")
    if approval and approval.get("account_id") and pr.get("host") == "github":
        # The app cannot read Jira profiles; an approver who signed in with GitHub is named
        # by their GitHub login (linked, not mentioned, so nobody is notified).
        row = await (await conn.execute(
            """select github_login from github_users where jira_installation = %s
               and account_id = %s""", (pr.get("jira_installation"), approval["account_id"])
        )).fetchone()
        if row and row[0]:
            ctx["approver"] = f"[{row[0]}](https://github.com/{row[0]})"
    # An explorer sent around this change (appmap.py), when the team turned it on.
    if pr.get("id"):
        try:
            from .appmap import pull_request_summary
            ctx["exploration"] = await pull_request_summary(conn, str(pr["id"]),
                                                            pr.get("head_commit"))
        except Exception as err:  # the comment goes out without it
            log.info("exploration for the comment: %s", err)
    return ctx


# ---------------------------------------------------------------- the comment

def new_failures(results: list[dict]) -> list[dict]:
    return [r for r in results if r["status"] == "failed" and r.get("main_status") != "failed"]


def render(pr: dict, st: dict, ctx: dict) -> str:
    gh = ctx.get("flavor", "github") == "github"
    site = ctx.get("site")
    key = pr.get("issue_key")
    jira_url = f"{site.rstrip('/')}/browse/{key}" if key and site else None
    link = f"[{key}]({jira_url})" if jira_url else (key or "")
    run = st.get("current")
    results = st.get("results") or []
    base = st.get("baseline")
    branch = f"`{base['branch']}`" if base and base.get("branch") else "the target branch"
    finished = bool(run and run["state"] in ("finished", "error"))
    out: list[str] = [f"### {status_icon(st['status'])} TestNinja: {st['status']}", ""]

    # The work item and its pages.
    ticket = ctx.get("ticket") or {}
    if key:
        title = f": {cell(ticket['summary'])}" if ticket.get("summary") else ""
        out.append(f"**{link}{title}**")
        pages = [f"📄 [{cell(x['title'])}]({x['url']})" if x["confluence"]
                 else f"🔗 [{cell(x['title'])}]({x['url']})" for x in ticket.get("links", [])[:3]]
        if pages:
            out.append(" · ".join(pages))
        out.append("")

    # What was tested.
    facts = []
    if pr.get("head_commit"):
        facts.append(f"Commit `{pr['head_commit'][:7]}`")
    if pr.get("preview_url"):
        source = SOURCE_WORDS.get(pr.get("preview_source") or "")
        facts.append(f"[Preview]({pr['preview_url']})" + (f" {source}" if source else ""))
    from .builds import build_name
    for platform, b in sorted((ctx.get("builds") or {}).items()):
        facts.append(f"📱 {'Android' if platform == 'android' else 'iPhone'} build "
                     f"{cell(build_name(b))}")
    if ctx.get("account") and not pr.get("from_fork"):
        facts.append(f"signed in as {cell(ctx['account'])}")
    if ctx.get("places"):
        facts.append("🌍 from " + ", ".join(cell(v.split(" (")[0]) for v in ctx["places"].values()))
    run_screens = (run or {}).get("screens") or [(run or {}).get("viewport") or "desktop"]
    web_screens = [s for s in run_screens if s in ("desktop", "tablet", "phone")]
    if web_screens and web_screens != ["desktop"]:
        facts.append(" and ".join(web_screens) + (" screens" if len(web_screens) > 1
                                                  else "-sized screen"))
    if facts:
        out += [" · ".join(facts), ""]
    if run and run["state"] in ("queued", "running") and ctx.get("live"):
        out += [f"🔴 [Watch TestNinja test it live]({ctx['live']})", ""]
    if run and run.get("trigger") == "comment":
        from .screens import describe
        screen = describe(run_screens)
        asked = f"Re-run requested in a comment{screen}"
        out += [asked + (f": \"{cell(run['steering'])}\"" if run.get("steering") else "."), ""]

    # The callout: the result and what to do next.
    kind, lines = callout(pr, st, ctx, link or "the Jira work item", branch, finished)
    if lines:
        if gh:
            out += [f"> [!{kind}]"] + [f"> {x}" if x else ">" for x in lines] + [""]
        else:
            # Bitbucket joins quoted lines into one paragraph; a blank quote line keeps them apart.
            quoted = [f"**{CALLOUT[kind]}:** {lines[0]}", *lines[1:]]
            out += [y for x in quoted for y in (">", f"> {x}")][1:] + [""]

    # The criteria. GitHub sizes a table's columns to fit, so it gets one; Bitbucket gives each
    # column the same width (the icon column took a third of the comment), so there each
    # criterion is a line: its mark, its words and its result.
    if results and gh:
        out += ["| | Criterion | Result |", "|:-:|:--|:--|"]
        for r in results:
            out.append(f"| {ICON.get(r['status'], '')} | "
                       f"{cell(check_name(r, run_screens, ctx.get('places')))} | "
                       f"{result_label(r, run, branch)} |")
        out.append("")
    elif results:
        for r in results:
            name = cell(check_name(r, run_screens, ctx.get("places")))
            out.append(f"- {ICON.get(r['status'], '')} {name} · {result_label(r, run, branch)}")
        out.append("")

    # What the change reaches, and the suite tests picked for it.
    imp = ctx.get("impact")
    if imp:
        areas = ", ".join(cell(a) for a in imp["areas"][:5])
        picked = (f" {_n(imp['picked'], 'suite test')} picked for it." if imp["picked"]
                  else " No suite test reaches it.")
        line = (f"🎯 **Blast radius:** {cell(imp['summary']) if imp.get('summary') else ''}"
                f"{' Areas: ' + areas + '.' if areas else ''}{picked}")
        out += [line, ""]
        if ctx.get("media"):
            out += [f"![Blast radius]({imp['image']})", ""]

    # Where the run went in the app, and what the change reaches that it never opened.
    if finished:
        out += coverage_lines(ctx.get("coverage"))

    # How the pages look against the target branch, and how accessible they are.
    if finished:
        out += page_lines(ctx.get("pages"), branch)
        out += design_lines(ctx.get("designs"))
        out += platform_lines(ctx.get("platforms"))
        if ctx.get("reviews"):
            out += [f"🔎 **Page review:** {cell(ctx['reviews'])}. Each one is on the work item, "
                    "ready to file as a bug.", ""]
    if ctx.get("ai"):
        out += [f"💬 **AI checks:** {cell(ctx['ai'])}", ""]
    # What an explorer found around the change (appmap.py), when the team turned it on.
    out += exploration_lines(ctx.get("exploration"), ctx.get("site"))

    # A section per failed or unverified criterion.
    if finished:
        out += sections(results, ctx, branch, gh, link)

    # Notes about the preview and the run.
    if pr.get("preview_url") and pr.get("preview_note") and not (run or {}).get("app_builds"):
        out += [pr["preview_note"], ""]
    if pr.get("from_fork"):
        out += [("This pull request comes from a fork, so TestNinja tests it without signing in "
                "to a test account."), ""]
    ev = ctx.get("evidence") or {}
    noise = [_n(ev["console"], "console error")] if ev.get("console") else []
    noise += [_n(ev["requests"], "failed request")] if ev.get("requests") else []
    if finished and noise:
        out += [(f"🧰 The page also logged {' and '.join(noise)} during the run; they are listed "
                f"on {link or 'the Jira work item'}."), ""]
    if finished and ev.get("crashes"):
        out += [(f"💥 The app crashed {_n(ev['crashes'], 'time')} during the run; the crash log "
                 f"is on {link or 'the Jira work item'}."), ""]

    # Earlier rounds and the commands.
    earlier = st.get("earlier") or []
    if earlier:
        rows = []
        for r in earlier:
            why = ("replaced by a re-run" if r["commit_sha"] == pr.get("head_commit")
                   else "outdated")
            rows.append(f"- `{(r['commit_sha'] or '')[:7]}`: {r['summary'] or r['state']} "
                        f"({why})")
        if gh:
            out += [f"<details><summary>Earlier rounds ({len(earlier)})</summary>", ""] + rows \
                + ["", "</details>", ""]
        else:
            out += ["**Earlier rounds**", ""] + rows + [""]
    if pr.get("state") == "open":
        tail = ("Comment `/testninja re-run` to test again, with any instructions for the tester "
                "after it. `/testninja help` lists the commands.")
        out += [f"<sub>{tail}</sub>"] if gh else ["---", f"*{tail}*"]
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


def coverage_lines(cov: dict | None) -> list[str]:
    """One line: the screens the run reached, how much of them it tried, and the screens the
    change reaches that it never opened."""
    if not cov or not cov.get("screens"):
        return []
    n = len(cov["screens"])
    line = f"🧭 **Coverage:** reached {_n(n, 'screen')}"
    if cov.get("pct") is not None:
        line += f" and tried {cov['pct']}% of what can be done on {'it' if n == 1 else 'them'}"
    line += "."
    missed = cov.get("notReached") or []
    if missed:
        names = ", ".join(f"`{m['path']}`" + (f" ({cell(m['title'])})" if m.get("title") else "")
                          for m in missed[:3])
        more = f" and {len(missed) - 3} more" if len(missed) > 3 else ""
        line += (f" Not opened, though this change reaches {'it' if len(missed) == 1 else 'them'}:"
                 f" {names}{more}.")
    return [line, ""]


def result_label(r: dict, run: dict | None, branch: str) -> str:
    if r["status"] == "failed":
        return {"failed": f"Failed, also on {branch}",
                "passed": f"**Failed**, passes on {branch}",
                "absent": f"**Failed**, not on {branch} yet"}.get(r.get("main_status") or "",
                                                                  "**Failed**")
    if r["status"] == "pending":
        return "Testing" if run and run["state"] in ("queued", "running") else "Waiting"
    if r["status"] == "could_not_verify" and (r.get("by_person") or str(
            r.get("blocker") or "").startswith("Waiting for a person")):
        return "Waiting for a person"
    if r.get("checked_by") and r["status"] == "passed":
        return "Passed, checked by hand"
    return {"passed": "Passed", "could_not_verify": "Could not verify",
            "not_tested": "Not tested", "overridden": "Accepted"}.get(r["status"], r["status"])


def callout(pr: dict, st: dict, ctx: dict, link: str, branch: str,
            finished: bool) -> tuple[str, list[str]]:
    run = st.get("current")
    results = st.get("results") or []
    status = st["status"]
    if pr.get("state") == "merged":
        return "NOTE", ["This pull request was merged."]
    if pr.get("state") in ("declined", "closed"):
        return "NOTE", ["This pull request was closed."]
    if not run:
        if status.lower().startswith("waiting for the app build"):
            # A mobile app: notes about web preview links do not apply.
            return "NOTE", [("TestNinja tests this pull request on cloud Android and iPhone "
                             "devices as soon as the TestNinja step in the pipeline hands over "
                             "the app build of this commit. This comment updates then.")]
        if pr.get("preview_note") and not pr.get("preview_url"):
            return ("CAUTION" if status == "Preview build failed" else "NOTE"), \
                [pr["preview_note"]]
        if status == "Waiting for preview":
            return "NOTE", ["TestNinja tests the preview of this commit as soon as it is ready."]
        if status in ("Queued", "Testing"):
            return "NOTE", [("The test run is about to start. This comment updates when it "
                            "finishes.")]
        return ("WARNING" if status_icon(status) == "⚠️" else "NOTE"), [status + "."]
    if run["state"] in ("queued", "running"):
        return "NOTE", [(f"**{summary_sentence(results, run['state'])}** This comment updates "
                        "when the run finishes.")]
    approval = st.get("approval")
    who = f" by {ctx['approver']}" if ctx.get("approver") else ""
    plain = [{k: v for k, v in r.items() if k != "blocker"} for r in results]
    blockers = {r.get("blocker") for r in results
                if r["status"] == "could_not_verify" and r.get("blocker")}
    summary = summary_sentence(plain if len(blockers) == 1 else results, run["state"])
    head = f"**{summary}**"
    if approval and approval["decision"] == "approved":
        return "NOTE", [(f"{head} Approved{who} on {link} for commit "
                       f"`{(pr.get('head_commit') or '')[:7]}`, so the merge can go ahead.")]
    if approval:
        reason = f": \"{cell(approval['reason'])}\"" if approval.get("reason") else "."
        return "CAUTION", [f"{head} Changes requested{who} on {link}{reason}",
                           "Push a fix and TestNinja tests the new commit."]
    if run["state"] == "error":
        why = f" ({cell(ctx['error'])})" if ctx.get("error") else ""
        return "WARNING", [(f"**The test run did not finish{why}.** Comment `/testninja re-run` "
                           "to try again.")]
    c = counts(results)
    failed = c["failed"]
    if failed and base_running(st):
        return "IMPORTANT", [head, (f"Checking whether {_n(failed, 'failure')} also "
                                   f"{'happens' if failed == 1 else 'happen'} on {branch}…")]
    if failed:
        base = st.get("baseline") or {}
        old = failed - len(new_failures(results))
        new = failed - old
        lines = [head]
        if old:
            lines.append(f"{_n(old, 'failure')} also {'happens' if old == 1 else 'happen'} on "
                         f"{branch} (commit `{(base.get('commit') or '')[:7]}`), so this pull "
                         f"request did not cause {'it' if old == 1 else 'them'}.")
        if new:
            them = "it" if new == 1 else "them"
            lines.append(f"{_n(new, 'failure')} {'is' if new == 1 else 'are'} new in this pull "
                         f"request: fix {them} and push, or approve with a reason on {link}.")
        elif old:
            lines.append(f"Review the recording on {link}; approving needs no reason for "
                         f"{'it' if old == 1 else 'them'}.")
        if base.get("note"):
            lines.append(base["note"])
        return ("CAUTION" if new else "NOTE"), lines
    if len(blockers) == 1 and not c["passed"]:
        return "WARNING", [head, blockers.pop()]
    if c["could_not_verify"]:
        return "WARNING", [head, (f"Check what blocked the tester below, then comment "
                                 f"`/testninja re-run`, or review and approve on {link}.")]
    return "TIP", [head, (f"Review the recording on {link}, then approve there to unblock the "
                         "merge.")]


def check_name(r: dict, run_screens: list[str], places: dict | None = None) -> str:
    """The criterion, with its screen when the run covered several or a non-desktop one, and its
    place when the run tested from places. A suite test picked by the blast radius shows its
    title and says it is from a suite."""
    from .screens import label
    name = (r.get("criterion") or "").split("\n")[0]
    if r.get("test_id"):
        name = f"{name} (suite test)"
    where = []
    screen = r.get("screen")
    if screen and (len(run_screens) > 1 or screen != "desktop"):
        where.append(label(screen))
    if r.get("place") and places:
        where.append("from " + (places.get(r["place"]) or r["place"]).split(" (")[0])
    return f"{name} ({', '.join(where)})" if where else name


def base_running(st: dict) -> bool:
    base = st.get("baseline")
    return bool(base and base.get("state") in ("queued", "running"))


def sections(results: list[dict], ctx: dict, branch: str, gh: bool, link: str) -> list[str]:
    """A section per failed or unverified criterion: the evidence a reviewer needs first."""
    problems = [r for r in results if r["status"] in ("failed", "could_not_verify")]
    if not problems:
        return []
    out: list[str] = []
    details = ctx.get("details") or {}
    media = bool(ctx.get("media") and ctx.get("run_id"))
    blockers = {r.get("blocker") for r in problems if r["status"] == "could_not_verify"}
    # Unverified criteria that share one blocker are one section; the callout names it.
    shared = [r for r in problems if r["status"] == "could_not_verify"] if len(blockers) == 1 \
        else []
    if shared:
        nums = ", ".join(str(r["position"]) for r in shared)
        title = (f"Criterion {nums} could not be verified" if len(shared) == 1
                 else f"Criteria {nums} could not be verified")
        first = details.get(shared[0]["position"], {})
        body = clean(first.get("observed"))
        extra = [body, ""] if body and body != clean(shared[0].get("blocker")) else []
        pictures = picture(shared[0], first, ctx, gh) if media else []
        if extra or pictures:
            out += [f"#### ⚠️ {title}", ""] + extra + pictures
    rest = [r for r in problems if r not in shared]
    for r in rest[:MAX_SECTIONS]:
        d = details.get(r["position"], {})
        out += [f"#### {ICON[r['status']]} {r['position']}. "
                f"{cell(check_name(r, ctx.get('screens') or [], ctx.get('places')))}", ""]
        if r["status"] == "could_not_verify" and r.get("blocker"):
            out += [f"**Could not verify:** {clean(r['blocker'], 300)}", ""]
        if d.get("expected"):
            out += [f"**Expected:** {clean(d['expected'])}", ""]
        observed = clean(d.get("observed"))
        if observed:
            out += (["**Observed:**", "", observed, ""] if observed.startswith("- ")
                    else [f"**Observed:** {observed}", ""])
        a = (ctx.get("analyses") or {}).get(r["position"])
        if a:
            from .analysis import cause_line
            line = cause_line(a)
            if line:
                label, _, cause = line.partition(": ")
                out += [f"🔎 **{label}:** {clean(cause, 400)}", ""]
            code = a.get("code")
            if code and code.get("file"):
                focus = next((x for x in code.get("lines") or [] if x.get("focus")), None)
                at = f"#L{focus['n']}" if focus and focus.get("n") else ""
                out += [f"Look at `{cell(code['file'])}{at.replace('#L', ':')}`"
                        + (f": {clean(code.get('why'), 160)}" if code.get("why") else ""), ""]
        if media:
            out += picture(r, d, ctx, gh)
    if len(rest) > MAX_SECTIONS:
        out += [f"{_n(len(rest) - MAX_SECTIONS, 'more criterion')} on {link}.", ""]
    has_evidence = any(d.get("shot") or d.get("clip") for d in details.values()) or \
        (ctx.get("evidence") or {}).get("recording")
    if not media and has_evidence:
        out += [f"Screenshots and the recording are on {link}.", ""]
    return out


def page_lines(pages: dict | None, branch: str) -> list[str]:
    """Visual changes and accessibility of the pages the tester visited (pagechecks.py)."""
    if not pages:
        return []
    out: list[str] = []
    where = f"`{pages['compareLabel']}`" if pages.get("compareLabel") else branch
    v = pages.get("visual") or {}
    if v.get("compared"):
        if v.get("changed"):
            line = (f"👁️ **Visual changes:** {v['changed']} of {_n(v['compared'], 'page')} "
                    f"{'looks' if v['changed'] == 1 else 'look'} different from {where}")
            if v.get("rejected"):
                line += f"; {_n(v['rejected'], 'page')} rejected on the work item."
            elif v.get("unexplained"):
                line += f"; {_n(v['unexplained'], 'change')} the work item does not explain."
            elif v.get("accepted") and v["accepted"] >= v["changed"]:
                line += "; accepted as the new look on the work item."
            elif v.get("unreviewed"):
                line += ("; look at it on the work item to accept or reject it."
                         if v["changed"] == 1 else
                         "; look at them on the work item to accept or reject them.")
            else:
                line += ", all explained by the work item."
            out += [line]
            for c in pages.get("unexplainedChanges") or []:
                out.append(f"- `{cell(c['path'])}` ({c['screen']}): {cell(c.get('what'))}")
            for r in pages.get("reviews") or []:
                if r["decision"] != "rejected" and not r.get("note"):
                    continue   # the line above already says it was accepted
                said = f": {cell(r['note'])}" if r.get("note") else ""
                out.append(f"- `{cell(r['path'])}` ({r['screen']}): "
                           + ("rejected by a reviewer" if r["decision"] == "rejected"
                              else "accepted as the new look") + said)
        else:
            out += [f"👁️ **Visual changes:** none, {_n(v['compared'], 'page')} look the same as "
                    f"{where}."]
        out.append("")
    a = pages.get("a11y")
    if a:
        std = a.get("standard") or "WCAG"
        sev = a.get("newBySeverity") or {}
        worst = ", ".join(f"{sev[k]} {k}" for k in ("critical", "serious", "moderate", "minor")
                          if sev.get(k))
        if a.get("new") is not None:
            if a["new"]:
                line = (f"♿ **Accessibility ({std}):** {_n(a['new'], 'new issue')} in this pull "
                        f"request ({worst}); {a.get('before') or 0} already on {where}.")
            else:
                line = (f"♿ **Accessibility ({std}):** no new issues; "
                        f"{_n(a['issues'], 'issue') if a['issues'] else 'none'} already on {where}.")
        else:
            line = (f"♿ **Accessibility ({std}):** {_n(a['issues'], 'issue')} on "
                    f"{_n(a['audited'], 'page')}.")
        if a.get("score") is not None:
            line += f" Score {a['score']}%."
        out.append(line)
        for x in pages.get("newIssues") or []:
            paths = x.get("paths") or [x.get("path") or "/"]
            where_on = " and ".join(f"`{cell(p)}`" for p in paths[:3]) + (
                f" and {len(paths) - 3} more pages" if len(paths) > 3 else "")
            out.append(f"- {x['impact']}: {cell(x.get('help'))} ({_n(x['count'], 'element')} "
                       f"on {where_on})")
        out.append("")
    return out


def picture(r: dict, d: dict, ctx: dict, gh: bool) -> list[str]:
    """The step's clip (or screenshot), opening the recording at that step."""
    from .media import media_url, watch_url
    run_id = ctx["run_id"]
    watch = watch_url(run_id, r["position"], for_pr=True) if (ctx.get("evidence") or {}).get("recording") \
        else None
    name = (f"criterion-{r['position']}.gif" if d.get("clip")
            else f"criterion-{r['position']}.png" if d.get("shot") else None)
    out: list[str] = []
    if name:
        alt = f"Criterion {r['position']}: what the tester saw"
        img = media_url(run_id, name)
        if gh:
            tag = f'<img src="{img}" alt="{alt}" width="640">'
            out += [f'<a href="{watch}">{tag}</a>' if watch else tag, ""]
        else:
            out += [f"[![{alt}]({img})]({watch})" if watch else f"![{alt}]({img})", ""]
    if watch:
        at = f" from {_clock(d.get('started'))}" if d.get("started") is not None else ""
        out += [f"▶️ [Watch this step in the recording{at}]({watch})", ""]
    return out


async def design_summary(conn, run_id: str) -> dict | None:
    """The run's designs against Figma, counted (design.py)."""
    rows = await (await conn.execute(
        """select state, differences, review, frame_name, path from design_checks
           where run_id = %s""", (run_id,))).fetchall()
    if not rows:
        return None
    drift = [r for r in rows if r[0] == "drift"]
    diffs = sum(sum(1 for d in (r[1] or []) if not d.get("content")) for r in drift)
    return {"checked": sum(1 for r in rows if r[0] in ("match", "drift")), "drift": len(drift),
            "differences": diffs,
            "accepted": sum(1 for r in drift if (r[2] or {}).get("decision") == "accepted"),
            "rejected": [{"frame": r[3], "path": r[4], "note": (r[2] or {}).get("note")}
                         for r in drift if (r[2] or {}).get("decision") == "rejected"],
            "frames": [{"frame": r[3], "path": r[4],
                        "n": sum(1 for d in (r[1] or []) if not d.get("content"))}
                       for r in drift if not r[2]][:3]}


async def platform_summary(conn, run_id: str) -> dict | None:
    """The run's checks compared across platforms, counted (platforms.py)."""
    rows = await (await conn.execute(
        """select screen_a, screen_b, label_a, label_b, differences, criterion from platform_checks
           where run_id = %s""", (run_id,))).fetchall()
    if not rows:
        return None
    real = [(r, [d for d in (r[4] or []) if not d.get("platformNormal") and not d.get("expected")])
            for r in rows]
    return {"pair": f"{rows[0][2] or rows[0][0]} and {rows[0][3] or rows[0][1]}",
            "ios": rows[0][0] == "ios", "checks": len(rows),
            "different": sum(1 for _, d in real if d), "differences": sum(len(d) for _, d in real),
            "top": [d[0]["what"] for _, d in real if d][:3]}


def design_lines(s: dict | None) -> list[str]:
    if not s or not s.get("checked"):
        return []
    if not s["drift"]:
        return [f"🎨 **Design:** {_n(s['checked'], 'screen')} "
                f"{'follows' if s['checked'] == 1 else 'follow'} the Figma design.", ""]
    line = (f"🎨 **Design:** {s['drift']} of {_n(s['checked'], 'screen')} "
            f"{'differs' if s['drift'] == 1 else 'differ'} from Figma "
            f"({_n(s['differences'], 'difference')})")
    if s["rejected"]:
        line += f"; {_n(len(s['rejected']), 'design')} rejected on the work item."
    elif s["accepted"] >= s["drift"]:
        line += "; accepted as intended on the work item."
    else:
        line += "; review them on the work item."
    out = [line]
    for f in s["frames"]:
        out.append(f"- {cell(f['frame'] or 'Frame')}" + (f" on `{cell(f['path'])}`" if f.get("path")
                                                          else "") + f": {_n(f['n'], 'difference')}")
    for r in s["rejected"]:
        out.append(f"- {cell(r['frame'] or 'Frame')}: rejected" + (f": {cell(r['note'])}"
                                                                     if r.get("note") else ""))
    return out + [""]


def platform_lines(s: dict | None) -> list[str]:
    if not s:
        return []
    head = "📱 **iPhone and Android:**" if s["ios"] else f"🔀 **{cell(s['pair'])}:**"
    if not s["differences"]:
        return [f"{head} {_n(s['checks'], 'check')} look the same on both.", ""]
    out = [f"{head} {_n(s['differences'], 'difference')} on {s['different']} of "
           f"{_n(s['checks'], 'check')} compared side by side."]
    out += [f"- {cell(t)}" for t in s["top"]]
    return out + [""]


def exploration_lines(e: dict | None, site: str | None) -> list[str]:
    if not e:
        return []
    if e["state"] == "running":
        return ["🧭 **Exploring around this change:** an explorer is going through the screens "
                "it reaches; this comment updates when it is done.", ""]
    new = e.get("newScreens") or []
    line = (f"🧭 **Explored around this change:** {_n(e['screens'], 'screen')}"
            + (f", {len(new)} new ({', '.join('`' + cell(n['path']) + '`' for n in new[:3])}"
               f"{' and more' if len(new) > 3 else ''})" if new else "")
            + (f", {_n(e['problems'], 'problem')} found." if e["problems"] else ", no problems found."))
    out = [line]
    for p in e.get("top") or []:
        out.append(f"- {cell(p['title'])} on `{cell(p['path'])}`")
    return out + [""]
