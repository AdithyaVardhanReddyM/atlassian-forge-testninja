"""Encryption for test account passwords at rest.

Fernet (AES-128-CBC with HMAC-SHA256) with a key derived from TESTNINJA_CREDENTIALS_KEY, or,
until that secret exists, from TESTNINJA_RUNNER_SECRET with a separate HKDF label so the two
uses never share key material. Each installation gets its own derived key, so a ciphertext copied
between tenants does not decrypt. Planned upgrade: Cloud KMS envelope keys per tenant.
"""

from __future__ import annotations

import base64
import os

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def _root() -> bytes:
    key = os.environ.get("TESTNINJA_CREDENTIALS_KEY") or os.environ.get("TESTNINJA_RUNNER_SECRET")
    if not key:
        raise RuntimeError("No credentials key configured")
    return key.encode()


def _fernet(installation_id: str) -> Fernet:
    derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"testninja-credentials-v1",
                   info=f"tenant:{installation_id}".encode()).derive(_root())
    return Fernet(base64.urlsafe_b64encode(derived))


def seal(installation_id: str, plaintext: str) -> str:
    return _fernet(installation_id).encrypt(plaintext.encode()).decode()


def unseal(installation_id: str, token: str) -> str:
    try:
        return _fernet(installation_id).decrypt(token.encode()).decode()
    except InvalidToken as err:
        raise RuntimeError("stored password could not be decrypted") from err
