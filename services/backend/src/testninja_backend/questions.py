"""Ask for what's missing, then carry on.

When TestNinja cannot test a work item on its own, it asks the one person who can unblock it,
on the work item, and goes on by itself once they answer:

- criteria   the work item has no acceptance criteria. TestNinja drafts some from the work item
             and its linked Confluence pages; a reply "yes" (or the panel's "Use these") writes
             them into the description under "Acceptance criteria" and starts the run; a reply
             with a list uses that list instead.
- preview    a pull request has no address to test. A reply with the address starts the run.
- sign_in    checks could not be verified because the app asks for a sign-in TestNinja does not
             have. The comment links a one-time form on the TestNinja service; credentials are
             never typed into a comment. The form saves a test account and re-tests the checks
             that were blocked.

Who is asked: the person who started the run when a person did, else the work item's assignee,
else its reporter. One open question per work item and kind, so a retried event or a second
pull request does not ask twice.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import re
import secrets
from urllib.parse import parse_qs
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from . import db
from .forge_auth import ForgeContext, forge_context
from .jira import ForgeTokens, forge_tokens

log = logging.getLogger("testninja.questions")
router = APIRouter()

FORM_DAYS = 7
MAX_DRAFT = 6
YES = re.compile(r"^\s*(?:@\S+\s+)?(yes|yep|yeah|ok(ay)?|sure|go( ahead)?|use (them|these|those)|"
                 r"sounds good|looks good|lgtm|approved?|confirm(ed)?|correct|do it|"
                 r"👍|✅)\b", re.I)
LIST_LINE = re.compile(r"^\s*(?:[-*•]|\d+[.)]|\[[ xX]?\])\s+(.*\S)\s*$")
URL = re.compile(r"https?://[^\s<>()\"']+")
SECRETISH = re.compile(r"\b(pass(word|wd)?|pwd|secret|token)\s*[:=]", re.I)
UNTRUSTED = re.compile(r"not (a |one of the team'?s )?trusted|untrusted", re.I)
SIGN_IN = re.compile(r"\b(sign(ed)?[- ]?in|log(ged)?[- ]?in|login|password|credentials?|"
                     r"authenticat\w*|unauthori[sz]ed|access denied|401|403|account)\b", re.I)


# ---------------------------------------------------------------- comments

def _t(text: str, *marks: str, href: str | None = None) -> dict:
    node: dict = {"type": "text", "text": text}
    m = [{"type": k} for k in marks]
    if href:
        m.append({"type": "link", "attrs": {"href": href}})
    if m:
        node["marks"] = m
    return node


def _p(*content: dict) -> dict:
    return {"type": "paragraph", "content": [c for c in content if c]}


def _mention(account_id: str | None) -> list[dict]:
    return [{"type": "mention", "attrs": {"id": account_id}}, _t(" ")] if account_id else []


def _numbered(items: list[str]) -> dict:
    return {"type": "orderedList", "attrs": {"order": 1}, "content": [
        {"type": "listItem", "content": [_p(_t(i))]} for i in items]}


def _sentence(text: str | None) -> str:
    t = (text or "").strip()
    return t if not t or t[-1] in ".!?" else t + "."


def _said(detail: str | None) -> str:
    """The run's own words about the sign-in, when they add something ("needs a signed-in test
    account" only repeats the sentence)."""
    d = (detail or "").strip().rstrip(".")
    if not d or re.fullmatch(r"(needs? a )?signed[- ]in (test )?account( needed)?|sign[- ]in "
                             r"(is )?required", d, re.I):
        return ""
    return f" (“{d}”)"


