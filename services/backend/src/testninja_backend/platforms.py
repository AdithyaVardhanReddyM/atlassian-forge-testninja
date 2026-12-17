"""The same check, or the same screen, on two platforms side by side: iPhone next to Android, or
Chrome next to another browser, with the differences called out.

The runner compares them (its platforms.py): when a run checks the same criterion on two
platforms, the screens each tester ended on are matched element by element (labels, kinds of
control, their order), and the model looks at both pictures once to say which differences a user
would notice and which are just how each platform looks (a back arrow, a switch's style). An
exploration on both phones compares the screens both explorers reached.

A person can mark a difference as expected on these platforms; it is remembered for the app, so
later checks mark the same difference expected on their own.

This module also keeps the pictures test runs take when a check is judged (`save_captures`):
they show the screen on the app map.
"""

from __future__ import annotations

import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, launcher
from .forge_auth import ForgeContext, forge_context

log = logging.getLogger("testninja.platforms")
router = APIRouter()

KIND_WORD = {"missing": "Missing", "wording": "Different wording", "control": "Different control",
             "state": "Different state", "order": "Different order", "layout": "Layout",
             "style": "Style", "content": "Content"}
SCREEN_LABEL = {"ios": "iPhone", "android": "Android", "desktop": "Chrome", "firefox": "Firefox",
                "edge": "Edge", "safari": "Safari on iPhone", "phone": "Chrome, phone size",
                "tablet": "Chrome, tablet size"}


def diff_fingerprint(d: dict) -> str:
    """The same difference on another day: its kind and the words it is about."""
    from .appmap import fingerprint
    words = d.get("labels") or [d.get("what") or ""]
    return fingerprint(d.get("kind") or "", *[str(w) for w in words][:3])


async def runner_flag(conn, installation_id: str, purpose: str) -> bool:
    """Whether the runner compares platforms in this run."""
    if purpose not in ("test", "suite", "map"):
        return False
    row = await (await conn.execute(
        "select platform_checks from installations where installation_id = %s",
        (installation_id,))).fetchone()
    return bool(row[0]) if row else True


async def _app(conn, run_id: str) -> tuple[str, str | None]:
    cur = await conn.execute("select * from runs where id = %s", (run_id,))
    row = await cur.fetchone()
    run = dict(zip([c.name for c in cur.description], row))
    app = run.get("app")
    if not app:
        from .coverage import resolve_app
        app = await resolve_app(conn, run["installation_id"], run)
        await conn.execute("update runs set app = %s where id = %s", (app, run_id))
    return run["installation_id"], app


async def save_captures(conn, run_id: str, items: list[dict]) -> None:
    """Pictures of the screens a test run's checks were judged on, for the app map."""
    from .appmap import add_capture
    from .coverage import screen_path
    from .previews import host_of
    inst, app = await _app(conn, run_id)
    row = await (await conn.execute("select preview_url, purpose from runs where id = %s",
                                    (run_id,))).fetchone()
    host = host_of(row[0]) if row else None
    seen: set[tuple] = set()
    for c in items[:40]:
        if not isinstance(c, dict) or not c.get("imagePath") or not c.get("url"):
            continue
        if c.get("place"):          # the map keeps the app's own look, not another country's
            continue
        if host_of(c["url"]) != host:
            continue
        path = screen_path(c["url"])
        device = str(c.get("screen") or "desktop")[:40]
        if not path or (path, device) in seen:
            continue
        seen.add((path, device))
        await add_capture(conn, inst, app, path, platform="web", device=device, source="test",
                          run_id=run_id, exploration_id=None, image=c["imagePath"],
                          width=c.get("width"), height=c.get("height"), title=c.get("title"),
                          url=c["url"], elements=c.get("elements"))


async def save_checks(conn, run_id: str, items: list[dict]) -> None:
    """What the runner found comparing platforms; differences already marked expected for this
    app come in marked."""
    inst, app = await _app(conn, run_id)
    expected = {r[0] for r in await (await conn.execute(
        "select fingerprint from platform_expected where installation_id = %s and app = %s",
        (inst, app))).fetchall()}
    await conn.execute("delete from platform_checks where run_id = %s", (run_id,))
    for c in items[:30]:
        if not isinstance(c, dict) or not c.get("screenA") or not c.get("screenB"):
            continue
        diffs = []
        for i, d in enumerate(c.get("differences") or [], 1):
            if not isinstance(d, dict):
                continue
            d = {k: d.get(k) for k in ("n", "kind", "what", "a", "b", "platformNormal", "labels",
                                       "severity")}
            d["n"] = d.get("n") or i
            d["expected"] = diff_fingerprint(d) in expected
            diffs.append(d)
        real = [d for d in diffs if not d.get("platformNormal") and not d["expected"]]
        state = c.get("state") or ("different" if real else "same")
        if state not in ("same", "different", "failed"):
            state = "different" if real else "same"
        path = c.get("path")
        await conn.execute(
            """insert into platform_checks (run_id, installation_id, app, path, criterion,
                                            position_a, position_b, screen_a, screen_b, label_a,
                                            label_b, image_a, image_b, width_a, height_a, width_b,
                                            height_b, state, differences, summary)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s, %s)""",
            (run_id, inst, app, path, (c.get("criterion") or None) and c["criterion"][:2000],
             c.get("positionA"), c.get("positionB"), c["screenA"][:60], c["screenB"][:60],
             (c.get("labelA") or None), (c.get("labelB") or None), c.get("imageA"),
             c.get("imageB"), c.get("widthA"), c.get("heightA"), c.get("widthB"),
             c.get("heightB"), state, json.dumps(diffs[:30]),
             (str(c.get("summary") or "")[:600] or None)))


