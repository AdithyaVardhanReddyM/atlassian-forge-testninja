"""Checks for a person: what a browser cannot check.

"The confirmation email arrives", "the payment shows in Stripe", "it works on the scanner in the
warehouse". Such a criterion is marked "[by hand]" on the work item, or handed to someone from
the panel (often a check the browser could not verify). TestNinja then:

- keeps it out of the browser run; its result waits for the person ("Waiting for a person to
  check this by hand", which blocks approval like any unverified check);
- mentions the person on the work item, once, with what to check;
- takes their answer in the panel ("It works" or "Found a problem", with a note): the result
  becomes passed or failed, shown as "Checked by hand by Riley", and counts for approval, the
  merge check and the move-to-Done rule like any other result.

A person check belongs to its run, so a new commit asks again, as approvals do.
"""

from __future__ import annotations

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .criteria import norm_criterion
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, JiraClient, forge_tokens

log = logging.getLogger("testninja.personchecks")
router = APIRouter()


async def manual_criteria(conn, installation_id: str, issue_key: str,
                          marked: list[str], owner: str | None = None) -> set[str]:
    """The work item's criteria a person checks (normalised): those marked "[by hand]" on it
    and those handed to someone from the panel. A "[by hand]" check nobody was handed to
    waits for `owner` (the work item's assignee, else its reporter), so it shows on their
    For you page; anyone can still mark it in the panel."""
    for c in marked:
        await conn.execute(
            """insert into person_checks (installation_id, issue_key, criterion_norm, criterion,
                                          assignee)
               values (%s, %s, %s, %s, %s)
               on conflict (installation_id, issue_key, criterion_norm) do update
                 set assignee = coalesce(person_checks.assignee, excluded.assignee)""",
            (installation_id, issue_key, norm_criterion(c), c, owner))
    rows = await (await conn.execute(
        "select criterion_norm from person_checks where installation_id = %s and issue_key = %s",
        (installation_id, issue_key))).fetchall()
    return {r[0] for r in rows}


async def for_issue(conn, installation_id: str, issue_key: str) -> list[dict]:
    rows = await (await conn.execute(
        """select criterion, assignee, assigned_by, updated_at from person_checks
           where installation_id = %s and issue_key = %s order by created_at""",
        (installation_id, issue_key))).fetchall()
    return [{"criterion": c, "assignee": a, "assignedBy": b,
             "updatedAt": u.isoformat() if u else None} for c, a, b, u in rows]


async def assignee_of(conn, installation_id: str, issue_key: str, criterion: str) -> str | None:
    row = await (await conn.execute(
        """select assignee from person_checks where installation_id = %s and issue_key = %s
             and criterion_norm = %s""",
        (installation_id, issue_key, norm_criterion(criterion)))).fetchone()
    return row[0] if row else None


async def refresh_summary(conn, run_id: str) -> None:
    from .summary import summary_sentence
    state = (await (await conn.execute("select state from runs where id = %s",
                                       (run_id,))).fetchone() or ["finished"])[0]
    rows = await (await conn.execute(
        "select status, observed, blocker, screen from criterion_results where run_id = %s",
        (run_id,))).fetchall()
    await conn.execute("update runs set summary = %s where id = %s", (summary_sentence(
        [{"status": s, "observed": o, "blocker": b, "screen": sc} for s, o, b, sc in rows],
        state), run_id))


def _adf(assignee: str | None, issue_key: str, criterion: str, by: str | None) -> dict:
    def t(text, *marks):
        node = {"type": "text", "text": text}
        if marks:
            node["marks"] = [{"type": m} for m in marks]
        return node
    who = [{"type": "mention", "attrs": {"id": assignee}}, t(" ")] if assignee else []
    asker = [t(" (asked by "), {"type": "mention", "attrs": {"id": by}}, t(")")] \
        if by and by != assignee else []
    return {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [*who, t("TestNinja: ", "strong"),
                                          t(f"please check this by hand on {issue_key}"),
                                          *asker, t(":")]},
        {"type": "blockquote", "content": [{"type": "paragraph", "content": [t(criterion)]}]},
        {"type": "paragraph", "content": [
            t("A browser can't check it for us. When you have, mark it in the TestNinja panel "
              "on this work item: "), t("It works", "strong"), t(" or "),
            t("Found a problem", "strong"), t(", with a short note. It counts for approval like "
                                              "any other check.")]}]}


class Hand(BaseModel):
    runId: str = Field(max_length=40)
    position: int = Field(ge=1)
    assignee: str | None = Field(default=None, max_length=128)   # None: whoever picks it up