def question_adf(q: dict, *, form_url: str | None = None) -> dict:
    key, kind, draft = q["issue_key"], q["kind"], q.get("draft") or {}
    who = _mention(q.get("asked_of"))
    content: list[dict] = []
    if kind == "criteria":
        content.append(_p(*who, _t("TestNinja: ", "strong"),
                          _t(f"{key} has no acceptance criteria, so I can't test it yet. "
                             "From the work item, here is what I would test:")))
        content.append(_numbered(draft.get("criteria") or []))
        content.append(_p(_t("Reply "), _t("yes", "strong"),
                          _t(" to test these (I'll add them to the description under "
                             "Acceptance criteria), or reply with your own list. You can also "
                             "edit them in the TestNinja panel.")))
    elif kind == "preview":
        where = draft.get("pullRequest") or "this work item's pull request"
        content.append(_p(*who, _t("TestNinja: ", "strong"),
                          _t(f"I can't find where {where} is running, so I can't test {key} "
                             f"yet. {_sentence(q.get('detail'))}".strip())))
        content.append(_p(_t("Reply with the address of the preview (https://…) and I'll start "
                             "testing there.")))
    elif kind == "sign_in":
        role = draft.get("role") or "a test user"
        blocked = draft.get("blocked", "some checks")
        said = _said(q.get("detail"))
        form = (_t("this one-time secure form", href=form_url) if form_url
                else _t("the TestNinja settings page"))
        if draft.get("accountId"):
            label = draft.get("accountLabel") or "the test account"
            content.append(_p(*who, _t("TestNinja: ", "strong"),
                              _t(f"I couldn't do {blocked} on {key}: the app did not accept the "
                                 f"sign-in for {label}{said}.")))
            content.append(_p(_t("Please correct the username or password through "), form,
                              _t(f". Don't post passwords in comments. The link works once and "
                                 f"expires in {FORM_DAYS} days; I'll re-test as soon as it's "
                                 "saved.")))
        else:
            content.append(_p(*who, _t("TestNinja: ", "strong"),
                              _t(f"I couldn't do {blocked} on {key}: the app asks me to sign in, "
                                 f"and I don't have an account for it{said}.")))
            content.append(_p(_t(f"Please add a sign-in for {role} through "), form,
                              _t(f". Don't post passwords in comments. The link works once and "
                                 f"expires in {FORM_DAYS} days; I'll re-test as soon as it's "
                                 "saved.")))
    return {"type": "doc", "version": 1, "content": content}


# ---------------------------------------------------------------- asking

async def open_question(conn, installation_id: str, issue_key: str,
                        kind: str | None = None) -> dict | None:
    cur = await conn.execute(
        """select * from questions where installation_id = %s and issue_key = %s
             and state = 'open' and (%s::text is null or kind = %s)
           order by created_at desc limit 1""", (installation_id, issue_key, kind, kind))
    row = await cur.fetchone()
    return dict(zip([c.name for c in cur.description], row)) if row else None


def who_to_ask(ticket: dict, started_by: str | None) -> str | None:
    if started_by and not started_by.startswith(("557058:", "system")):
        return started_by
    return ((ticket.get("assignee") or {}).get("accountId")
            or (ticket.get("reporter") or {}).get("accountId") or started_by)


async def draft_criteria(installation_id: str, ticket: dict) -> list[str]:
    """Acceptance criteria proposed from the work item, its description and its linked
    Confluence pages: what a careful tester would check, in the team's words."""
    from .impact import json_completion
    specs = ""
    try:
        from . import guidance
        ctx = await guidance.for_run(installation_id, ticket["key"])
        if ctx and ctx.get("specs"):
            specs = "\n\n".join(f"Linked page \"{s['title']}\":\n{s['text'][:2500]}"
                                for s in ctx["specs"])
    except Exception:  # noqa: BLE001  (the work item alone is enough)
        log.info("no linked pages for %s", ticket["key"])
    prompt = f"""\
You write acceptance criteria for a Jira work item, so an automated tester can check them in a
real browser on the app. The work item has none yet.

Work item {ticket['key']} ({ticket.get('type') or 'Story'}): {ticket.get('summary') or ''}
Description:
{(ticket.get('context') or '(empty)')[:2500]}

{specs}

Write 3 to {MAX_DRAFT} criteria. Each is one plain sentence a person could check by using the app:
what they do and what they should see. Cover the main behaviour first, then one edge case.
Use the work item's own words for screens and controls. No implementation details, no "should
be fast", nothing that needs access to the database or another system.

Answer JSON only: {{"criteria": ["...", "..."]}}"""
    try:
        answer = await json_completion(prompt, max_tokens=3000, site=installation_id)
    except Exception as err:  # noqa: BLE001
        log.warning("drafting criteria for %s failed: %s", ticket["key"], err)
        answer = {}
    out = [re.sub(r"\s+", " ", str(c)).strip() for c in answer.get("criteria") or []
           if isinstance(c, str) and c.strip()]
    return out[:MAX_DRAFT]


