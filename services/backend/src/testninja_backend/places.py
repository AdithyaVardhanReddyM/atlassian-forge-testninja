"""Places: where a run reaches the app from.

TestNinja's browsers run in the United States. A run can also test from other countries: its
traffic then leaves through an exit point in that country (a small machine in the Google Cloud
region there, which the runner starts and which stops itself when idle; runner `exits.py`),
or through a team's own proxy. The browser takes the place's language and time zone too, and
each run reports how Cloudflare saw the visitor, so results say where the app saw them from.

Each web check (Chrome at any size, Firefox, Edge) is made once per place a run lists; apps on
cloud phones and Safari on the cloud iPhone run once, from the United States.
"""

from __future__ import annotations

import re
from typing import Annotated
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .accounts import require_settings
from .forge_auth import ForgeContext, forge_context
from .secrets_box import seal, unseal

router = APIRouter()

# (id, country, name, city, Google Cloud zone, language, time zone, latitude, longitude)
_BUILTIN = (
    ("us", "US", "United States", "Ashburn, Virginia", None, "en-US", "America/New_York",
     39.04, -77.49),
    ("ca", "CA", "Canada", "Toronto", "northamerica-northeast2-a", "en-CA", "America/Toronto",
     43.65, -79.38),
    ("mx", "MX", "Mexico", "Querétaro", "northamerica-south1-a", "es-MX", "America/Mexico_City",
     20.59, -100.39),
    ("br", "BR", "Brazil", "São Paulo", "southamerica-east1-a", "pt-BR", "America/Sao_Paulo",
     -23.55, -46.63),
    ("cl", "CL", "Chile", "Santiago", "southamerica-west1-a", "es-CL", "America/Santiago",
     -33.45, -70.67),
    ("gb", "GB", "United Kingdom", "London", "europe-west2-a", "en-GB", "Europe/London",
     51.51, -0.13),
    ("de", "DE", "Germany", "Frankfurt", "europe-west3-a", "de-DE", "Europe/Berlin",
     50.11, 8.68),
    ("fr", "FR", "France", "Paris", "europe-west9-a", "fr-FR", "Europe/Paris", 48.86, 2.35),
    ("nl", "NL", "Netherlands", "Eemshaven", "europe-west4-a", "nl-NL", "Europe/Amsterdam",
     53.44, 6.83),
    ("be", "BE", "Belgium", "Saint-Ghislain", "europe-west1-b", "fr-BE", "Europe/Brussels",
     50.45, 3.82),
    ("es", "ES", "Spain", "Madrid", "europe-southwest1-a", "es-ES", "Europe/Madrid",
     40.42, -3.70),
    ("it", "IT", "Italy", "Milan", "europe-west8-a", "it-IT", "Europe/Rome", 45.46, 9.19),
    ("ch", "CH", "Switzerland", "Zurich", "europe-west6-a", "de-CH", "Europe/Zurich",
     47.38, 8.54),
    ("pl", "PL", "Poland", "Warsaw", "europe-central2-a", "pl-PL", "Europe/Warsaw",
     52.23, 21.01),
    ("se", "SE", "Sweden", "Stockholm", "europe-north2-a", "sv-SE", "Europe/Stockholm",
     59.33, 18.07),
    ("fi", "FI", "Finland", "Hamina", "europe-north1-a", "fi-FI", "Europe/Helsinki",
     60.57, 27.20),
    ("il", "IL", "Israel", "Tel Aviv", "me-west1-a", "he-IL", "Asia/Jerusalem", 32.09, 34.78),
    ("qa", "QA", "Qatar", "Doha", "me-central1-a", "ar-QA", "Asia/Qatar", 25.29, 51.53),
    ("sa", "SA", "Saudi Arabia", "Dammam", "me-central2-a", "ar-SA", "Asia/Riyadh",
     26.43, 50.10),
    ("za", "ZA", "South Africa", "Johannesburg", "africa-south1-a", "en-ZA",
     "Africa/Johannesburg", -26.20, 28.05),
    ("in", "IN", "India", "Mumbai", "asia-south1-a", "en-IN", "Asia/Kolkata", 19.08, 72.88),
    ("sg", "SG", "Singapore", "Singapore", "asia-southeast1-a", "en-SG", "Asia/Singapore",
     1.35, 103.82),
    ("id", "ID", "Indonesia", "Jakarta", "asia-southeast2-a", "id-ID", "Asia/Jakarta",
     -6.21, 106.85),
    ("jp", "JP", "Japan", "Tokyo", "asia-northeast1-a", "ja-JP", "Asia/Tokyo", 35.68, 139.69),
    ("kr", "KR", "South Korea", "Seoul", "asia-northeast3-a", "ko-KR", "Asia/Seoul",
     37.57, 126.98),
    ("tw", "TW", "Taiwan", "Changhua", "asia-east1-a", "zh-TW", "Asia/Taipei", 24.08, 120.54),
    ("hk", "HK", "Hong Kong", "Hong Kong", "asia-east2-a", "zh-HK", "Asia/Hong_Kong",
     22.32, 114.17),
    ("au", "AU", "Australia", "Sydney", "australia-southeast1-a", "en-AU", "Australia/Sydney",
     -33.87, 151.21),
)
BUILTIN = {
    p[0]: {"id": p[0], "country": p[1], "name": p[2], "city": p[3], "locale": p[5],
           "timezone": p[6], "lat": p[7], "lng": p[8], "builtin": True,
           "exit": ({"kind": "gcp", "id": p[0], "zone": p[4], "region": p[4].rsplit("-", 1)[0]}
                    if p[4] else {"kind": "direct"})}
    for p in _BUILTIN
}
MAX_PLACES = 6
CUSTOM_ID = re.compile(r"^c:[0-9a-f-]{36}$")
LOCALE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{2,4})?(-[A-Z]{2})?$")
# Words people use for a country in a request ("from Germany", "from the UK").
_ALIASES = {"usa": "us", "america": "us", "the us": "us", "the usa": "us",
            "the united states": "us", "uk": "gb", "the uk": "gb", "britain": "gb",
            "england": "gb", "great britain": "gb", "the united kingdom": "gb",
            "korea": "kr", "the netherlands": "nl", "holland": "nl", "uae": None}


