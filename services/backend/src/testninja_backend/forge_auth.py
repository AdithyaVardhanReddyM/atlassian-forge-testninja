"""Verify the Forge Invocation Token (FIT) that Forge Remote sends with every call.

Forge signs a JWT for each invocation: iss "forge/invocation-token", aud our app's ARI.
We check the signature against Atlassian's JWKS, then read who is calling and from where.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Header, HTTPException

JWKS_URL = os.environ.get(
    "FORGE_JWKS_URL", "https://forge.cdn.prod.atlassian-dev.net/.well-known/jwks.json")
ISSUER = "forge/invocation-token"
ALLOWED_ALGORITHMS = ["RS256", "RS384", "RS512", "ES256", "ES384", "PS256"]


def app_ari() -> str:
    app_id = os.environ.get("FORGE_APP_ID", "").strip()
    if not app_id:
        raise RuntimeError("FORGE_APP_ID is not set")
    return app_id if app_id.startswith("ari:") else f"ari:cloud:ecosystem::app/{app_id}"


@lru_cache(maxsize=1)
def _jwks_client() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(JWKS_URL, cache_keys=True, lifespan=3600)


@dataclass(frozen=True)
class ForgeContext:
    installation_id: str
    environment_type: str
    cloud_id: str | None
    site_url: str | None
    account_id: str | None
    module_key: str | None
    claims: dict


def verify_fit(token: str) -> ForgeContext:
    signing_key = _jwks_client().get_signing_key_from_jwt(token)
    claims = jwt.decode(
        token, signing_key.key, algorithms=ALLOWED_ALGORITHMS,
        audience=app_ari(), issuer=ISSUER,
        options={"require": ["exp", "iat", "aud", "iss"]},
    )
    app = claims.get("app") or {}
    if app.get("id") and app["id"] != app_ari():
        raise jwt.InvalidTokenError("app.id does not match this backend's app")
    installation_id = app.get("installationId") or (app.get("installation") or {}).get("id")
    if not installation_id:
        raise jwt.InvalidTokenError("token has no installation id")
    context = claims.get("context") or {}
    principal = claims.get("principal")
    account_id = principal.get("accountId") if isinstance(principal, dict) else principal
    return ForgeContext(
        installation_id=installation_id,
        environment_type=(app.get("environment") or {}).get("type", "unknown"),
        cloud_id=context.get("cloudId"),
        site_url=context.get("siteUrl"),
        account_id=account_id,
        module_key=(app.get("module") or {}).get("key"),
        claims=claims,
    )


def forge_context(authorization: str = Header(default="")) -> ForgeContext:
    """FastAPI dependency: reject any request without a valid FIT."""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, {"error": "missing Forge invocation token"})
    try:
        return verify_fit(token)
    except jwt.PyJWTError as err:
        raise HTTPException(401, {"error": f"invalid Forge invocation token: {err}"}) from err