async def ask(installation_id: str, issue_key: str, kind: str, *, ticket: dict | None = None,
              started_by: str | None = None, detail: str | None = None,
              resume: dict | None = None, draft: dict | None = None) -> dict | None:
    """Open a question and post it on the work item, unless one of this kind is open already.
    Returns the question (new or existing), or None when there is nobody to ask."""
    async with db.pool.connection() as conn:
        existing = await open_question(conn, installation_id, issue_key, kind)
    if existing:
        return existing
    if ticket is None:
        from .runs import site_ticket
        ticket = await site_ticket(installation_id, issue_key)
    asked_of = who_to_ask(ticket, started_by)
    draft = dict(draft or {})
    if kind == "criteria" and "criteria" not in draft:
        draft["criteria"] = await draft_criteria(installation_id, ticket)
        if not draft["criteria"]:
            return None
    token = secrets.token_urlsafe(24) if kind == "sign_in" else None
    async with db.pool.connection() as conn:
        try:
            cur = await conn.execute(
                """insert into questions (installation_id, issue_key, kind, asked_of, draft,
                                          detail, resume, form_token_hash, form_expires_at)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s) returning *""",
                (installation_id, issue_key, kind, asked_of, json.dumps(draft), detail,
                 json.dumps(resume or {}), _hash(token) if token else None,
                 datetime.now(UTC) + timedelta(days=FORM_DAYS) if token else None))
        except Exception:  # noqa: BLE001  (another request opened it a moment ago)
            return await open_question(conn, installation_id, issue_key, kind)
        q = dict(zip([c.name for c in cur.description], await cur.fetchone()))
    from .reports import post_comment
    comment_id = await post_comment(installation_id, issue_key,
                                    question_adf(q, form_url=form_url(token) if token else None))
    async with db.pool.connection() as conn:
        await conn.execute("update questions set comment_id = %s where id = %s",
                           (comment_id, q["id"]))
    q["comment_id"] = comment_id
    try:
        from . import notify
        await notify.question_asked(installation_id, q)
    except Exception:  # noqa: BLE001
        log.info("no chat message for question %s", q["id"])
    from . import workitems
    workitems.later(installation_id, issue_key)
    return q


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def form_url(token: str) -> str:
    from .previews import public_url
    return f"{public_url()}/provide/{token}"


# ---------------------------------------------------------------- answering