def public(place: dict) -> dict:
    """A place as the Jira UI and other agents see it (never its proxy)."""
    keep = ("id", "country", "name", "city", "locale", "timezone", "builtin")
    out = {k: place.get(k) for k in keep}
    out["label"] = label(place)
    out["proxyHost"] = place.get("proxyHost")
    return out


def label(place: dict | None) -> str:
    if not place:
        return ""
    city = place.get("city")
    return f"{place['name']} ({city})" if city and city != place["name"] else place["name"]


async def custom_places(conn, installation_id: str, with_proxy: bool = False) -> list[dict]:
    cur = await conn.execute(
        """select id, name, country, city, locale, timezone, proxy_ciphertext, proxy_host
           from custom_places where installation_id = %s order by lower(name)""",
        (installation_id,))
    out = []
    for r in await cur.fetchall():
        base = BUILTIN.get((r[2] or "").lower(), {})
        place = {"id": f"c:{r[0]}", "country": r[2], "name": r[1], "city": r[3],
                 "locale": r[4] or base.get("locale"),
                 "timezone": r[5] or base.get("timezone"),
                 "lat": base.get("lat"), "lng": base.get("lng"), "builtin": False,
                 "proxyHost": r[7]}
        if with_proxy:
            place["exit"] = {"kind": "proxy", "url": unseal(installation_id, r[6])}
        out.append(place)
    return out


async def catalog(conn, installation_id: str) -> list[dict]:
    return [public(p) for p in BUILTIN.values()] + [
        public(p) for p in await custom_places(conn, installation_id)]


async def normalise(conn, installation_id: str, ids: list[str] | None) -> list[str]:
    """Known place ids, each once, at most six, in the order given."""
    if not ids:
        return []
    custom = {p["id"] for p in await custom_places(conn, installation_id)} \
        if any(CUSTOM_ID.match(i or "") for i in ids) else set()
    out = [i for i in dict.fromkeys(ids) if i in BUILTIN or i in custom]
    return out[:MAX_PLACES]


async def runner_places(conn, installation_id: str, ids: list[str] | None) -> list[dict]:
    """Everything the runner needs per place, the team's proxy included."""
    if not ids:
        return []
    custom = {p["id"]: p for p in await custom_places(conn, installation_id, with_proxy=True)} \
        if any(CUSTOM_ID.match(i or "") for i in ids) else {}
    out = []
    for i in ids:
        p = BUILTIN.get(i) or custom.get(i)
        if p:
            out.append({**{k: v for k, v in p.items() if k != "proxyHost"}, "label": label(p)})
    return out


async def labels(conn, installation_id: str, ids: list[str] | None) -> dict[str, str]:
    if not ids:
        return {}
    known = {p["id"]: p for p in await catalog(conn, installation_id)}
    return {i: known[i]["label"] if i in known else i for i in ids}


def _names() -> dict[str, str]:
    names = {p["name"].lower(): p["id"] for p in BUILTIN.values()}
    names.update({p["city"].lower(): p["id"] for p in BUILTIN.values()
                  if p["city"] and "," not in p["city"]})
    names.update({k: v for k, v in _ALIASES.items() if v})
    return names


_FROM = re.compile(r"\bfrom\s+((?:the\s+)?[a-zà-ÿ ]+?(?:\s*(?:,|and|&)\s*(?:the\s+)?"
                   r"[a-zà-ÿ ]+?)*)(?=$|[.,;:!?)]|\s+(?:on|in|with|using|at|for|as|and then)\b)",
                   re.I)
_EVERYWHERE = re.compile(r"\bfrom\s+(every|all)\s+(places?|countries|regions)\b", re.I)


