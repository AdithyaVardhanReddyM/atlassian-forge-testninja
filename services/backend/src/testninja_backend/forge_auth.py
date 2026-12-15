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


def _ari(app_id: str) -> str:
    return app_id if app_id.startswith("ari:") else f"ari:cloud:ecosystem::app/{app_id}"


def app_aris() -> dict[str, str]:
    """ARIs of our Forge apps, by product. FORGE_APP_ID is the Jira and Confluence app;
    FORGE_BITBUCKET_APP_ID is the Bitbucket app."""
    jira = os.environ.get("FORGE_APP_ID", "").strip()
    if not jira:
        raise RuntimeError("FORGE_APP_ID is not set")
    aris = {_ari(jira): "jira"}
    bitbucket = os.environ.get("FORGE_BITBUCKET_APP_ID", "").strip()
    if bitbucket:
        aris[_ari(bitbucket)] = "bitbucket"
    return aris


def app_ari() -> str:
    return _ari(os.environ["FORGE_APP_ID"].strip())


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
    product: str = "jira"                 # which of our apps was invoked: jira or bitbucket
    workspace_id: str | None = None       # Bitbucket workspace uuid, for the Bitbucket app
    api_base_url: str | None = None       # where this installation's product API calls go


def verify_fit(token: str) -> ForgeContext:
    signing_key = _jwks_client().get_signing_key_from_jwt(token)
    aris = app_aris()
    claims = jwt.decode(
        token, signing_key.key, algorithms=ALLOWED_ALGORITHMS,
        audience=list(aris), issuer=ISSUER,
        options={"require": ["exp", "iat", "aud", "iss"]},
    )
    app = claims.get("app") or {}
    aud = claims.get("aud")
    aud = aud[0] if isinstance(aud, list) else aud
    if app.get("id") and app["id"] != aud:
        raise jwt.InvalidTokenError("app.id does not match the token audience")
    installation_id = app.get("installationId") or (app.get("installation") or {}).get("id")
    if not installation_id:
        raise jwt.InvalidTokenError("token has no installation id")
    context = claims.get("context") or {}
    principal = claims.get("principal")
    account_id = principal.get("accountId") if isinstance(principal, dict) else principal
    return ForgeContext(
        installation_id=installation_id,
        environment_type=(app.get("environment") or {}).get("type", "unknown"),
        cloud_id=context.get("cloudId") or installation_cloud_id(app),
        site_url=context.get("siteUrl"),
        account_id=account_id,
        module_key=(app.get("module") or {}).get("key"),
        claims=claims,
        product=aris.get(aud, "jira"),
        workspace_id=context.get("workspaceId") or (context.get("workspace") or {}).get("uuid"),
        api_base_url=app.get("apiBaseUrl"),
    )


def installation_cloud_id(app: dict) -> str | None:
    """The Jira site's cloud id from the installation contexts, for calls that carry no module
    context (the Rovo agent connector, product events): "ari:cloud:jira::site/<cloudId>"."""
    contexts = (app.get("installation") or {}).get("contexts") or []
    for c in contexts:
        if isinstance(c, dict) and c.get("cloudId"):
            return c["cloudId"]
        ari = c if isinstance(c, str) else (c.get("ari") or c.get("id") or "") \
            if isinstance(c, dict) else ""
        if "::site/" in ari:
            return ari.rsplit("/", 1)[-1]
    return None


def forge_context(authorization: str = Header(default="")) -> ForgeContext:
    """FastAPI dependency: reject any request without a valid FIT."""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, {"error": "missing Forge invocation token"})
    try:
        return verify_fit(token)
    except jwt.PyJWTError as err:
        raise HTTPException(401, {"error": f"invalid Forge invocation token: {err}"}) from err
