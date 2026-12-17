"""Run presets: named settings for a run, such as "Dark mode", "French" or "Admin on a phone".

A preset can set the colour scheme the browser asks for, its language, the test account (and so
the role) to sign in with, the screens, and extra instructions for the tester. Admins keep them
in settings; anyone can pick one in the panel ("Re-run with a preset"), in a comment or from an
automation rule.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .accounts import require_settings
from .forge_auth import ForgeContext, forge_context

router = APIRouter()

LOCALE = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?$")
# Languages offered in settings; any BCP 47 tag of this shape also works.
LANGUAGES = {"de-DE": "German", "es-ES": "Spanish", "fr-FR": "French", "it-IT": "Italian",
             "ja-JP": "Japanese", "nl-NL": "Dutch", "pt-BR": "Portuguese (Brazil)",
             "ar-SA": "Arabic", "hi-IN": "Hindi", "zh-CN": "Chinese (Simplified)",
             "ko-KR": "Korean", "pl-PL": "Polish", "sv-SE": "Swedish", "tr-TR": "Turkish"}


def present(row: dict) -> dict:
    return {"id": str(row["id"]), "name": row["name"], "colorScheme": row["color_scheme"],
            "locale": row["locale"],
            "testAccountId": str(row["test_account_id"]) if row["test_account_id"] else None,
            "screens": row["screens"] or [], "steering": row["steering"],
            "places": row.get("places") or []}


async def list_presets(conn, installation_id: str) -> list[dict]:
    cur = await conn.execute(
        "select * from run_presets where installation_id = %s order by lower(name)",
        (installation_id,))
    cols = [c.name for c in cur.description]
    return [present(dict(zip(cols, r))) for r in await cur.fetchall()]


async def get_preset(conn, installation_id: str, preset_id: str) -> dict | None:
    cur = await conn.execute(
        "select * from run_presets where id = %s and installation_id = %s",
        (preset_id, installation_id))
    row = await cur.fetchone()
    return present(dict(zip([c.name for c in cur.description], row))) if row else None


async def find_by_name(conn, installation_id: str, text: str) -> dict | None:
    """The preset a comment or rule names ("with the Dark mode preset", "as French")."""
    low = text.lower()
    best = None
    for p in await list_presets(conn, installation_id):
        if p["name"].lower() in low and (not best or len(p["name"]) > len(best["name"])):
            best = p
    return best


def instructions(preset: dict) -> str | None:
    """What the tester is told about the preset, next to the browser settings themselves."""
    lines = []
    if preset.get("locale"):
        lang = LANGUAGES.get(preset["locale"], preset["locale"])
        lines.append(f"The browser's language is {lang} ({preset['locale']}). Expect the app's "
                     f"text in {lang} where it supports it; untranslated text, broken layout from "
                     "longer words, or mixed languages count as failures of a criterion only "
                     "when they get in the way of it.")
    if preset.get("colorScheme") == "dark":
        lines.append("The browser asks for dark mode. Check text stays readable and controls "
                     "stay visible in dark colours while you test.")
    if preset.get("steering"):
        lines.append(preset["steering"])
    return "\n".join(lines) or None


# ---------------------------------------------------------------- settings routes

@router.post("/forge/settings/presets/list")
async def presets_list(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        return {"presets": await list_presets(conn, ctx.installation_id),
                "languages": [{"value": k, "label": v} for k, v in sorted(
                    LANGUAGES.items(), key=lambda kv: kv[1])]}


class SavePreset(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=60)
    colorScheme: Literal["dark", "light"] | None = None
    locale: str | None = Field(default=None, max_length=10)
    testAccountId: str | None = None
    screens: list[Literal["desktop", "tablet", "phone", "firefox", "edge", "safari"]] = Field(
        default_factory=list,
                                                                  max_length=6)
    steering: str | None = Field(default=None, max_length=1000)
    places: list[str] = Field(default_factory=list, max_length=6)


@router.post("/forge/settings/presets/save")
async def presets_save(body: SavePreset,
                       ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    locale = (body.locale or "").strip() or None
    if locale and not LOCALE.match(locale):
        raise HTTPException(400, {"error": "Use a language code like fr-FR or de."})
    account = body.testAccountId or None
    async with db.pool.connection() as conn:
        if account:
            ok = await (await conn.execute(
                "select 1 from test_accounts where id = %s and installation_id = %s",
                (account, ctx.installation_id))).fetchone()
            if not ok:
                raise HTTPException(400, {"error": "That test account no longer exists."})
        clash = await (await conn.execute(
            """select id from run_presets where installation_id = %s and lower(name) = lower(%s)
               and id is distinct from %s::uuid""",
            (ctx.installation_id, body.name.strip(), body.id))).fetchone()
        if clash:
            raise HTTPException(400, {"error": f"A preset called {body.name.strip()} exists."})
        from .places import normalise as known_places
        values = (body.name.strip(), body.colorScheme, locale, account,
                  list(dict.fromkeys(body.screens)) or None,
                  (body.steering or "").strip() or None,
                  await known_places(conn, ctx.installation_id, body.places) or None)
        if body.id:
            await conn.execute(
                """update run_presets set name = %s, color_scheme = %s, locale = %s,
                          test_account_id = %s, screens = %s, steering = %s, places = %s,
                          updated_at = now()
                   where id = %s and installation_id = %s""",
                (*values, body.id, ctx.installation_id))
        else:
            await conn.execute(
                """insert into run_presets (name, color_scheme, locale, test_account_id,
                                            screens, steering, places, installation_id,
                                            created_by)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (*values, ctx.installation_id, ctx.account_id))
    return await presets_list(ctx)


class PresetRef(BaseModel):
    id: str


@router.post("/forge/settings/presets/delete")
async def presets_delete(body: PresetRef,
                         ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    async with db.pool.connection() as conn:
        await conn.execute("delete from run_presets where id = %s and installation_id = %s",
                           (body.id, ctx.installation_id))
    return await presets_list(ctx)