def view(row: dict, links: dict) -> dict:
    diffs = row["differences"] or []
    real = [d for d in diffs if not d.get("platformNormal") and not d.get("expected")]
    return {"id": str(row["id"]), "runId": str(row["run_id"]) if row.get("run_id") else None,
            "criterion": row["criterion"], "path": row["path"], "state": row["state"],
            "summary": row["summary"],
            "a": {"screen": row["screen_a"], "label": row["label_a"]
                  or SCREEN_LABEL.get(row["screen_a"], row["screen_a"]),
                  "position": row["position_a"], "imageUrl": links.get(row["image_a"]),
                  "width": row["width_a"], "height": row["height_a"]},
            "b": {"screen": row["screen_b"], "label": row["label_b"]
                  or SCREEN_LABEL.get(row["screen_b"], row["screen_b"]),
                  "position": row["position_b"], "imageUrl": links.get(row["image_b"]),
                  "width": row["width_b"], "height": row["height_b"]},
            "differences": [{**d, "kindLabel": KIND_WORD.get(d.get("kind"), "Difference")}
                            for d in diffs],
            "counts": {"real": len(real), "normal": sum(1 for d in diffs if d.get("platformNormal")),
                       "expected": sum(1 for d in diffs if d.get("expected"))},
            "createdAt": row["created_at"].isoformat() if row.get("created_at") else None}


async def _views(conn, sql: str, args: tuple) -> list[dict]:
    cur = await conn.execute(sql, args)
    rows = [dict(zip([c.name for c in cur.description], r)) for r in await cur.fetchall()]
    links = await launcher.signed_urls([x for r in rows for x in (r["image_a"], r["image_b"])])
    return [view(r, links) for r in rows]


async def for_run(conn, run_id: str) -> list[dict]:
    return await _views(conn, """select * from platform_checks where run_id = %s
                                 order by position_a nulls last, created_at""", (run_id,))


async def for_screen(conn, installation_id: str, app: str, path: str) -> list[dict]:
    return await _views(conn, """select * from platform_checks where installation_id = %s
                                 and app = %s and path = %s order by created_at desc limit 3""",
                        (installation_id, app, path))


class ExpectedIn(BaseModel):
    checkId: str = Field(max_length=60)
    n: int = Field(ge=1, le=100)
    expected: bool


@router.post("/forge/jira/platforms/expected")
async def mark_expected(body: ExpectedIn,
                        ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Mark one difference as expected on these platforms (or take the mark back). It is
    remembered for the app, and every check of it is updated."""
    async with db.pool.connection() as conn:
        cur = await conn.execute("select * from platform_checks where id::text = %s and "
                                 "installation_id = %s", (body.checkId, ctx.installation_id))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(404, {"error": "That comparison no longer exists."})
        check = dict(zip([c.name for c in cur.description], row))
        diff = next((d for d in check["differences"] or [] if d.get("n") == body.n), None)
        if not diff:
            raise HTTPException(404, {"error": "That difference is no longer there."})
        fp = diff_fingerprint(diff)
        if body.expected:
            await conn.execute(
                """insert into platform_expected (installation_id, app, fingerprint, what,
                                                  marked_by)
                   values (%s, %s, %s, %s, %s) on conflict do nothing""",
                (ctx.installation_id, check["app"] or "", fp, (diff.get("what") or "")[:300],
                 ctx.account_id))
        else:
            await conn.execute("""delete from platform_expected where installation_id = %s
                                  and app = %s and fingerprint = %s""",
                               (ctx.installation_id, check["app"] or "", fp))
        # Every comparison of this app with the same difference follows the mark.
        rows = await (await conn.execute(
            """select id, differences from platform_checks where installation_id = %s
               and app is not distinct from %s and created_at > now() - interval '90 days'""",
            (ctx.installation_id, check["app"]))).fetchall()
        for cid, diffs in rows:
            changed = False
            for d in diffs or []:
                if diff_fingerprint(d) == fp and bool(d.get("expected")) != body.expected:
                    d["expected"] = body.expected
                    changed = True
            if changed:
                real = [d for d in diffs if not d.get("platformNormal") and not d.get("expected")]
                await conn.execute(
                    """update platform_checks set differences = %s,
                              state = case when state = 'failed' then state
                                           when %s then 'different' else 'same' end
                       where id = %s""", (json.dumps(diffs), bool(real), cid))
        updated = await _views(conn, "select * from platform_checks where id = %s",
                               (check["id"],))
    return {"check": updated[0] if updated else None}
