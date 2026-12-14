"""API tests against the real Neon database in .env, with locally signed Forge tokens."""

import time
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from dotenv import load_dotenv
from fastapi.testclient import TestClient

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

APP_UUID = "00000000-0000-4000-8000-000000000001"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeJwks:
    def get_signing_key_from_jwt(self, _token):
        return jwt.PyJWK.from_dict({**jwt.algorithms.RSAAlgorithm.to_jwk(
            KEY.public_key(), as_dict=True), "alg": "RS256"})


def make_token(**overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": "forge/invocation-token", "aud": f"ari:cloud:ecosystem::app/{APP_UUID}",
        "iat": now, "nbf": now, "exp": now + 60, "jti": "test",
        "app": {"id": f"ari:cloud:ecosystem::app/{APP_UUID}", "installationId": "inst-test-1",
                "environment": {"type": "DEVELOPMENT"}, "module": {"key": "issue-panel"}},
        "context": {"cloudId": "cloud-test", "siteUrl": "https://example.atlassian.net"},
        "principal": "acct-test",
    }
    claims.update(overrides)
    return jwt.encode(claims, KEY, algorithm="RS256")


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("FORGE_APP_ID", APP_UUID)
    from testninja_backend import forge_auth, main
    monkeypatch.setattr(forge_auth, "_jwks_client", lambda: FakeJwks())
    with TestClient(main.app) as c:
        yield c


def test_health(client):
    assert client.get("/health").json()["database"] == "ok"


def test_panel_rejects_missing_token(client):
    assert client.post("/forge/jira/issue-panel", json={}).status_code == 401


def test_panel_rejects_wrong_audience(client):
    bad = make_token(aud="ari:cloud:ecosystem::app/someone-else")
    r = client.post("/forge/jira/issue-panel", json={},
                    headers={"Authorization": f"Bearer {bad}"})
    assert r.status_code == 401


def test_panel_accepts_valid_token(client):
    r = client.post("/forge/jira/issue-panel", json={"issueKey": "TN-1"},
                    headers={"Authorization": f"Bearer {make_token()}"})
    body = r.json()
    assert r.status_code == 200, body
    assert body["connected"] and body["issueKey"] == "TN-1"
    assert body["site"] == "https://example.atlassian.net"
    assert body["accountId"] == "acct-test"