async def _answered(q: dict, answer: dict, by: str | None) -> bool:
    """Mark a question answered, once. False when someone answered it a moment earlier."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """update questions set state = 'answered', answer = %s, answered_by = %s,
                      answered_at = now(), form_token_hash = null
               where id = %s and state = 'open' returning id""",
            (json.dumps(answer), by, q["id"]))).fetchone()
    return bool(row)


async def write_criteria(installation_id: str, issue_key: str, criteria: list[str],
                         token: str | None = None) -> bool:
    """Add an "Acceptance criteria" section to the work item's description, as the person
    (their token) when they answered in the panel, else as TestNinja."""
    from .reports import site
    cloud_id, app_token, _ = await site(installation_id)
    token = token or app_token
    if not cloud_id or not token:
        return False
    base = f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3/issue/{issue_key}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.get(base, params={"fields": "description"}, headers=headers)
        if r.status_code >= 400:
            log.warning("reading %s for criteria: %s", issue_key, r.status_code)
            return False
        doc = (r.json().get("fields") or {}).get("description") \
            or {"type": "doc", "version": 1, "content": []}
        doc = {**doc, "content": list(doc.get("content") or []) + [
            {"type": "heading", "attrs": {"level": 3}, "content": [_t("Acceptance criteria")]},
            {"type": "bulletList", "content": [
                {"type": "listItem", "content": [_p(_t(c))]} for c in criteria]}]}
        r = await http.put(base, json={"fields": {"description": doc}}, headers=headers)
    if r.status_code >= 400:
        log.warning("writing criteria into %s: %s %s", issue_key, r.status_code, r.text[:200])
        return False
    return True


async def resume(q: dict, *, test_account_id: str | None = None,
                 preview: str | None = None) -> str | None:
    """Start again what the question stopped. Returns a sentence about the run, or why not."""
    from .asks import Ask
    from .jira_agent import start_for_work_item
    from .runs import CannotStart
    how = q.get("resume") or {}
    installation_id, key = q["installation_id"], q["issue_key"]
    try:
        if how.get("via") == "pr" and how.get("prId") and not test_account_id:
            from .pullrequests import sync
            if preview:
                async with db.pool.connection() as conn:
                    await conn.execute(
                        """update pull_requests set preview_url = %s, preview_source = 'comment',
                                  preview_trusted = false, preview_state = 'ready',
                                  preview_note = null
                           where id = %s""", (preview, how["prId"]))
            await sync(how["prId"])
            return "Testing the pull request now."
        ask_ = Ask(numbers=how.get("numbers") or [], screens=how.get("screens") or [],
                   places=how.get("places") or [], failed_only=bool(how.get("failedOnly")),
                   steering=how.get("steering"))
        _, said = await start_for_work_item(
            installation_id, key, ask_, asked_by=how.get("askedBy") or q.get("answered_by"),
            asked=how.get("asked") or "Answered by ", trigger=how.get("trigger") or "agent",
            test_account_id=test_account_id, preview=preview)
        return said
    except CannotStart as err:
        from .reports import notice_adf, post_comment
        await post_comment(installation_id, key, notice_adf(f"Thanks. I still can't start: {err}",
                                                            q.get("answered_by")))
        return str(err)


async def answer_criteria(q: dict, criteria: list[str], *, by: str | None,
                          token: str | None = None, write: bool = True) -> str | None:
    criteria = [re.sub(r"\s+", " ", c).strip() for c in criteria if c and c.strip()][:20]
    if not criteria or not await _answered(q, {"criteria": criteria}, by):
        return None
    if write:
        await write_criteria(q["installation_id"], q["issue_key"], criteria, token)
    return await resume({**q, "answered_by": by})


async def on_reply(installation_id: str, key: str, text: str, author: str | None) -> None:
    """A new comment on a work item with an open question: is it the answer?"""
    async with db.pool.connection() as conn:
        q = await open_question(conn, installation_id, key)
    if not q or not text.strip():
        return
    # Only an answer from the person asked, or one addressed to TestNinja, counts: a teammate's
    # "sure, I'll look" or a list of steps meant for someone else must not start a run.
    addressed = author and author == q.get("asked_of") or "testninja" in text.lower()
    if not addressed and q["kind"] != "sign_in":
        return
    from .reports import notice_adf, post_comment
    if q["kind"] == "criteria":
        listed = [m.group(1).strip() for ln in text.splitlines() if (m := LIST_LINE.match(ln))]
        if len(listed) >= 1:
            said = await answer_criteria(q, listed, by=author)
        elif YES.match(text):
            said = await answer_criteria(q, (q.get("draft") or {}).get("criteria") or [],
                                         by=author)
        else:
            return
        if said:
            await post_comment(installation_id, key, notice_adf(
                f"Thanks, added them under Acceptance criteria. {said}", author))
    elif q["kind"] == "preview":
        m = URL.search(text)
        if not m or not await _answered(q, {"previewUrl": m.group(0)}, author):
            return
        said = await resume({**q, "answered_by": author}, preview=m.group(0).rstrip(".,)"))
        await post_comment(installation_id, key, notice_adf(f"Thanks. {said}", author))
    elif q["kind"] == "sign_in" and SECRETISH.search(text):
        await post_comment(installation_id, key, notice_adf(
            "Please don't post passwords in comments: anyone who can see this work item can "
            "read them. Use the secure form link above instead, and consider deleting your "
            "comment and changing that password.", author))


async def after_run(run_id: str) -> None:
    """Checks blocked by a sign-in TestNinja does not have: ask for one."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select installation_id, issue_key, purpose, test_account_id, triggered_by,
                      trigger, state, report_to
               from runs where id = %s""", (run_id,))).fetchone()
        if not row or row[2] != "test" or row[6] != "finished":
            return
        installation_id, key, _, account, started_by, trigger, _, report = row
        blocked = await (await conn.execute(
            """select position, criterion, blocker from criterion_results
               where run_id = %s and status = 'could_not_verify' and not by_person""",
            (run_id,))).fetchall()
    # "not a trusted address": TestNinja would not type the password on that page. A new
    # sign-in would not help; the run's result says to add the address in settings.
    signin = [(p, c, b) for p, c, b in blocked
              if b and SIGN_IN.search(b) and not UNTRUSTED.search(b)]
    if not signin:
        # This run got past the sign-in (an account was added or fixed another way): an
        # open sign-in question on the work item no longer needs an answer.
        async with db.pool.connection() as conn:
            await conn.execute(
                """update questions set state = 'answered', answer = '{"note": "Signed in on a later run"}',
                          answered_at = now(), form_token_hash = null
                   where installation_id = %s and issue_key = %s and kind = 'sign_in'
                     and state = 'open'""", (installation_id, key))
        return
    rejected = None
    if account:
        # A saved account was used and still did not get in. One that has worked before is
        # probably a flaky sign-in: its own check in settings reports that, so don't ask. One
        # that never worked is asked about: the form corrects it.
        async with db.pool.connection() as conn:
            row = await (await conn.execute(
                "select last_login_ok_at, label from test_accounts where id = %s",
                (account,))).fetchone()
        if row and row[0]:
            return
        if row:
            rejected = {"accountId": str(account), "accountLabel": row[1]}
    role = _role(signin)
    n = len(signin)
    await ask(installation_id, key, "sign_in", started_by=started_by,
              detail=signin[0][2][:160],
              draft={"role": role, "blocked": f"{n} check{'s' if n > 1 else ''}",
                     "positions": [p for p, _, _ in signin], **(rejected or {})},
              resume={"via": "work_item", "failedOnly": True,
                      "askedBy": (report or {}).get("askedBy") or started_by,
                      "asked": "Re-tested after a sign-in was added by ",
                      "trigger": trigger if trigger in ("agent", "workflow", "comment", "pr")
                      else "agent"})


async def ask_for_previews(installation_id: str, wait_minutes: int = 20) -> None:
    """Open pull requests that still have no address to test a while after their last push:
    ask where they run (the periodic trigger calls this every five minutes)."""
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select p.id, p.issue_key, p.pr_number, p.repo_full_name, p.preview_note
               from pull_requests p
               where p.jira_installation = %s and p.state = 'open' and not p.draft
                 and p.issue_key is not null and p.preview_url is null
                 and p.updated_at < now() - make_interval(mins => %s)
                 and p.updated_at > now() - interval '3 days'
                 and not exists (select 1 from runs r where r.pull_request_id = p.id
                                   and r.commit_sha = p.head_commit)
                 and not exists (select 1 from app_builds b
                                 where b.jira_installation = p.jira_installation
                                   and (b.repo_uuid = p.repo_uuid
                                        or b.repo_full_name = lower(p.repo_full_name)))
                 and not exists (select 1 from questions q
                                 where q.installation_id = p.jira_installation
                                   and q.issue_key = p.issue_key and q.kind = 'preview'
                                   and q.created_at > p.updated_at)
               order by p.updated_at desc limit 3""",
            (installation_id, wait_minutes))).fetchall()
    for pr_id, key, number, repo, note in rows:
        try:
            await ask(installation_id, key, "preview", detail=note,
                      draft={"pullRequest": f"pull request #{number} in {repo}"},
                      resume={"via": "pr", "prId": str(pr_id)})
        except Exception:  # noqa: BLE001
            log.exception("could not ask for the preview of %s", key)


