"""Site-wide review rules (settings page): how many people must approve a commit, which Jira
group they must belong to, whether authors may approve their own pull requests, and which coding
agent a failure is handed to on the pull request."""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .accounts import require_settings
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens

router = APIRouter()

AGENT = re.compile(r"^@[A-Za-z0-9][A-Za-z0-9_.-]{0,38}(\[bot\])?$")
KNOWN_AGENTS = [{"value": "@claude", "label": "Claude Code (@claude)"},
                {"value": "@copilot", "label": "GitHub Copilot coding agent (@copilot)"},
                {"value": "@codex", "label": "OpenAI Codex (@codex)"},
                {"value": "@cursor", "label": "Cursor Background Agent (@cursor)"}]


async def view(installation_id: str) -> dict:
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select approvals_required, approver_group_id, approver_group_name,
                      allow_self_approval, coding_agent
               from installations where installation_id = %s""",
            (installation_id,))).fetchone()
    if not row:
        return {"approvalsRequired": 1, "group": None, "allowSelfApproval": False,
                "codingAgent": None, "knownAgents": KNOWN_AGENTS}
    return {"approvalsRequired": row[0] or 1,
            "group": {"id": row[1], "name": row[2]} if row[1] else None,
            "allowSelfApproval": bool(row[3]), "codingAgent": row[4],
            "knownAgents": KNOWN_AGENTS}


@router.post("/forge/settings/rules")
async def rules_get(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    return await view(ctx.installation_id)


class Group(BaseModel):
    id: str = Field(max_length=100)
    name: str = Field(max_length=255)


class Rules(BaseModel):
    approvalsRequired: int = Field(ge=1, le=5)
    group: Group | None = None
    codingAgent: str | None = Field(default=None, max_length=40)


@router.post("/forge/settings/rules/save")
async def rules_save(body: Rules, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    agent = (body.codingAgent or "").strip() or None
    if agent and not agent.startswith("@"):
        agent = "@" + agent
    if agent and not AGENT.match(agent):
        raise HTTPException(400, {"error": "Write the coding agent as it is mentioned on a pull "
                                           "request, such as @claude."})
    from .runs import upsert_installation
    await upsert_installation(ctx)
    async with db.pool.connection() as conn:
        await conn.execute(
            """update installations set approvals_required = %s, approver_group_id = %s,
                      approver_group_name = %s, coding_agent = %s
               where installation_id = %s""",
            (body.approvalsRequired, body.group.id if body.group else None,
             body.group.name if body.group else None, agent, ctx.installation_id))
    return await view(ctx.installation_id)


class GroupQuery(BaseModel):
    query: str = Field(default="", max_length=100)


@router.post("/forge/settings/groups")
async def groups(body: GroupQuery, ctx: Annotated[ForgeContext, Depends(forge_context)],
                 tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """Jira groups whose name matches, for the approver group picker."""
    token = tokens.user or tokens.system
    if not token or not ctx.cloud_id:
        return {"groups": []}
    data = await JiraClient(ctx.cloud_id, token).get("/rest/api/3/groups/picker",
                                                     query=body.query.strip(), maxResults=20)
    return {"groups": [{"id": g.get("groupId"), "name": g.get("name")}
                       for g in data.get("groups") or [] if g.get("groupId")]}
