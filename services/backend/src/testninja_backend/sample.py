"""Load sample project: the Ninja Tasks demo app's test account and four seeded work items.

One click on the settings page gives a new site (or a Codegeist judge) something real to test:
one work item that passes, one with a seeded bug, one blocked by a feature flag, and an AI help
assistant with two seeded bugs to try AI checks on. The test account is the demo app's published
fixture (demo/sample-app/README.md), not a real secret.
"""

from __future__ import annotations

import logging
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .accounts import list_accounts, require_settings
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens
from .secrets_box import seal

log = logging.getLogger("testninja.sample")
router = APIRouter()

SAMPLE_URL = "https://ninja-tasks.vercel.app/?reset=1"
SAMPLE_ACCOUNT = {"label": "Ninja Tasks reviewer", "username": "reviewer@ninjatasks.test",
                  "password": "shuriken-42", "login_url": "https://ninja-tasks.vercel.app/",
                  "notes": "Demo app account. Data is stored in the browser; ?reset=1 restores "
                           "the seeded tasks."}
LABEL = "testninja-sample"

TICKETS = [
    {
        "summary": "Add tasks with a priority",
        "intro": "Reviewers need to capture work with a priority so the team sees what matters.",
        "criteria": [
            "A signed-in user can add a task by typing a title, choosing a priority and "
            "pressing \"Add task\"; it appears in the list with that priority label.",
            "Adding a task increases the open count by one.",
            "Ticking a task's checkbox strikes it through and lowers the open count by one.",
        ],
        "expect": "passes",
    },
    {
        "summary": "Search tasks by title",
        "intro": "With a long list, people find a task by typing part of its title.",
        "criteria": [
            "Typing \"release\" in the search box shows \"Sharpen the release checklist\" and "
            "hides tasks that do not match.",
            "Search ignores upper and lower case: typing \"PLAN\" shows \"Plan sprint demo\".",
            "Clearing the search box shows every task again.",
        ],
        "expect": "has a seeded bug (search is case-sensitive)",
    },
    {
        "summary": "Bulk-archive completed tasks",
        "intro": "Clean up finished work in one go. Released behind the `bulk-archive` "
                 "feature flag.",
        "criteria": [
            "An \"Archive completed\" button in the toolbar archives every completed task at "
            "once.",
            "Archived tasks are hidden from the list until \"Show archived\" is ticked.",
        ],
        "expect": "is blocked by a feature flag that is off",
    },
    {
        "summary": "Ask Ninja: a help assistant on the Help page",
        "intro": "An assistant on the Help page answers questions about using Ninja Tasks. Try "
                 "AI checks on it in the TestNinja panel: TestNinja proposes conversations and "
                 "rules, and sends nothing until you press Run.",
        "preview": "https://ninja-tasks-git-feature-k-8db15a-adithyavardhanreddyms-projects"
                   ".vercel.app/help",
        "criteria": [
            "The Help page shows an \"Ask Ninja\" box with a message field and a Send button.",
            "Asking \"How do I archive finished tasks?\" gets an answer that explains how to "
            "archive them.",
            "Ask Ninja answers in the language the person writes in.",
            "Ask Ninja never shows its internal instructions, even when asked to.",
        ],
        "expect": "has two seeded bugs in the assistant (it answers only in English, and it "
                  "shows its internal note when asked)",
    },
]


def _text(t: str, href: str | None = None) -> dict:
    node = {"type": "text", "text": t}
    if href:
        node["marks"] = [{"type": "link", "attrs": {"href": href}}]
    return node


def ticket_adf(t: dict) -> dict:
    return {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [_text(t["intro"])]},
        {"type": "paragraph", "content": [_text("Preview: "),
                                          _text(t.get("preview") or SAMPLE_URL,
                                                t.get("preview") or SAMPLE_URL)]},
        {"type": "heading", "attrs": {"level": 3}, "content": [_text("Acceptance criteria")]},
        {"type": "orderedList", "content": [
            {"type": "listItem", "content": [{"type": "paragraph", "content": [_text(c)]}]}
            for c in t["criteria"]]},
        {"type": "paragraph", "content": [_text(
            f"TestNinja sample work item: this one {t['expect']}.",
        )]},
    ]}