def _role(rows: list[tuple]) -> str:
    text = " ".join(f"{c} {b}" for _, c, b in rows).lower()
    for word in ("admin", "administrator", "manager", "owner", "editor", "member", "customer"):
        if re.search(rf"\b{word}s?\b", text):
            return f"an {word}" if word[0] in "aeiou" else f"a {word}"
    return "a test user"


# ---------------------------------------------------------------- the panel

def present(q: dict | None) -> dict | None:
    if not q:
        return None
    return {"id": str(q["id"]), "kind": q["kind"], "askedOf": q.get("asked_of"),
            "draft": q.get("draft") or {}, "detail": q.get("detail"),
            "createdAt": q["created_at"].isoformat() if q.get("created_at") else None,
            "hasForm": bool(q.get("form_token_hash"))}


class QuestionRef(BaseModel):
    questionId: str = Field(max_length=40)


class Answer(QuestionRef):
    criteria: list[str] | None = Field(default=None, max_length=20)
    previewUrl: str | None = Field(default=None, max_length=500)
    write: bool = True


async def _mine(ctx: ForgeContext, question_id: str) -> dict:
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            "select * from questions where id = %s and installation_id = %s",
            (question_id, ctx.installation_id))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(404, {"error": "That question was already answered."})
        q = dict(zip([c.name for c in cur.description], row))
    if q["state"] != "open":
        raise HTTPException(409, {"error": "Someone answered this a moment ago."})
    return q


