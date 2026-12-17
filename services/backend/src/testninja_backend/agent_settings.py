"""The Agent tab of TestNinja settings: what starts a run without anyone pressing Run, which
screens such runs cover, and the keys other agents (MCP clients) connect with."""

from __future__ import annotations

import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .accounts import require_settings
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens
from .mcp_server import hash_key, new_key

router = APIRouter()
MAX_KEYS = 20


async def remember(ctx: ForgeContext, tokens: ForgeTokens) -> None:
    """Keep the site's app token: runs other agents start read the work item with it."""
    from .pullrequests import remember as keep
    await keep(ctx, tokens)


async def view(ctx: ForgeContext, tokens: ForgeTokens | None = None) -> dict:
    from .previews import public_url
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select start_statuses, agent_screens, agent_places from installations "
            "where installation_id = %s",
            (ctx.installation_id,))).fetchone()
        keys = await (await conn.execute(
            """select id, label, key_hint, created_at, last_used_at from agent_keys
               where installation_id = %s and revoked_at is null order by created_at""",
            (ctx.installation_id,))).fetchall()
    statuses = []
    token = tokens and (tokens.system or tokens.user)
    if token and ctx.cloud_id:
        try:
            for s in await JiraClient(ctx.cloud_id, token).get("/rest/api/3/status"):
                statuses.append({"id": str(s["id"]), "name": s["name"],
                                 "category": (s.get("statusCategory") or {}).get("key")})
        except Exception:  # noqa: BLE001  (the picker then shows only the saved statuses)
            statuses = []
    seen, unique = set(), []
    for s in sorted(statuses, key=lambda s: ({"new": 0, "indeterminate": 1}.get(s["category"], 2),
                                             s["name"].lower())):
        if s["name"].lower() not in seen:
            seen.add(s["name"].lower())
            unique.append(s)
    return {
        "startStatuses": row[0] if row else [],
        "screens": list(row[1]) if row and row[1] else ["desktop"],
        "places": list(row[2]) if row and row[2] else [],
        "statuses": unique,
        "mcpUrl": f"{public_url()}/mcp",
        "keys": [{"id": str(k[0]), "label": k[1], "hint": k[2],
                  "createdAt": k[3].isoformat(),
                  "lastUsedAt": k[4].isoformat() if k[4] else None} for k in keys],
    }


@router.post("/forge/settings/agent")
async def agent_settings(ctx: Annotated[ForgeContext, Depends(forge_context)],
                         tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    require_settings(ctx)
    await remember(ctx, tokens)
    return await view(ctx, tokens)


class Status(BaseModel):
    id: str = Field(max_length=40)
    name: str = Field(max_length=100)


class AgentSettings(BaseModel):
    startStatuses: list[Status] = Field(default_factory=list, max_length=10)
    screens: list[Literal["desktop", "tablet", "phone", "firefox", "edge", "safari"]] = Field(
        min_length=1, max_length=6)
    places: list[str] = Field(default_factory=list, max_length=6)


@router.post("/forge/settings/agent/save")
async def save(body: AgentSettings, ctx: Annotated[ForgeContext, Depends(forge_context)],
               tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    from .screens import normalise
    require_settings(ctx)
    await remember(ctx, tokens)
    from .places import normalise as known_places
    async with db.pool.connection() as conn:
        await conn.execute(
            """update installations set start_statuses = %s, agent_screens = %s,
                      agent_places = %s
               where installation_id = %s""",
            (json.dumps([s.model_dump() for s in body.startStatuses]), normalise(body.screens),
             await known_places(conn, ctx.installation_id, body.places) or None,
             ctx.installation_id))
    return await view(ctx, tokens)


class NewKey(BaseModel):
    label: str = Field(min_length=1, max_length=80)


@router.post("/forge/settings/agent/keys/create")
async def create_key(body: NewKey, ctx: Annotated[ForgeContext, Depends(forge_context)],
                     tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    require_settings(ctx)
    await remember(ctx, tokens)
    key = new_key()
    async with db.pool.connection() as conn:
        count = (await (await conn.execute(
            """select count(*) from agent_keys where installation_id = %s
               and revoked_at is null""", (ctx.installation_id,))).fetchone())[0]
        if count >= MAX_KEYS:
            raise HTTPException(400, {"error": f"A site can have {MAX_KEYS} keys. Remove one "
                                               "you no longer use."})
        await conn.execute(
            """insert into agent_keys (installation_id, label, key_hash, key_hint, created_by)
               values (%s, %s, %s, %s, %s)""",
            (ctx.installation_id, body.label.strip(), hash_key(key), key[-4:],
             ctx.account_id))
    return {**await view(ctx, tokens), "newKey": key}


class KeyRef(BaseModel):
    id: str


@router.post("/forge/settings/agent/keys/revoke")
async def revoke_key(body: KeyRef, ctx: Annotated[ForgeContext, Depends(forge_context)],
                     tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    require_settings(ctx)
    async with db.pool.connection() as conn:
        await conn.execute(
            """update agent_keys set revoked_at = now()
               where id = %s and installation_id = %s and revoked_at is null""",
            (body.id, ctx.installation_id))
    return await view(ctx, tokens)
