"""Confluence REST v2 calls made as the TestNinja app.

The app is one installation across Jira and Confluence on a site. Confluence calls go to the
Confluence address Forge gives for the site, with the freshest app token we hold: the one from
the last Confluence module or event if it is recent, otherwise the Jira one (which some sites
accept for Confluence too); on a 401 the other token is tried.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime, timedelta

import httpx

from . import db

log = logging.getLogger("testninja.confluence")

FRESH = timedelta(hours=3)


class ConfluenceUnavailable(Exception):
    """Confluence is not installed for TestNinja on this site, or no token works yet."""


class Confluence:
    def __init__(self, base: str, tokens: list[str]):
        self.base = base.rstrip("/")
        self.tokens = [t for t in tokens if t]

    @classmethod
    async def for_installation(cls, installation_id: str) -> "Confluence":
        async with db.pool.connection() as conn:
            row = await (await conn.execute(
                """select confluence_base_url, confluence_token, confluence_token_at,
                          system_token, cloud_id
                   from installations where installation_id = %s""",
                (installation_id,))).fetchone()
        if not row:
            raise ConfluenceUnavailable("TestNinja has not seen this site yet.")
        base, ctoken, at, jtoken, cloud_id = row
        if not base and cloud_id:
            base = f"https://api.atlassian.com/ex/confluence/{cloud_id}"
        if not base:
            raise ConfluenceUnavailable("Confluence is not connected.")
        fresh = at and datetime.now(UTC) - at < FRESH
        order = [ctoken, jtoken] if fresh else [jtoken, ctoken]
        if not any(order):
            raise ConfluenceUnavailable("No app token yet.")
        return cls(base, order)

    async def request(self, method: str, path: str, **kw) -> httpx.Response:
        last = None
        for token in self.tokens:
            async with httpx.AsyncClient(timeout=30) as http:
                r = await http.request(method, self.base + path, headers={
                    "Authorization": f"Bearer {token}", "Accept": "application/json"}, **kw)
            if r.status_code != 401:
                if r.status_code >= 400:
                    log.info("confluence %s %s: %s %s", method, path, r.status_code,
                             r.text[:300])
                return r
            last = r
        log.warning("confluence %s %s: 401 with every token (%s)", method, path,
                    last.text[:200] if last is not None else "")
        if last is None:
            raise ConfluenceUnavailable("No app token yet.")
        return last

    async def json(self, method: str, path: str, **kw):
        r = await self.request(method, path, **kw)
        if r.status_code == 401:
            raise ConfluenceUnavailable("Confluence refused TestNinja's token. Open any "
                                        "Confluence page once so TestNinja gets a fresh one.")
        if r.status_code >= 400:
            raise RuntimeError(f"Confluence answered {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else {}

    # ------------------------------------------------------------ spaces and pages

    async def spaces(self, query: str = "", limit: int = 50) -> list[dict]:
        # Every current space the app can see: team spaces come as "global", "collaboration",
        # "knowledge_base" or "onboarding"; personal spaces last.
        data = await self.json("GET", "/wiki/api/v2/spaces",
                               params={"limit": limit, "status": "current"})
        rows = sorted(data.get("results") or [], key=lambda s: (s.get("type") == "personal",
                                                                (s.get("name") or "").lower()))
        out = [{"id": s["id"], "key": s["key"], "name": s.get("name"),
                "homepageId": s.get("homepageId")} for s in rows]
        q = query.strip().lower()
        return [s for s in out if not q or q in (s["name"] or "").lower() or q in s["key"].lower()]

    async def space(self, key: str) -> dict | None:
        data = await self.json("GET", "/wiki/api/v2/spaces", params={"keys": key})
        res = data.get("results") or []
        return {"id": res[0]["id"], "key": res[0]["key"], "name": res[0].get("name"),
                "homepageId": res[0].get("homepageId")} if res else None

    async def page(self, page_id: str, body: bool = True) -> dict | None:
        r = await self.request("GET", f"/wiki/api/v2/pages/{page_id}",
                               params={"body-format": "atlas_doc_format"} if body else {})
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise RuntimeError(f"Confluence answered {r.status_code}: {r.text[:200]}")
        data = r.json()
        adf = None
        value = ((data.get("body") or {}).get("atlas_doc_format") or {}).get("value")
        if value:
            try:
                adf = json.loads(value)
            except ValueError:
                adf = None
        return {"id": data["id"], "title": data.get("title"), "spaceId": data.get("spaceId"),
                "version": (data.get("version") or {}).get("number"), "adf": adf,
                "status": data.get("status"),
                "url": ((data.get("_links") or {}).get("base") or "")
                + ((data.get("_links") or {}).get("webui") or "")}

    async def create_page(self, space_id: str, title: str, adf: dict,
                          parent_id: str | None = None) -> dict:
        body = {"spaceId": space_id, "status": "current", "title": title,
                "body": {"representation": "atlas_doc_format", "value": json.dumps(adf)}}
        if parent_id:
            body["parentId"] = parent_id
        data = await self.json("POST", "/wiki/api/v2/pages", json=body)
        return {"id": data["id"], "title": data.get("title"),
                "version": (data.get("version") or {}).get("number"),
                "url": ((data.get("_links") or {}).get("base") or "")
                + ((data.get("_links") or {}).get("webui") or "")}

    async def update_page(self, page_id: str, title: str, adf: dict, version: int,
                          message: str) -> dict:
        data = await self.json("PUT", f"/wiki/api/v2/pages/{page_id}", json={
            "id": page_id, "status": "current", "title": title,
            "body": {"representation": "atlas_doc_format", "value": json.dumps(adf)},
            "version": {"number": version + 1, "message": message}})
        return {"id": data["id"], "version": (data.get("version") or {}).get("number")}

    async def find_page(self, space_id: str, title: str) -> dict | None:
        data = await self.json("GET", "/wiki/api/v2/pages",
                               params={"space-id": space_id, "title": title, "limit": 5})
        res = [p for p in data.get("results") or [] if p.get("status") == "current"]
        return {"id": res[0]["id"], "title": res[0]["title"]} if res else None

    async def search_pages(self, text: str, limit: int = 10) -> list[dict]:
        cql = f'type = page AND title ~ "{text.replace(chr(34), "")}*"' if text.strip() \
            else "type = page order by lastmodified desc"
        data = await self.json("GET", "/wiki/rest/api/search", params={"cql": cql,
                                                                        "limit": limit})
        out = []
        for r in data.get("results") or []:
            c = r.get("content") or {}
            if c.get("id"):
                out.append({"id": c["id"], "title": c.get("title") or r.get("title"),
                            "space": ((r.get("resultGlobalContainer") or {}).get("title"))})
        return out

    async def put_attachment(self, page_id: str, name: str, data: bytes, mime: str) -> dict:
        """Add a file to a page, or a new version of the file with the same name. Returns its
        media file id, for an ADF media node."""
        last = None
        for token in self.tokens:
            async with httpx.AsyncClient(timeout=60) as http:
                r = await http.put(f"{self.base}/wiki/rest/api/content/{page_id}/child/attachment",
                                   headers={"Authorization": f"Bearer {token}",
                                            "X-Atlassian-Token": "nocheck",
                                            "Accept": "application/json"},
                                   files={"file": (name, data, mime)},
                                   data={"minorEdit": "true"})
            if r.status_code != 401:
                last = r
                break
            last = r
        if last is None or last.status_code >= 400:
            raise RuntimeError(f"Confluence answered {last.status_code if last is not None else '?'}"
                               f": {(last.text if last is not None else '')[:200]}")
        res = last.json()
        item = (res.get("results") or [res])[0]
        ext = item.get("extensions") or {}
        return {"id": item.get("id"), "fileId": ext.get("fileId"),
                "collection": ext.get("collectionName") or f"contentId-{page_id}"}

    async def set_property(self, page_id: str, key: str, value: dict) -> None:
        """Create or update one content property on a page (the byline reads one)."""
        data = await self.json("GET", f"/wiki/api/v2/pages/{page_id}/properties",
                               params={"key": key})
        found = (data.get("results") or [None])[0]
        if found:
            await self.json("PUT", f"/wiki/api/v2/pages/{page_id}/properties/{found['id']}",
                            json={"key": key, "value": value,
                                  "version": {"number": found["version"]["number"] + 1}})
        else:
            await self.json("POST", f"/wiki/api/v2/pages/{page_id}/properties",
                            json={"key": key, "value": value})


# ---------------------------------------------------------------- ADF as text

def adf_text(node, limit: int = 20000) -> str:
    """Readable text of an ADF document: paragraphs and list items on their own lines,
    headings marked with #, table cells separated by |."""
    out: list[str] = []

    def walk(n, depth=0):
        if isinstance(n, list):
            for x in n:
                walk(x, depth)
            return
        if not isinstance(n, dict):
            return
        t = n.get("type")
        if t == "text":
            out.append(n.get("text", ""))
            return
        if t in ("mention", "emoji"):
            out.append((n.get("attrs") or {}).get("text") or "")
            return
        if t == "inlineCard":
            out.append((n.get("attrs") or {}).get("url") or "")
            return
        if t == "hardBreak":
            out.append("\n")
            return
        if t == "heading":
            out.append("\n" + "#" * int((n.get("attrs") or {}).get("level", 2)) + " ")
            walk(n.get("content"), depth)
            out.append("\n")
            return
        if t == "listItem":
            out.append("\n" + "  " * depth + "- ")
            walk(n.get("content"), depth + 1)
            return
        if t in ("tableCell", "tableHeader"):
            out.append(" | ")
            walk(n.get("content"), depth)
            return
        if t == "tableRow":
            out.append("\n")
            walk(n.get("content"), depth)
            return
        if t in ("paragraph", "codeBlock", "blockquote", "panel", "expand"):
            walk(n.get("content"), depth)
            out.append("\n")
            return
        walk(n.get("content"), depth)

    walk(node)
    text = re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()
    return text[:limit]


def sections(adf: dict | None) -> list[tuple[str | None, list[dict]]]:
    """Top-level content split at level-2 headings: [(heading text or None, nodes)], the
    heading node itself first in its section's nodes."""
    out: list[tuple[str | None, list[dict]]] = [(None, [])]
    for node in (adf or {}).get("content") or []:
        if node.get("type") == "heading" and (node.get("attrs") or {}).get("level") == 2:
            out.append((adf_text(node).lstrip("# ").strip(), [node]))
        else:
            out[-1][1].append(node)
    return out