@router.post("/forge/jira/questions/answer")
async def answer_in_panel(body: Answer, ctx: Annotated[ForgeContext, Depends(forge_context)],
                          tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    q = await _mine(ctx, body.questionId)
    if q["kind"] == "criteria":
        said = await answer_criteria(q, body.criteria or [], by=ctx.account_id,
                                     token=tokens.user, write=body.write)
        if said is None:
            raise HTTPException(400, {"error": "Give at least one criterion."})
    elif q["kind"] == "preview":
        url = (body.previewUrl or "").strip()
        if not url.startswith(("https://", "http://")):
            raise HTTPException(400, {"error": "The address must start with https://"})
        if not await _answered(q, {"previewUrl": url}, ctx.account_id):
            raise HTTPException(409, {"error": "Someone answered this a moment ago."})
        said = await resume({**q, "answered_by": ctx.account_id}, preview=url)
    else:
        raise HTTPException(400, {"error": "Add the sign-in through the secure form."})
    return {"ok": True, "said": said}


@router.post("/forge/jira/questions/dismiss")
async def dismiss(body: QuestionRef, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    q = await _mine(ctx, body.questionId)
    async with db.pool.connection() as conn:
        await conn.execute(
            """update questions set state = 'dismissed', answered_by = %s, answered_at = now(),
                      form_token_hash = null where id = %s""", (ctx.account_id, q["id"]))
    from . import workitems
    workitems.later(ctx.installation_id, q["issue_key"])
    return {"ok": True}


class DraftRequest(BaseModel):
    issueKey: str = Field(max_length=40)


@router.post("/forge/jira/questions/draft")
async def draft_in_panel(body: DraftRequest, ctx: Annotated[ForgeContext, Depends(forge_context)],
                         tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """"Suggest criteria" in the panel, for a work item without any."""
    from .runs import read_ticket
    ticket = await read_ticket(ctx, tokens, body.issueKey)
    return {"criteria": await draft_criteria(ctx.installation_id, ticket)}


class AskRequest(BaseModel):
    issueKey: str = Field(max_length=40)
    criteria: list[str] | None = Field(default=None, max_length=MAX_DRAFT)


@router.post("/forge/jira/questions/ask")
async def ask_in_panel(body: AskRequest, ctx: Annotated[ForgeContext, Depends(forge_context)],
                       tokens: Annotated[ForgeTokens, Depends(forge_tokens)]) -> dict:
    """"Ask the assignee" in the panel: post the drafted criteria on the work item for the
    assignee (else the reporter) to confirm."""
    from .runs import read_ticket
    ticket = await read_ticket(ctx, tokens, body.issueKey)
    q = await ask(ctx.installation_id, body.issueKey, "criteria", ticket=ticket,
                  started_by=None,
                  draft={"criteria": body.criteria} if body.criteria else None,
                  resume={"via": "work_item", "askedBy": ctx.account_id,
                          "asked": "Criteria confirmed by ", "trigger": "agent"})
    if not q:
        raise HTTPException(400, {"error": "TestNinja could not draft criteria for this work "
                                           "item. Write them in the panel instead."})
    return {"question": present(q)}


async def for_issue(conn, installation_id: str, issue_key: str) -> dict | None:
    return present(await open_question(conn, installation_id, issue_key))


async def asked_of(conn, installation_id: str, account_id: str) -> list[dict]:
    cur = await conn.execute(
        """select * from questions where installation_id = %s and asked_of = %s
             and state = 'open' order by created_at limit 20""", (installation_id, account_id))
    cols = [c.name for c in cur.description]
    return [{**present(dict(zip(cols, r))), "issueKey": r[cols.index("issue_key")]}
            for r in await cur.fetchall()]


# ---------------------------------------------------------------- the one-time form

def _page(body: str, title: str = "TestNinja") -> str:
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><meta name=robots content=noindex>
<title>{html.escape(title)}</title><style>
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.55 Inter,system-ui,sans-serif;color:#1e1f21;
background:#f9f8f8;display:grid;place-items:start center;min-height:100vh;padding:48px 16px}}
.card{{background:#fff;border:1px solid #edeae9;border-radius:16px;padding:28px;max-width:480px;
width:100%}}h1{{font-size:20px;margin:0 0 6px}}p{{margin:0 0 14px;color:#4b4b4f}}
label{{display:block;font-size:13px;font-weight:600;margin:14px 0 6px}}
input,textarea{{width:100%;font:inherit;padding:9px 11px;border:1px solid #d8d4d2;border-radius:8px}}
input:focus,textarea:focus{{outline:2px solid #c4420a33;border-color:#c4420a}}
.hint{{font-size:13px;color:#6d6e6f;margin-top:4px}}button{{margin-top:20px;width:100%;
padding:10px;border:0;border-radius:8px;background:#c4420a;color:#fff;font:600 15px Inter,
system-ui,sans-serif;cursor:pointer}}.brand{{display:flex;gap:8px;align-items:center;
font-weight:700;margin-bottom:18px}}.note{{font-size:13px;color:#6d6e6f;margin-top:16px}}
</style></head><body><div class=card><div class=brand>TestNinja</div>{body}</div></body></html>"""


def _headers() -> dict:
    return {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "X-Robots-Tag": "noindex", "X-Frame-Options": "DENY"}


async def _form_question(token: str) -> dict | None:
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select q.*, i.site_url from questions q
               join installations i on i.installation_id = q.installation_id
               where q.form_token_hash = %s and q.state = 'open' and q.form_expires_at > now()""",
            (_hash(token),))
        row = await cur.fetchone()
        return dict(zip([c.name for c in cur.description], row)) if row else None


async def _rejected_account(q: dict) -> dict | None:
    """The saved account a sign-in question is about, when the app rejected it."""
    account_id = (q.get("draft") or {}).get("accountId")
    if not account_id:
        return None
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select id, label, username, login_url, notes from test_accounts
               where id = %s and installation_id = %s""", (account_id, q["installation_id"]))
        row = await cur.fetchone()
        return dict(zip([c.name for c in cur.description], row)) if row else None


_GONE = ("<h1>This link no longer works</h1><p>It was used already, or it expired. If TestNinja "
         "still needs a sign-in, it will ask again on the work item.</p>")


@router.get("/provide/{token}", response_class=HTMLResponse)
async def provide_form(token: str) -> HTMLResponse:
    q = await _form_question(token)
    if not q:
        return HTMLResponse(_page(_GONE), status_code=404, headers=_headers())
    e = html.escape
    draft = q.get("draft") or {}
    role = draft.get("role") or "a test user"
    site = (q.get("site_url") or "").removeprefix("https://").rstrip("/")
    acct = await _rejected_account(q)
    if acct:
        label, username = acct["label"], acct["username"] or ""
        login, notes = acct["login_url"] or "", acct["notes"] or ""
        intro = (f"<h1>Correct a sign-in for TestNinja</h1>\n<p>The app did not accept the "
                 f"sign-in for <b>{e(label)}</b> when TestNinja tested <b>{e(q['issue_key'])}"
                 f"</b> on {e(site)}. Check the username and type the password again.</p>")
    else:
        label, username, login, notes = role[0].upper() + role[1:], "", "", ""
        intro = (f"<h1>Add a sign-in for TestNinja</h1>\n<p>TestNinja needs to sign in as "
                 f"{e(role)} to test <b>{e(q['issue_key'])}</b> on {e(site)}. It was stopped "
                 f"by: “{e(q.get('detail') or 'a sign-in page')}”.</p>")
    body = f"""{intro}
<form method=post action="/provide/{e(token)}" autocomplete=off>
<label for=label>Name for this account</label>
<input id=label name=label maxlength=60 required value="{e(label)}">
<label for=username>Username or email</label>
<input id=username name=username maxlength=200 required autocomplete=off value="{e(username)}">
<div class=hint>Exactly what you type on the app's sign-in page.</div>
<label for=password>Password</label>
<input id=password name=password type=password maxlength=500 required autocomplete=new-password>
<label for=login_url>Sign-in page address <span style="font-weight:400">(optional)</span></label>
<input id=login_url name=login_url maxlength=500 placeholder="https://" value="{e(login)}">
<div class=hint>Leave empty if the app shows its sign-in page by itself.</div>
<label for=notes>Notes for the tester <span style="font-weight:400">(optional)</span></label>
<textarea id=notes name=notes maxlength=1000 rows=2 placeholder="Two-step sign-in is off for this account.">{e(notes)}</textarea>
<button type=submit>Save and re-test</button></form>
<p class=note>The password is encrypted and used only by TestNinja's browser to sign in. Nobody
can read it back, in Jira or here. This link works once.</p>"""
    return HTMLResponse(_page(body), headers=_headers())


@router.post("/provide/{token}", response_class=HTMLResponse)
async def provide_save(token: str, request: Request) -> HTMLResponse:
    q = await _form_question(token)
    if not q:
        return HTMLResponse(_page(_GONE), status_code=404, headers=_headers())
    raw = (await request.body())[:20_000].decode("utf-8", "replace")
    form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
    label = form.get("label", "")[:60]
    username = form.get("username", "")[:200]
    password = form.get("password", "")[:500]
    login_url = form.get("login_url", "")[:500]
    notes = form.get("notes", "")[:1000]
    if not username.strip() or not password:
        return HTMLResponse(_page("<h1>Something is missing</h1><p>Give a username and a "
                                  "password. Go back and fill them in.</p>"),
                            status_code=400, headers=_headers())
    login = login_url.strip() or None
    if login and not login.startswith(("https://", "http://")):
        return HTMLResponse(_page("<h1>Check the address</h1><p>The sign-in page address must "
                                  "start with https://. Go back and correct it.</p>"),
                            status_code=400, headers=_headers())
    from .accounts import default_account_id
    from .secrets_box import seal
    installation_id = q["installation_id"]
    fix = await _rejected_account(q)
    async with db.pool.connection() as conn:
        async with conn.transaction():
            if fix:
                # The account the app rejected: correct it rather than add a second one.
                account_id = fix["id"]
                await conn.execute(
                    """update test_accounts set label = %s, login_url = %s, username = %s,
                              secret_ciphertext = %s, notes = %s, last_login_ok_at = null,
                              last_login_error = null
                       where id = %s and installation_id = %s""",
                    (label.strip() or fix["label"], login, username.strip(),
                     seal(installation_id, password), notes.strip() or None, account_id,
                     installation_id))
            else:
                first = not await default_account_id(conn, installation_id)
                account_id = (await (await conn.execute(
                    """insert into test_accounts (installation_id, label, login_url, username,
                                                  secret_ciphertext, notes, is_default,
                                                  created_by)
                       values (%s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                    (installation_id, label.strip() or "Test user", login, username.strip(),
                     seal(installation_id, password), notes.strip() or None, first,
                     "testninja:form"))).fetchone())[0]
    if not await _answered(q, {"testAccountId": str(account_id), "label": label.strip()},
                           "form"):
        return HTMLResponse(_page(_GONE), status_code=409, headers=_headers())
    said = await resume({**q, "answered_by": q.get("asked_of")}, test_account_id=str(account_id))
    from .reports import notice_adf, post_comment
    name = label.strip() or (fix or {}).get("label") or "a test user"
    done = "corrected" if fix else "added"
    await post_comment(installation_id, q["issue_key"], notice_adf(
        f"The sign-in for {name} was {done} through the secure form. {said or ''}".strip(),
        q.get("asked_of")))
    e = html.escape
    return HTMLResponse(_page(f"<h1>Saved. Thank you.</h1><p>TestNinja is re-testing "
                              f"<b>{e(q['issue_key'])}</b> with this account now; the results "
                              f"appear on the work item in a few minutes. You can close this "
                              f"page.</p>"), headers=_headers())
