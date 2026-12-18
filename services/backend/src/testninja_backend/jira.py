"""Jira REST calls made with the tokens Forge Remote sends along with each invocation.

With `auth.appSystemToken` enabled on the remote, Forge adds `x-forge-oauth-system` (the app
acting as itself) to every request; with `appUserToken`, `x-forge-oauth-user` (the app acting as
the person who clicked). Both are short-lived bearer tokens for api.atlassian.com.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx
from fastapi import Header, HTTPException


@dataclass(frozen=True)
class ForgeTokens:
    system: str | None
    user: str | None


def forge_tokens(x_forge_oauth_system: str | None = Header(default=None),
                 x_forge_oauth_user: str | None = Header(default=None)) -> ForgeTokens:
    return ForgeTokens(x_forge_oauth_system, x_forge_oauth_user)


class JiraClient:
    def __init__(self, cloud_id: str, token: str):
        if not token:
            raise HTTPException(500, {"error": "Forge did not send an app token; check the "
                                               "remote's auth settings in manifest.yml"})
        self.base = f"https://api.atlassian.com/ex/jira/{cloud_id}"
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    async def get(self, path: str, **params) -> dict:
        async with httpx.AsyncClient(timeout=20) as http:
            r = await http.get(self.base + path, headers=self.headers, params=params)
        if r.status_code == 404:
            raise HTTPException(404, {"error": "Jira says this work item does not exist or the "
                                               "app cannot see it"})
        if r.status_code >= 400:
            raise HTTPException(502, {"error": f"Jira answered {r.status_code}",
                                      "detail": r.text[:500]})
        return r.json()

    async def post(self, path: str, body: dict) -> dict:
        async with httpx.AsyncClient(timeout=20) as http:
            r = await http.post(self.base + path, headers=self.headers, json=body)
        if r.status_code >= 400:
            raise HTTPException(502 if r.status_code >= 500 else r.status_code,
                                {"error": f"Jira answered {r.status_code}",
                                 "detail": r.text[:500]})
        # Some writes answer 201 or 204 with no body (issue links, for one).
        return r.json() if r.content.strip() else {}

    async def search(self, jql: str, fields: str = "summary,status",
                     limit: int = 200) -> list[dict]:
        """Work items matching a JQL query, as far as this token can see them."""
        out: list[dict] = []
        token = None
        while len(out) < limit:
            body = {"jql": jql, "fields": fields.split(","), "maxResults": min(100, limit)}
            if token:
                body["nextPageToken"] = token
            data = await self.post("/rest/api/3/search/jql", body)
            out += data.get("issues") or []
            token = data.get("nextPageToken")
            if not token or data.get("isLast", True):
                break
        return out[:limit]

    async def issue(self, key: str) -> dict:
        return await self.get(f"/rest/api/3/issue/{key}",
                              fields="summary,description,issuetype,status,project,reporter,"
                                     "assignee")