def from_text(text: str | None, custom: list[dict] | None = None) -> list[str]:
    """Places named in a request: "test from Germany and Japan", "from Doha", "from the UK".
    Only words after "from" count, so "in French" or "the Japan team" never pick a place."""
    low = (text or "").lower()
    if not low:
        return []
    names = _names()
    for p in custom or []:
        names[p["name"].lower()] = p["id"]
    found: list[str] = []
    for m in _FROM.finditer(low):
        for part in re.split(r"\s*(?:,|\band\b|&)\s*", m.group(1)):
            part = part.strip()
            key = part if part in names else re.sub(r"^the\s+", "", part)
            if key in names:
                found.append(names[key])
    return list(dict.fromkeys(found))[:MAX_PLACES]


def strip_words(text: str) -> str:
    """The text without "from <place>" phrases (what is left may be an instruction)."""
    names = sorted(_names(), key=len, reverse=True)
    rx = re.compile(r"\bfrom\s+(?:the\s+)?(?:" + "|".join(re.escape(n) for n in names) +
                    r")(?:\s*(?:,|and|&)\s*(?:the\s+)?(?:" +
                    "|".join(re.escape(n) for n in names) + r"))*", re.I)
    return rx.sub(" ", text)


def plan(checks: list[tuple], places: list[str] | None, web: tuple[str, ...]) -> list[tuple]:
    """(criterion, screen, place) rows: each web check once per place, place by place in the
    order given; the others once, with no place."""
    if not places:
        return [(c[0], c[1], c[2] if len(c) > 2 else None) for c in checks]
    out = []
    for c in checks:
        if len(c) > 2:
            out.append(c)
        elif c[1] in web:
            out += [(c[0], c[1], p) for p in places]
        else:
            out.append((c[0], c[1], None))
    return out


def proxy_host(url: str) -> str | None:
    try:
        u = urlparse(url)
    except ValueError:
        return None
    return f"{u.hostname}:{u.port}" if u.hostname and u.port else u.hostname


# ---------------------------------------------------------------- settings routes

class PlaceIn(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=80)
    country: str = Field(min_length=2, max_length=2)
    city: str | None = Field(default=None, max_length=80)
    locale: str | None = Field(default=None, max_length=20)
    timezone: str | None = Field(default=None, max_length=60)
    proxy: str | None = Field(default=None, max_length=1000)


class PlaceRef(BaseModel):
    id: str


@router.post("/forge/jira/places")
async def places_list(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        return {"places": await catalog(conn, ctx.installation_id)}


def _check_proxy(url: str) -> None:
    u = urlparse(url)
    if u.scheme not in ("http", "https", "socks5", "socks5h") or not u.hostname or not u.port:
        raise HTTPException(400, {"error": "Give the proxy as scheme://user:password@host:port "
                                           "with http, https or socks5."})


@router.post("/forge/jira/places/save")
async def places_save(body: PlaceIn, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    from zoneinfo import available_timezones
    country = body.country.upper()
    locale = (body.locale or "").strip() or None
    tz = (body.timezone or "").strip() or None
    if locale and not LOCALE.match(locale):
        raise HTTPException(400, {"error": "Write the language as a code such as de-DE."})
    if tz and tz not in available_timezones():
        raise HTTPException(400, {"error": "Write the time zone as a name such as Europe/Berlin."})
    proxy = (body.proxy or "").strip() or None
    if proxy:
        _check_proxy(proxy)
    elif not body.id:
        raise HTTPException(400, {"error": "Give the proxy address this place goes through."})
    async with db.pool.connection() as conn:
        if body.id:
            pid = body.id.removeprefix("c:")
            sets = ["name = %s", "country = %s", "city = %s", "locale = %s", "timezone = %s"]
            args: list = [body.name.strip(), country, (body.city or "").strip() or None, locale, tz]
            if proxy:
                sets += ["proxy_ciphertext = %s", "proxy_host = %s"]
                args += [seal(ctx.installation_id, proxy), proxy_host(proxy)]
            row = await (await conn.execute(
                f"update custom_places set {', '.join(sets)} where id = %s and "
                "installation_id = %s returning id", (*args, pid, ctx.installation_id))).fetchone()
            if not row:
                raise HTTPException(404, {"error": "That place no longer exists."})
        else:
            await conn.execute(
                """insert into custom_places (installation_id, name, country, city, locale,
                                              timezone, proxy_ciphertext, proxy_host, created_by)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (ctx.installation_id, body.name.strip(), country,
                 (body.city or "").strip() or None, locale, tz,
                 seal(ctx.installation_id, proxy), proxy_host(proxy), ctx.account_id))
        return {"places": await catalog(conn, ctx.installation_id)}


@router.post("/forge/jira/places/delete")
async def places_delete(body: PlaceRef,
                        ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    async with db.pool.connection() as conn:
        await conn.execute("delete from custom_places where id = %s and installation_id = %s",
                           (body.id.removeprefix("c:"), ctx.installation_id))
        return {"places": await catalog(conn, ctx.installation_id)}
