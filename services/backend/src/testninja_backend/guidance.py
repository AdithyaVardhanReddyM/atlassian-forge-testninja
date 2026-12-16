"""What the tester reads in Confluence before testing a work item.

  guide      the team's testing guide page (how to sign in, roles, test data, areas to avoid)
  notes      Testing notes on the report pages of the work item's epic or project
  known      Known issues on those pages
  specs      Confluence pages linked to the work item (specs, designs, how-tos)

Each part is cut to a size the model reads comfortably. Nothing here may stop a run: when
Confluence cannot be read, the run goes ahead without it.
"""

from __future__ import annotations

import logging
import re

from . import db
from .confluence import Confluence, ConfluenceUnavailable, adf_text, sections

log = logging.getLogger("testninja.guidance")

GUIDE_CHARS, NOTES_CHARS, SPEC_CHARS, MAX_SPECS = 6000, 2500, 3500, 2
PAGE_ID = re.compile(r"(?:pageId=|/pages/(?:edit-v2/)?)(\d+)")


def page_id_from(url: str) -> str | None:
    m = PAGE_ID.search(url or "")
    return m.group(1) if m else None


async def linked_pages(installation_id: str, issue_key: str) -> list[str]:
    """Confluence pages linked to a work item (its "Confluence pages" links)."""
    from .report_pages import jira_for
    found = await jira_for(installation_id)
    if not found:
        return []
    jira, _ = found
    try:
        links = await jira.get(f"/rest/api/3/issue/{issue_key}/remotelink")
    except Exception as err:  # noqa: BLE001
        log.info("remote links of %s: %s", issue_key, err)
        return []
    ids = []
    for link in links or []:
        app = ((link.get("application") or {}).get("type") or "").lower()
        url = (link.get("object") or {}).get("url") or ""
        if "confluence" in app or "/wiki/" in url:
            pid = page_id_from(url) or (link.get("globalId") or "").rpartition("pageId=")[2]
            if pid and pid.isdigit() and pid not in ids:
                ids.append(pid)
    return ids


async def for_run(installation_id: str, issue_key: str) -> dict | None:
    from .report_pages import KNOWN, NOTES, groups_for, page_settings
    try:
        settings = await page_settings(installation_id)
        cf = await Confluence.for_installation(installation_id)
    except ConfluenceUnavailable:
        return None
    except Exception:  # noqa: BLE001
        log.exception("guidance setup")
        return None
    out: dict = {}
    try:
        if settings["guidePageId"]:
            page = await cf.page(settings["guidePageId"])
            if page and page.get("adf"):
                out["guide"] = {"title": page["title"],
                                "text": adf_text(page["adf"], GUIDE_CHARS)}
        refs = [(g["kind"], g["ref"]) for g in await groups_for(installation_id, issue_key,
                                                                 settings)]
        if refs:
            async with db.pool.connection() as conn:
                rows = await (await conn.execute(
                    """select kind, ref, page_id, title from report_pages
                       where installation_id = %s""", (installation_id,))).fetchall()
            notes, known, titles = [], [], []
            for kind, ref, page_id, title in rows:
                if (kind, ref) not in refs or kind == "release":
                    continue
                page = await cf.page(page_id)
                if not page or not page.get("adf"):
                    continue
                titles.append(page["title"])
                for name, nodes in sections(page["adf"]):
                    text = adf_text({"type": "doc", "content": nodes[1:]}, NOTES_CHARS)
                    if name == NOTES and text:
                        notes.append(text)
                    if name == KNOWN and text:
                        known.append(text)
            if notes:
                out["notes"] = "\n".join(notes)[:NOTES_CHARS]
            if known:
                out["known"] = "\n".join(known)[:NOTES_CHARS]
            if titles:
                out["reportPages"] = titles
        if settings["readLinked"]:
            specs = []
            for pid in (await linked_pages(installation_id, issue_key))[:MAX_SPECS]:
                page = await cf.page(pid)
                if page and page.get("adf"):
                    specs.append({"title": page["title"],
                                  "text": adf_text(page["adf"], SPEC_CHARS)})
            if specs:
                out["specs"] = specs
    except ConfluenceUnavailable as err:
        log.info("guidance for %s: %s", issue_key, err)
    except Exception:  # noqa: BLE001
        log.exception("guidance for %s", issue_key)
    return out or None
