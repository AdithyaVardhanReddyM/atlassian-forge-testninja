"""A team's own AI model (settings → AI model).

By default TestNinja's tester, explorers, page and design checks, Rovo answers and drafted
criteria use TestNinja's own model, which TestNinja pays for. A site admin can instead name
their own provider, model and key: every model call for that site then goes to the team's
provider, on the team's bill and under the team's agreement with that provider.

- Providers go through LiteLLM, which the backend and runner already use: OpenAI, Anthropic,
  Google Gemini, OpenRouter, or any OpenAI-compatible endpoint (Azure OpenAI, a gateway,
  a self-hosted model) by its address.
- The key is sealed per installation (secrets_box) and never comes back to the browser; the
  settings page shows its last four characters only.
- Saving makes one small call first: a key or model the provider refuses is never saved.
- There is no fallback to TestNinja's model when the team's provider fails later: a team that
  chose its own provider chose where its screens go, so the run stops and says why.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
from typing import Annotated
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db
from .accounts import require_settings
from .forge_auth import ForgeContext, forge_context
from .runs import runner_auth
from .secrets_box import seal, unseal

log = logging.getLogger("testninja.own_model")
router = APIRouter()

# Provider → LiteLLM's prefix for its model names.
PREFIX = {"openai": "openai", "anthropic": "anthropic", "gemini": "gemini",
          "openrouter": "openrouter", "compatible": "openai"}
NAMES = {"openai": "OpenAI", "anthropic": "Anthropic", "gemini": "Google Gemini",
         "openrouter": "OpenRouter", "compatible": "OpenAI-compatible endpoint"}
MODEL_NAME = re.compile(r"^[A-Za-z0-9._:/@+-]{1,200}$")
CHECK_TIMEOUT_S = 20      # Forge waits about 25 s for the backend


async def site_model(installation_id: str | None) -> dict | None:
    """The site's own model as LiteLLM options ({model, api_key, api_base?}), or None for
    TestNinja's model."""
    if not installation_id:
        return None
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            """select model_provider, model_name, model_base_url, model_key_sealed
               from installations where installation_id = %s""",
            (installation_id,))).fetchone()
    if not row or not row[0] or not row[1] or not row[3]:
        return None
    return litellm_options(row[0], row[1], unseal(installation_id, row[3]), row[2])


def litellm_options(provider: str, name: str, key: str, base_url: str | None) -> dict:
    opts = {"model": f"{PREFIX[provider]}/{name}", "api_key": key}
    if provider == "compatible" and base_url:
        opts["api_base"] = base_url
    return opts


def view(row: tuple | None) -> dict:
    provider, name, base, hint, checked = row or (None, None, None, None, None)
    return {"provider": provider or "testninja", "providerName": NAMES.get(provider or "", ""),
            "model": name or "", "baseUrl": base or "", "keyHint": hint or "",
            "checkedAt": checked.isoformat() if checked else None,
            "providers": [{"value": k, "label": v} for k, v in NAMES.items()]}


async def _row(conn, installation_id: str):
    return await (await conn.execute(
        """select model_provider, model_name, model_base_url, model_key_hint, model_checked_at
           from installations where installation_id = %s""", (installation_id,))).fetchone()


@router.post("/forge/settings/model")
async def model_settings(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        return view(await _row(conn, ctx.installation_id))


class ModelIn(BaseModel):
    provider: str = Field(pattern="^(testninja|openai|anthropic|gemini|openrouter|compatible)$")
    model: str = ""
    apiKey: str = ""           # empty: keep the saved key (same provider only)
    baseUrl: str = ""


async def check_base_url(url: str) -> str:
    """An endpoint address TestNinja may call: https, and not an address inside TestNinja's
    own network (loopback, private ranges, cloud metadata)."""
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise HTTPException(400, {"error": "The endpoint address must start with https://."})
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, parsed.hostname, parsed.port or 443)
    except socket.gaierror:
        raise HTTPException(400, {"error": f"{parsed.hostname} could not be found."})
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise HTTPException(400, {"error": "That address points inside a private network, "
                                               "which TestNinja cannot reach."})
    return url.strip().rstrip("/")


def plain_refusal(err: Exception, provider: str) -> str:
    """One sentence for why the provider refused the check call."""
    name, text = type(err).__name__, str(err)
    who = NAMES[provider]
    if "Authentication" in name or "PermissionDenied" in name or " 401" in text:
        return f"{who} refused the key. Check it and that it may use this model."
    if "NotFound" in name or "model_not_found" in text or "does not exist" in text:
        return f"{who} has no model called that, or this key cannot use it."
    if "RateLimit" in name or "quota" in text.lower():
        return f"{who} answered that this key is out of quota or rate-limited."
    if "Timeout" in name or "Connect" in name:
        return f"{who} did not answer in time. Check the address and try again."
    return f"{who} refused the check call ({name}): {text[:200]}"


async def check_call(opts: dict, provider: str) -> None:
    from .impact import load_litellm
    litellm = await load_litellm()
    try:
        await asyncio.wait_for(litellm.acompletion(
            messages=[{"role": "user", "content": "Reply with the word OK."}],
            max_tokens=64, **opts), CHECK_TIMEOUT_S)
    except Exception as err:  # noqa: BLE001 - every refusal becomes one plain sentence
        log.info("own model check failed: %s %s", type(err).__name__, str(err)[:300])
        raise HTTPException(400, {"error": plain_refusal(err, provider)})


@router.post("/forge/settings/model/save")
async def model_settings_save(body: ModelIn,
                              ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    require_settings(ctx)
    from .runs import upsert_installation
    await upsert_installation(ctx)
    site = ctx.installation_id
    if body.provider == "testninja":
        async with db.pool.connection() as conn:
            await conn.execute(
                """update installations set model_provider = null, model_name = null,
                          model_base_url = null, model_key_sealed = null, model_key_hint = null,
                          model_checked_at = null where installation_id = %s""", (site,))
            return view(await _row(conn, site))
    name = body.model.strip()
    if not MODEL_NAME.match(name):
        raise HTTPException(400, {"error": "Name the model as your provider does, for example "
                                           "the id in its model list."})
    base = await check_base_url(body.baseUrl) if body.provider == "compatible" else None
    key = body.apiKey.strip()
    if not key:
        async with db.pool.connection() as conn:
            saved = await (await conn.execute(
                "select model_provider, model_key_sealed from installations "
                "where installation_id = %s", (site,))).fetchone()
        if not saved or saved[0] != body.provider or not saved[1]:
            raise HTTPException(400, {"error": "Paste the API key for this provider."})
        key = unseal(site, saved[1])
    await check_call(litellm_options(body.provider, name, key, base), body.provider)
    async with db.pool.connection() as conn:
        await conn.execute(
            """update installations set model_provider = %s, model_name = %s,
                      model_base_url = %s, model_key_sealed = %s, model_key_hint = %s,
                      model_checked_at = now() where installation_id = %s""",
            (body.provider, name, base, seal(site, key), key[-4:], site))
        return view(await _row(conn, site))


@router.get("/runner/runs/{run_id}/model")
async def runner_model(run_id: Annotated[str, Depends(runner_auth)]) -> dict:
    """The site's own model for this run, while the run is active; {} means TestNinja's."""
    async with db.pool.connection() as conn:
        row = await (await conn.execute(
            "select installation_id from runs where id = %s and state in ('queued', 'running')",
            (run_id,))).fetchone()
    if not row:
        return {}
    opts = await site_model(row[0])
    if not opts:
        return {}
    return {"model": opts["model"], "apiKey": opts["api_key"], "apiBase": opts.get("api_base")}