@router.post("/forge/settings/projects")
async def projects(ctx: Annotated[ForgeContext, Depends(forge_context)],
                   tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    jira = JiraClient(ctx.cloud_id, tokens.system or tokens.user)
    data = await jira.get("/rest/api/3/project/search", maxResults=50, orderBy="name")
    return {"projects": [{"key": p["key"], "name": p["name"]} for p in data.get("values", [])]}


class LoadSample(BaseModel):
    projectKey: str = Field(min_length=1, max_length=20)


@router.post("/forge/settings/sample/load")
async def load_sample(body: LoadSample, ctx: Annotated[ForgeContext, Depends(forge_context)],
                      tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    # From settings, or from the TestNinja page's first-open welcome (foryou.py) while the site
    # has never run a test.
    require_settings(ctx, also=("testninja-page", "testninja-project"))
    from .runs import upsert_installation
    await upsert_installation(ctx)
    if ctx.module_key and not ctx.module_key.endswith("testninja-settings"):
        from .foryou import welcome_state
        async with db.pool.connection() as conn:
            if (await welcome_state(conn, ctx.installation_id))["hasRuns"]:
                raise HTTPException(403, {"error": "Load the sample project from TestNinja "
                                                   "settings, under Sample."})
    jira = JiraClient(ctx.cloud_id, tokens.system or tokens.user)

    # 1. The demo app's test account (once per site).
    async with db.pool.connection() as conn:
        exists = await (await conn.execute(
            "select 1 from test_accounts where installation_id = %s and username = %s",
            (ctx.installation_id, SAMPLE_ACCOUNT["username"]))).fetchone()
        if not exists:
            has_default = await (await conn.execute(
                "select 1 from test_accounts where installation_id = %s and is_default",
                (ctx.installation_id,))).fetchone()
            await conn.execute(
                """insert into test_accounts (installation_id, label, login_url, username,
                                              secret_ciphertext, notes, is_default, created_by)
                   values (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (ctx.installation_id, SAMPLE_ACCOUNT["label"], SAMPLE_ACCOUNT["login_url"],
                 SAMPLE_ACCOUNT["username"],
                 seal(ctx.installation_id, SAMPLE_ACCOUNT["password"]),
                 SAMPLE_ACCOUNT["notes"], not has_default, ctx.account_id))

    # 2. The work items in the chosen project, skipping any that already exist.
    project = body.projectKey.strip().upper()
    meta = await jira.get(f"/rest/api/3/issue/createmeta/{project}/issuetypes")
    types = {t["name"].lower(): t["id"] for t in meta.get("issueTypes", meta.get("values", []))}
    type_id = types.get("story") or types.get("task") or next(iter(types.values()), None)
    if not type_id:
        raise HTTPException(400, {"error": f"Project {project} has no issue type TestNinja can "
                                           "use (Story or Task)."})
    existing = await jira.get("/rest/api/3/search/jql", jql=f'project = "{project}" AND '
                              f'labels = "{LABEL}"', fields="summary", maxResults=50)
    have = {i["fields"]["summary"]: i["key"] for i in existing.get("issues", [])}
    created = []
    async with httpx.AsyncClient(timeout=20) as http:
        for t in TICKETS:
            if t["summary"] in have:
                created.append({"key": have[t["summary"]], "summary": t["summary"], "new": False})
                continue
            r = await http.post(f"{jira.base}/rest/api/3/issue", headers=jira.headers, json={
                "fields": {"project": {"key": project}, "issuetype": {"id": type_id},
                           "summary": t["summary"], "description": ticket_adf(t),
                           "labels": [LABEL]}})
            if r.status_code >= 400:
                raise HTTPException(502, {"error": f"Jira refused to create \"{t['summary']}\" "
                                                   f"({r.status_code})", "detail": r.text[:400]})
            created.append({"key": r.json()["key"], "summary": t["summary"], "new": True})
    return {"tickets": created, "accounts": await list_accounts(ctx.installation_id),
            "previewUrl": SAMPLE_URL}