@router.post("/forge/jira/person-checks/hand")
async def hand_over(body: Hand, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Hand a check on the latest run to a person (or to nobody yet)."""
    from .feedback import after_change, criterion, is_latest
    from .runs import WAITING_FOR_PERSON
    async with db.pool.connection() as conn:
        c = await criterion(conn, ctx.installation_id, body.runId, body.position)
        if not await is_latest(conn, ctx.installation_id, body.runId, c["issue_key"]):
            raise HTTPException(409, {"error": "Hand over checks on the latest run."})
        if c["status"] == "passed" and not c.get("checked_by"):
            raise HTTPException(409, {"error": "This check passed in the browser already."})
        async with conn.transaction():
            await conn.execute(
                """insert into person_checks (installation_id, issue_key, criterion_norm,
                                              criterion, assignee, assigned_by)
                   values (%s, %s, %s, %s, %s, %s)
                   on conflict (installation_id, issue_key, criterion_norm) do update
                     set assignee = excluded.assignee, assigned_by = excluded.assigned_by,
                         updated_at = now()""",
                (ctx.installation_id, c["issue_key"], norm_criterion(c["criterion"]),
                 c["criterion"], body.assignee, ctx.account_id))
            await conn.execute(
                """update criterion_results set by_person = true, status = 'could_not_verify',
                          blocker = %s, checked_by = null, checked_at = null, check_note = null
                   where run_id = %s and lower(criterion) = lower(%s)
                     and status <> 'overridden'""",
                (WAITING_FOR_PERSON, body.runId, c["criterion"]))
            await refresh_summary(conn, body.runId)
        await after_change(conn, ctx.installation_id, c["issue_key"], c["pull_request_id"])
    if body.assignee:
        from .reports import post_comment
        await post_comment(ctx.installation_id, c["issue_key"],
                           _adf(body.assignee, c["issue_key"], c["criterion"], ctx.account_id))
    return {"ok": True}


class Done(BaseModel):
    runId: str = Field(max_length=40)
    position: int = Field(ge=1)
    outcome: Literal["works", "problem"]
    note: str | None = Field(default=None, max_length=2000)


@router.post("/forge/jira/person-checks/done")
async def checked(body: Done, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """The person's answer: it works (passed) or they found a problem (failed, with the note)."""
    from .feedback import after_change, criterion, is_latest
    note = (body.note or "").strip() or None
    if body.outcome == "problem" and not note:
        raise HTTPException(400, {"error": "Say what was wrong, so the developer can fix it."})
    async with db.pool.connection() as conn:
        c = await criterion(conn, ctx.installation_id, body.runId, body.position)
        if not await is_latest(conn, ctx.installation_id, body.runId, c["issue_key"]):
            raise HTTPException(409, {"error": "Check by hand on the latest run."})
        flag = await (await conn.execute(
            "select by_person from criterion_results where run_id = %s and position = %s",
            (body.runId, body.position))).fetchone()
        if not flag or not flag[0]:
            raise HTTPException(409, {"error": "This check is the browser's, not a person's."})
        async with conn.transaction():
            await conn.execute(
                """update criterion_results set status = %s, checked_by = %s,
                          checked_at = now(), check_note = %s, blocker = null,
                          observed = case when %s then %s else observed end,
                          expected = coalesce(expected, criterion)
                   where run_id = %s and position = %s""",
                ("passed" if body.outcome == "works" else "failed", ctx.account_id, note,
                 body.outcome == "problem", note, body.runId, body.position))
            await conn.execute(
                """insert into criterion_notes (run_id, position, kind, body, account_id)
                   values (%s, %s, 'checked', %s, %s)""",
                (body.runId, body.position,
                 ("Checked by hand: it works." if body.outcome == "works"
                  else "Checked by hand: found a problem.") + (f" {note}" if note else ""),
                 ctx.account_id))
            await refresh_summary(conn, body.runId)
        await after_change(conn, ctx.installation_id, c["issue_key"], c["pull_request_id"])
    return {"ok": True}


class Release(BaseModel):
    issueKey: str = Field(max_length=40)
    criterion: str = Field(max_length=2000)


@router.post("/forge/jira/person-checks/release")
async def release(body: Release, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Give a check back to the browser from the next run on (not for "[by hand]" ones: remove
    the mark on the work item for those)."""
    async with db.pool.connection() as conn:
        await conn.execute(
            """delete from person_checks where installation_id = %s and issue_key = %s
                 and criterion_norm = %s""",
            (ctx.installation_id, body.issueKey, norm_criterion(body.criterion)))
    return {"ok": True}


class UserQuery(BaseModel):
    issueKey: str = Field(max_length=40)
    query: str = Field(default="", max_length=80)


@router.post("/forge/jira/users/search")
async def users(body: UserQuery, ctx: Annotated[ForgeContext, Depends(forge_context)],
                tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """People who can work on this work item, for "Hand to a person"."""
    jira = JiraClient(ctx.cloud_id, tokens.user or tokens.system)
    found = await jira.get("/rest/api/3/user/assignable/search", issueKey=body.issueKey,
                           query=body.query.strip(), maxResults=20)
    return {"users": [{"accountId": u["accountId"], "name": u.get("displayName"),
                       "avatar": (u.get("avatarUrls") or {}).get("32x32")}
                      for u in found or [] if u.get("accountType") == "atlassian"]}


async def waiting_for(conn, installation_id: str, account_id: str) -> list[dict]:
    """Checks waiting for this person on the latest run of each work item."""
    rows = await (await conn.execute(
        """select distinct on (r.issue_key, c.position) r.issue_key, r.id, c.position,
                  c.criterion, r.ticket_summary, r.created_at
           from person_checks pc
           join runs r on r.installation_id = pc.installation_id and r.issue_key = pc.issue_key
                and r.purpose = 'test'
                and r.created_at = (select max(created_at) from runs r2
                                    where r2.installation_id = r.installation_id
                                      and r2.issue_key = r.issue_key and r2.purpose = 'test')
           join criterion_results c on c.run_id = r.id and c.by_person
                and c.status = 'could_not_verify'
                and regexp_replace(lower(trim(c.criterion)), '\\s+', ' ', 'g') = pc.criterion_norm
           where pc.installation_id = %s and pc.assignee = %s
           order by r.issue_key, c.position limit 30""",
        (installation_id, account_id))).fetchall()
    return [{"issueKey": k, "runId": str(rid), "position": p, "criterion": c, "summary": s,
             "since": at.isoformat()} for k, rid, p, c, s, at in rows]
