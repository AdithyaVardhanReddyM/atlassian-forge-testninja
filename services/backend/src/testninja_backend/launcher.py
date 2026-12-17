"""Start the runner for one run, and sign links to its evidence.

In production each run is one execution of the Cloud Run Job `testninja-runner`; the run id
and a per-run token are passed as environment overrides, and the runner calls back to this
backend for its inputs and to report results. The runner never touches the database.

Locally (TESTNINJA_RUNNER_MODE=local) the same runner module is started as a subprocess.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import sys
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import google.auth
import google.auth.transport.requests
import httpx

log = logging.getLogger("testninja.launcher")

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "testninjs")
REGION = os.environ.get("TESTNINJA_REGION", "us-east4")
JOB = os.environ.get("TESTNINJA_RUNNER_JOB", "testninja-runner")
BUCKET = os.environ.get("TESTNINJA_EVIDENCE_BUCKET", "testninja-evidence-testninjs")


def runner_secret() -> bytes:
    secret = os.environ.get("TESTNINJA_RUNNER_SECRET", "")
    if not secret:
        raise RuntimeError("TESTNINJA_RUNNER_SECRET is not set")
    return secret.encode()


def run_token(run_id: str) -> str:
    """Token that lets one runner execution read and report exactly one run."""
    return hmac.new(runner_secret(), f"run:{run_id}".encode(), hashlib.sha256).hexdigest()


def check_run_token(run_id: str, token: str) -> bool:
    return hmac.compare_digest(run_token(run_id), token or "")


@lru_cache(maxsize=1)
def _credentials():
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    return creds


def _access_token() -> str:
    creds = _credentials()
    if not creds.valid:
        creds.refresh(google.auth.transport.requests.Request())
    return creds.token


def backend_url() -> str:
    return os.environ.get("TESTNINJA_BACKEND_URL",
                          "https://testninja-backend-958932356400.us-east4.run.app").rstrip("/")


async def launch(run_id: str) -> str:
    """Start the runner for `run_id`; returns the execution name (or local pid)."""
    env = {"TESTNINJA_RUN_ID": run_id, "TESTNINJA_RUN_TOKEN": run_token(run_id),
           "TESTNINJA_BACKEND_URL": backend_url()}
    if os.environ.get("TESTNINJA_RUNNER_MODE") == "local":
        root = Path(__file__).resolve().parents[4]
        proc = await asyncio.create_subprocess_exec(
            "uv", "run", "--package", "testninja-runner", "python", "-m",
            "testninja_runner.main", cwd=root, env={**os.environ, **env},
            stdout=sys.stdout, stderr=sys.stderr)
        return f"local-{proc.pid}"
    url = (f"https://run.googleapis.com/v2/projects/{PROJECT}/locations/{REGION}"
           f"/jobs/{JOB}:run")
    body = {"overrides": {"containerOverrides": [
        {"env": [{"name": k, "value": v} for k, v in env.items()]}]}}
    token = await asyncio.to_thread(_access_token)
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.post(url, json=body, headers={"Authorization": f"Bearer {token}"})
    if r.status_code >= 400:
        raise RuntimeError(f"Cloud Run Jobs refused to start the runner ({r.status_code}): "
                           f"{r.text[:300]}")
    # Long-running operation; its metadata names the execution.
    return (r.json().get("metadata") or {}).get("name", r.json().get("name", ""))


async def cancel(execution: str | None) -> None:
    if not execution or execution.startswith("local-"):
        if execution and execution.startswith("local-"):
            try:
                os.kill(int(execution.split("-", 1)[1]), 15)
            except (ProcessLookupError, ValueError):
                pass
        return
    token = await asyncio.to_thread(_access_token)
    async with httpx.AsyncClient(timeout=30) as http:
        await http.post(f"https://run.googleapis.com/v2/{execution}:cancel",
                        headers={"Authorization": f"Bearer {token}"})


@lru_cache(maxsize=1)
def _bucket():
    from google.cloud import storage
    return storage.Client(project=PROJECT).bucket(BUCKET)


def _sign(path: str, minutes: int, method: str = "GET", content_type: str | None = None) -> str:
    """V4 signed link. Cloud Run credentials hold no private key, so the signature is made
    by the IAM signBlob API for the service account (it needs Token Creator on itself)."""
    creds = _credentials()
    if not creds.valid:
        creds.refresh(google.auth.transport.requests.Request())
    return _bucket().blob(path).generate_signed_url(
        version="v4", expiration=timedelta(minutes=minutes), method=method,
        content_type=content_type, service_account_email=_signer_email(),
        access_token=creds.token)


async def signed_upload_url(path: str, content_type: str, minutes: int = 60) -> str:
    """Short-lived link that lets a pipeline or a browser PUT one file at `path`; the upload
    must send the same Content-Type header."""
    return await asyncio.to_thread(_sign, path, minutes, "PUT", content_type)


def bucket():
    """The evidence bucket (app builds live under builds/)."""
    return _bucket()


@lru_cache(maxsize=1)
def _signer_email() -> str:
    configured = os.environ.get("TESTNINJA_SIGNER_EMAIL")
    if configured:
        return configured
    r = httpx.get("http://metadata.google.internal/computeMetadata/v1/instance/"
                  "service-accounts/default/email", headers={"Metadata-Flavor": "Google"},
                  timeout=5)
    return r.text.strip()


async def signed_url(path: str | None, minutes: int = 60) -> str | None:
    """Short-lived link to one evidence object; recordings are never public."""
    if not path:
        return None
    try:
        return await asyncio.to_thread(_sign, path, minutes)
    except Exception as err:  # evidence links must never break the results view
        log.warning("could not sign %s: %s", path, err)
        return None


# Pictures the app map shows again and again (its screens, while an exploration fills it in and
# the page asks every few seconds): a link is signed for two hours and reused for the first hour,
# so a map with sixty screens does not sign sixty links on every refresh.
_SIGNED: dict[str, tuple[float, str]] = {}


async def signed_urls(paths: list[str | None]) -> dict[str, str]:
    """Links for many pictures at once, from the cache where it can; path -> link."""
    import time
    now = time.monotonic()
    out: dict[str, str] = {}
    todo = []
    for p in dict.fromkeys(x for x in paths if x):
        hit = _SIGNED.get(p)
        if hit and hit[0] > now:
            out[p] = hit[1]
        else:
            todo.append(p)
    if todo:
        links = await asyncio.gather(*(signed_url(p, 120) for p in todo))
        for p, link in zip(todo, links):
            if link:
                out[p] = link
                _SIGNED[p] = (now + 3600, link)
        if len(_SIGNED) > 5000:
            for k in [k for k, (t, _) in _SIGNED.items() if t <= now]:
                _SIGNED.pop(k, None)
    return out
