"""Work that follows a finished run, after the panel and pull request are up to date:

- bugs created from a criterion that now passes get a comment saying so (once);
- the Confluence test report pages of the work item are updated (report_pages.py).
"""

from __future__ import annotations

import logging

from . import db

log = logging.getLogger("testninja.followups")


def fixed_adf(issue_key: str, criterion: str, commit: str | None, site: str) -> dict:
    text = [{"type": "text", "text": "TestNinja re-tested this on "},
            {"type": "inlineCard", "attrs": {"url": f"{site}/browse/{issue_key}"}},
            {"type": "text", "text": f" and the check now passes: \"{criterion}\""
                                     + (f" (commit {commit[:7]})." if commit else ".")}]
    return {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": text},
        {"type": "paragraph", "content": [{"type": "text", "text":
                                           "If the bug is fixed, it can be closed."}]}]}


async def report_fixed_bugs(run_id: str) -> int:
    from .reports import post_comment, site
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select installation_id, issue_key, commit_sha, purpose, state from runs "
            "where id = %s", (run_id,))).fetchone()
        if not row or row[3] != "test" or row[4] != "finished":
            return 0
        installation_id, key, commit = row[0], row[1], row[2]
        passed = {c.lower() for (c,) in await (await conn.execute(
            """select criterion from criterion_results where run_id = %s
               and status = 'passed'""", (run_id,))).fetchall()}
        links = await (await conn.execute(
            """select id, bug_key, criterion from bug_links where installation_id = %s
               and issue_key = %s and fixed_reported_at is null""",
            (installation_id, key))).fetchall()
    if not passed or not links:
        return 0
    _, _, site_url = await site(installation_id)
    told = 0
    for link_id, bug, criterion in links:
        if criterion.lower() not in passed:
            continue
        if await post_comment(installation_id, bug,
                              fixed_adf(key, criterion, commit, (site_url or "").rstrip("/"))):
            told += 1
            async with db.pool.connection() as conn:
                await conn.execute(
                    """update bug_links set fixed_run_id = %s, fixed_reported_at = now()
                       where id = %s""", (run_id, link_id))
    return told


async def on_run_finished(run_id: str) -> None:
    try:
        await report_fixed_bugs(run_id)
    except Exception:  # noqa: BLE001
        log.exception("bug follow-up for %s", run_id)
    try:
        from . import report_pages
        await report_pages.on_run_finished(run_id)
    except Exception:  # noqa: BLE001
        log.exception("report pages for %s", run_id)
