"""Previews: where a commit is running, whether TestNinja may trust that address, and how the
browser gets past the preview's protection.

Every way TestNinja learns a preview ends up as a Candidate for one commit:

  pipeline      the TestNinja step in the team's pipeline reported it (POST /report/deployment)
  deployment    a GitHub deployment record on the commit: Vercel, Netlify, Render and others
                write one, and so does a workflow job with an environment and a url
  vercel        Vercel's API, when its Bitbucket build status links to the dashboard
  build_status  a link on a known host (vercel.app, netlify.app...) or on the team's own
                addresses, in a successful build status on the commit
  address_rule  the team's rule, such as https://pr-{pr}.preview.acme.com, once the commit's
                builds have passed (and its version page shows the commit, when one is set)
  comment,      a link in a pull request comment or the description. Only used when nothing
  description   else reports a preview, and trusted only on the team's own addresses: anyone
                who can comment could post a link to a copy of the app's sign-in page.

Trust decides where test passwords may be typed: on a trusted preview's own address, on each
test account's sign-in address, and on the team's own addresses (app_addresses), never
elsewhere. When a commit has several previews (a monorepo with an app and a Storybook), the one
on the earliest of the team's addresses wins, then the most reliable source.

When there is no preview yet, discover() says why in a short note for the pull request, with
the one thing to change.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
from dataclasses import dataclass, field
from typing import Annotated
from urllib.parse import urljoin, urlparse

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from . import db, vercel
from .forge_auth import ForgeContext, forge_context
from .secrets_box import seal, unseal

log = logging.getLogger("testninja.previews")
router = APIRouter()

# Hosts that give every customer a subdomain, and the product behind each.
KNOWN_HOSTS = {
    "vercel.app": "Vercel", "netlify.app": "Netlify", "onrender.com": "Render",
    "pages.dev": "Cloudflare Pages", "workers.dev": "Cloudflare Workers", "fly.dev": "Fly.io",
    "up.railway.app": "Railway", "amplifyapp.com": "AWS Amplify", "web.app": "Firebase Hosting",
    "firebaseapp.com": "Firebase Hosting", "herokuapp.com": "Heroku",
    "azurestaticapps.net": "Azure Static Web Apps", "azurewebsites.net": "Azure App Service",
    "ondigitalocean.app": "DigitalOcean", "surge.sh": "Surge", "deno.dev": "Deno Deploy",
    "koyeb.app": "Koyeb", "run.app": "Google Cloud Run",
}
# Pages about a build rather than the app itself: CI runs and hosting dashboards.
DASHBOARD_HOSTS = re.compile(
    r"(^|\.)(bitbucket\.org|github\.com|gitlab\.com|circleci\.com|travis-ci\.(com|org)|"
    r"buildkite\.com|vercel\.com|netlify\.com|render\.com|railway\.app|fly\.io|"
    r"cloudflare\.com|amazon\.com|aws\.amazon\.com|google\.com|azure\.com|"
    r"dev\.azure\.com|atlassian\.net|codemagic\.io|bitrise\.io|expo\.dev)$", re.IGNORECASE)
SOURCE_RANK = {"pipeline": 0, "deployment": 1, "vercel": 2, "build_status": 3,
               "address_rule": 4, "comment": 5, "description": 6}
URL = re.compile(r"https?://[^\s<>()\[\]\"'`|]+")
PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
TEMPLATE_KEYS = {"pr", "branch", "commit", "short", "repo"}
ACCESS_KINDS = {"vercel", "basic", "header"}
HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,100}$")
FORBIDDEN_HEADERS = {"host", "cookie", "content-length", "connection", "transfer-encoding"}
HOW_TO = ("Tell TestNinja where it runs under **Previews** in TestNinja settings: add the "
          "TestNinja step to the pipeline that deploys it, or an address rule. A preview link in "
          "the pull request description also works.")


# ---------------------------------------------------------------- addresses and patterns

def normalise_pattern(text: str | None) -> str | None:
    """The host part of an address pattern: "https://*.preview.acme.com/x" -> "*.preview.acme.com".
    None when it is not a usable pattern."""
    t = (text or "").strip().lower()
    if "://" in t:
        t = t.split("://", 1)[1]
    t = re.split(r"[/?#]", t, maxsplit=1)[0].rsplit("@", 1)[-1].split(":", 1)[0].strip(".")
    if not t or not re.fullmatch(r"[a-z0-9*.-]+", t) or "." not in t.replace("*", ""):
        return None
    if "**" in t or t.startswith("-") or t.endswith("-"):
        return None
    return t


def pattern_problem(pattern: str) -> str | None:
    """Why a pattern is too broad to trust, or None. On a shared host (vercel.app) the part
    before it must name something of the team's; elsewhere the fixed part after the last '*'
    must be a domain, not a bare top-level one."""
    if "*" not in pattern:
        return None
    for suffix in KNOWN_HOSTS:
        if pattern.endswith("." + suffix):
            if not pattern[: -len(suffix) - 1].replace("*", "").replace(".", ""):
                return (f"Anyone can publish a site on {suffix}, so `{pattern}` would trust "
                        f"strangers' sites too. Add your project's part of the name, such as "
                        f"`my-app-*.{suffix}` or `*-my-team.{suffix}`.")
            return None
    fixed = pattern[pattern.rfind("*") + 1:]
    if len([p for p in fixed.split(".") if p]) < 2:
        return f"`{pattern}` would match addresses anyone can own. Name your own domain."
    return None


def _pattern_regex(pattern: str) -> re.Pattern:
    return re.compile("^" + re.escape(pattern).replace(r"\*", "[a-z0-9.-]*") + "$")


def host_matches(host: str | None, pattern: str) -> bool:
    return bool(host) and bool(_pattern_regex(pattern).match(host.lower().rstrip(".")))


def first_match(host: str | None, patterns: list[str]) -> int | None:
    """Index of the first pattern the host matches, or None."""
    for i, p in enumerate(patterns):
        if host_matches(host, p):
            return i
    return None


def host_of(url: str | None) -> str | None:
    try:
        return (urlparse(url or "").hostname or "").lower() or None
    except ValueError:
        return None


def known_host(host: str | None) -> str | None:
    """The hosting product behind a shared-host address, such as "Netlify", or None."""
    if not host:
        return None
    for suffix, name in KNOWN_HOSTS.items():
        if host.endswith("." + suffix):
            return name
    return None


def is_dashboard(host: str | None) -> bool:
    return bool(host) and bool(DASHBOARD_HOSTS.search(host))


def clean_url(url: str) -> str | None:
    url = url.strip().rstrip(").,;:'\"")
    if not url.startswith(("https://", "http://")) or not host_of(url):
        return None
    return url


def links_in(text: str | None) -> list[str]:
    return [u for u in (clean_url(m) for m in URL.findall(text or "")) if u]


def branch_slug(branch: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (branch or "").lower()).strip("-")[:60]


def render_template(template: str, *, pr: int | None, branch: str | None, commit: str | None,
                    repo: str | None) -> str | None:
    """The address an address rule gives for one pull request, or None when the rule needs a
    value this commit does not have (a pull request number for a branch commit)."""
    values = {"pr": str(pr) if pr else None, "branch": branch_slug(branch) or None,
              "commit": commit or None, "short": (commit or "")[:7] or None,
              "repo": branch_slug((repo or "").split("/")[-1]) or None}
    missing = False

    def sub(m: re.Match) -> str:
        nonlocal missing
        v = values.get(m.group(1))
        if v is None:
            missing = True
            return ""
        return v
    out = PLACEHOLDER.sub(sub, template.strip())
    return None if missing else out


def template_problem(template: str) -> str | None:
    t = template.strip()
    if not t.startswith(("https://", "http://")):
        return "The address must start with https://"
    unknown = set(PLACEHOLDER.findall(t)) - TEMPLATE_KEYS
    if unknown:
        return (f"Unknown placeholder {{{min(unknown)}}}. Use {{pr}}, {{branch}}, "
                "{commit}, {short} or {repo}.")
    sample = render_template(t, pr=42, branch="feature/kan-1", commit="a" * 40, repo="ws/web")
    if not sample or not host_of(sample) or not normalise_pattern(host_of(sample)):
        return "That is not a valid address."
    return None


# ---------------------------------------------------------------- reading what was found

@dataclass
class Candidate:
    url: str
    source: str
    detail: str | None = None          # the build's name, the provider
    trusted: bool = True
    confirmed: bool = True             # known to run this commit

    @property
    def host(self) -> str | None:
        return host_of(self.url)


@dataclass
class Discovery:
    preview: Candidate | None = None
    others: list[Candidate] = field(default_factory=list)
    state: str | None = None           # None (found), waiting, failed
    note: str | None = None            # Markdown for the pull request
    blocked: str | None = None         # a setup problem that stops testing (connect Vercel)
    found: list[Candidate] = field(default_factory=list)


def status_name(st: dict) -> str:
    return (st.get("name") or st.get("key") or "A build").strip()[:80]


def choose(candidates: list[Candidate], patterns: list[str]) -> list[Candidate]:
    """Candidates in the order TestNinja prefers them, duplicates removed."""
    seen, unique = set(), []
    for c in candidates:
        key = c.url.rstrip("/")
        if key not in seen:
            seen.add(key)
            unique.append(c)

    def rank(item: tuple[int, Candidate]) -> tuple:
        i, c = item
        own = first_match(c.host, patterns)
        return (0 if c.trusted else 1, own if own is not None else len(patterns),
                SOURCE_RANK.get(c.source, 9), i)
    return [c for _, c in sorted(enumerate(unique), key=rank)]


def _names(items: list[str]) -> str:
    items = list(dict.fromkeys(items))
    shown = [f"**{n}**" for n in items[:3]]
    if len(items) > 3:
        shown.append(f"{len(items) - 3} more")
    return shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]


def read_statuses(statuses: list[dict], patterns: list[str]) -> dict:
    """Sort a commit's build statuses: previews they link, builds still running or failed, and
    links TestNinja did not use (on unknown domains)."""
    out = {"candidates": [], "building": [], "failed": [], "passed": [], "unknown_links": []}
    for st in statuses:
        state = (st.get("state") or "").upper()
        name = status_name(st)
        if state in ("INPROGRESS", "IN_PROGRESS", "PENDING"):
            out["building"].append(name)
            continue
        if state in ("FAILED", "STOPPED", "ERROR", "FAILURE"):
            out["failed"].append(name)
            continue
        if state not in ("SUCCESSFUL", "SUCCESS", ""):
            continue
        out["passed"].append(name)
        for url in [u for u in [clean_url(st.get("url") or "")] if u] + links_in(
                st.get("description")):
            host = host_of(url)
            if vercel.deployment_ref(url):
                continue                       # Vercel's dashboard: asked separately
            provider = known_host(host)
            if first_match(host, patterns) is not None or provider:
                out["candidates"].append(Candidate(url, "build_status", provider or name))
            elif not is_dashboard(host):
                out["unknown_links"].append((name, url))
    return out


def suggest_pattern(host: str) -> str:
    """A pattern a team could add for an address on their own domain."""
    parts = host.split(".")
    return "*." + ".".join(parts[1:]) if len(parts) > 2 else host


def compose_note(found: Discovery, *, commit: str, sts: dict, reported_failed: list[str],
                 reported_building: list[str], waiting_on: str | None,
                 unknown_comment_links: list[str], patterns: list[str]) -> None:
    """Fill in state and note: what TestNinja found on the commit and what to change."""
    short = f"`{commit[:7]}`"
    if found.preview:
        notes = []
        p = found.preview
        if not p.trusted and first_match(p.host, patterns) is None:
            notes.append(f"This preview link came from the pull request "
                         f"{'description' if p.source == 'description' else 'comments'}, so "
                         f"TestNinja will not type a test password on `{p.host}` unless you add "
                         "it to your app's addresses under **Previews** in TestNinja settings.")
        if not p.confirmed:
            notes.append(f"Nothing reported a build of commit {short}, so TestNinja could not "
                         f"check that `{p.url}` runs it. Add a version page to the address rule "
                         "to check.")
        if found.others:
            others = ", ".join(f"`{o.url}`" for o in found.others[:3])
            notes.append(f"Also found {others}. To test another one, list its address first "
                         "under **Previews** in TestNinja settings.")
        found.note = " ".join(notes) or None
        return
    building = sts["building"] + reported_building
    failed = sts["failed"] + reported_failed
    if waiting_on:
        found.state, found.note = "waiting", waiting_on
    elif building:
        found.state = "waiting"
        found.note = f"Waiting for {_names(building)} to finish on commit {short}."
    elif failed and not sts["passed"]:
        found.state = "failed"
        found.note = (f"{_names(failed)} failed on commit {short}, so there is no preview to "
                      "test. TestNinja tests the next commit once its build succeeds.")
    elif sts["unknown_links"] or unknown_comment_links:
        name, url = sts["unknown_links"][0] if sts["unknown_links"] else (
            "A comment", unknown_comment_links[0])
        host = host_of(url) or url
        found.state = "waiting"
        found.note = (f"{'**' + name + '**' if name != 'A comment' else name} links to `{url}`, "
                      f"which is not one of your app's addresses, so TestNinja did not use it. "
                      f"If it is your preview, add `{suggest_pattern(host)}` under **Previews** "
                      "in TestNinja settings.")
    elif sts["passed"]:
        found.state = "waiting"
        found.note = (f"{_names(sts['passed'])} passed on commit {short} but did not say where "
                      f"the preview is. {HOW_TO}")
    else:
        found.state = "waiting"
        found.note = f"Nothing has reported a preview of commit {short} yet. {HOW_TO}"


# ---------------------------------------------------------------- network checks

async def public_address(url: str) -> bool:
    """Whether a URL points at the public internet. Requests the backend makes to addresses
    from settings must never reach Google's metadata server or private networks."""
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        return False
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM)
    except OSError:
        return False
    try:
        return bool(infos) and all(ipaddress.ip_address(i[4][0]).is_global for i in infos)
    except ValueError:
        return False


async def fetch(url: str, headers: dict | None = None, *, limit: int = 65536,
                timeout: float = 8.0) -> dict:
    """GET a public address, following up to three redirects that stay public.
    Returns {status, headers, body, url} or {error}."""
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as http:
        for _ in range(4):
            if not await public_address(url):
                return {"error": "not a public address", "url": url}
            try:
                async with http.stream("GET", url, headers={
                        "User-Agent": "TestNinja (+preview check)", **(headers or {})}) as r:
                    body = b""
                    async for chunk in r.aiter_bytes():
                        body += chunk
                        if len(body) >= limit:
                            break
                    location = r.headers.get("location")
                    if r.status_code in (301, 302, 303, 307, 308) and location:
                        nxt = urljoin(url, location)
                        same = host_of(nxt) == host_of(url)
                        if not same:   # an access gate on another host: report it, do not follow
                            return {"status": r.status_code, "headers": dict(r.headers),
                                    "body": "", "url": url, "location": nxt}
                        url = nxt
                        continue
                    return {"status": r.status_code, "headers": dict(r.headers),
                            "body": body.decode("utf-8", "replace"), "url": url}
            except httpx.HTTPError as err:
                return {"error": type(err).__name__, "url": url}
    return {"error": "too many redirects", "url": url}


def describe_response(res: dict) -> tuple[bool, str | None]:
    """(reachable, problem) for one preview check. The same wording appears in the runner."""
    if res.get("error"):
        if res["error"] == "not a public address":
            return False, "The address is not on the public internet."
        return False, f"The address did not answer ({res['error']})."
    status = res.get("status") or 0
    headers = {k.lower(): v for k, v in (res.get("headers") or {}).items()}
    body = (res.get("body") or "").lower()
    location = res.get("location") or ""
    if "vercel.com/sso-api" in location or (status == 401 and (
            "vercel" in headers.get("server", "").lower() or "vercel" in body)):
        return False, ("Vercel asks for a login before the preview loads (Vercel "
                       "Authentication). Add a Vercel protection bypass secret for this address "
                       "under **Preview access** in TestNinja settings.")
    if "cloudflareaccess.com" in location:
        return False, ("Cloudflare Access asks for a login before the preview loads. Add a "
                       "service token (CF-Access-Client-Id and CF-Access-Client-Secret headers) "
                       "under **Preview access** in TestNinja settings.")
    if status == 401 and "basic" in headers.get("www-authenticate", "").lower():
        return False, ("The preview asks for a username and password. Add them under "
                       "**Preview access** in TestNinja settings.")
    if status in (401, 403):
        return False, (f"The preview refused access (HTTP {status}). If it is protected by a "
                       "password or header, add it under **Preview access** in TestNinja "
                       "settings; if it only allows certain IP addresses, allow TestNinja's.")
    if location:
        return True, None
    if status >= 500 or status == 404:
        return False, f"The preview answered HTTP {status}."
    return True, None


def access_headers_from(rows: list[dict], url: str) -> dict:
    """Headers that get past the preview's protection, from the access entries saved for its
    address. Sent by the browser to that address only."""
    host = host_of(url)
    headers: dict[str, str] = {}
    for row in rows:
        if not host_matches(host, row["addresses"]):
            continue
        secret = row["secret"]
        if row["kind"] == "vercel":
            headers["x-vercel-protection-bypass"] = secret
            headers["x-vercel-set-bypass-cookie"] = "true"
        elif row["kind"] == "basic":
            token = base64.b64encode(f"{row['name'] or ''}:{secret}".encode()).decode()
            headers["Authorization"] = f"Basic {token}"
        elif row["kind"] == "header" and row.get("name"):
            headers[row["name"]] = secret
    return headers


# ---------------------------------------------------------------- settings in the database

async def app_addresses(conn, jira_installation: str | None) -> list[str]:
    if not jira_installation:
        return []
    row = await (await conn.execute(
        "select app_addresses from installations where installation_id = %s",
        (jira_installation,))).fetchone()
    return list(row[0] or []) if row else []


async def address_rules(conn, jira_installation: str | None) -> list[dict]:
    if not jira_installation:
        return []
    cur = await conn.execute(
        """select id, repository, template, version_path, created_at from address_rules
           where jira_installation = %s order by created_at""", (jira_installation,))
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r)) for r in await cur.fetchall()]


async def access_rows(conn, jira_installation: str | None) -> list[dict]:
    if not jira_installation:
        return []
    rows = await (await conn.execute(
        """select id, addresses, kind, name, secret_ciphertext from preview_access
           where jira_installation = %s order by created_at""", (jira_installation,))).fetchall()
    out = []
    for i, addresses, kind, name, sealed in rows:
        try:
            out.append({"id": str(i), "addresses": addresses, "kind": kind, "name": name,
                        "secret": unseal(jira_installation, sealed)})
        except RuntimeError:
            log.warning("preview access %s could not be decrypted", i)
    return out


async def access_headers(conn, jira_installation: str | None, url: str) -> dict:
    return access_headers_from(await access_rows(conn, jira_installation), url)


def _repo_matches(rule_repo: str | None, repo_full_name: str | None) -> bool:
    return not rule_repo or (rule_repo or "").lower() == (repo_full_name or "").lower()


async def reported(conn, *, jira: str, host: str, repo_uuid: str | None,
                   repo_full_name: str | None, commit: str) -> list[dict]:
    """What the TestNinja step reported for this commit, newest first."""
    cur = await conn.execute(
        """select url, state, environment, source_detail, trusted from deployments
           where jira_installation = %s and host = %s and source = 'pipeline'
             and (repo_uuid = %s or repo_full_name = lower(%s))
             and (%s like commit_sha || '%%' or commit_sha like %s || '%%')
             and superseded_at is null
           order by reported_at desc""",
        (jira, host, repo_uuid, repo_full_name or "", commit, commit[:40]))
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r)) for r in await cur.fetchall()]


async def remember(conn, *, jira: str, host: str, repo_uuid: str | None,
                   repo_full_name: str | None, commit: str, candidates: list[Candidate],
                   pull_request: int | None, branch: str | None) -> None:
    """Keep what discovery found, so the record of what runs where is complete."""
    for c in candidates:
        if c.source == "pipeline":
            continue
        await conn.execute(
            """insert into deployments (jira_installation, host, repo_uuid, repo_full_name,
                                        commit_sha, url, source, source_detail, trusted,
                                        pull_request, branch)
               values (%s, %s, %s, lower(%s), %s, %s, %s, %s, %s, %s, %s)
               on conflict (jira_installation, host, coalesce(repo_uuid, repo_full_name),
                            commit_sha, coalesce(url, ''), source)
               do update set reported_at = now(), trusted = excluded.trusted""",
            (jira, host, repo_uuid, repo_full_name, commit, c.url, c.source, c.detail,
             c.trusted, pull_request, branch))


# ---------------------------------------------------------------- discovery

async def discover(conn, *, jira: str | None, host: str, repo_uuid: str | None,
                   repo_full_name: str | None, commit: str, pr_number: int | None,
                   branch: str | None, statuses: list[dict], comments: list[str] | None = None,
                   description: str | None = None, check_versions: bool = True,
                   deployments: list[dict] | None = None) -> Discovery:
    """Where this commit is running, from every source, best first; or why there is none."""
    found = Discovery()
    patterns = await app_addresses(conn, jira)
    candidates: list[Candidate] = []

    # 1. The TestNinja step: the pipeline said exactly where it deployed this commit.
    rep = await reported(conn, jira=jira, host=host, repo_uuid=repo_uuid,
                         repo_full_name=repo_full_name, commit=commit) if jira else []
    for r in rep:
        if r["state"] == "ready" and r["url"]:
            label = f"the TestNinja step ({r['environment']})" if r["environment"] \
                else "the TestNinja step"
            candidates.append(Candidate(r["url"], "pipeline", label))
    reported_failed = [r["source_detail"] or "The deploy step" for r in rep
                       if r["state"] == "failed"]
    reported_building = [r["source_detail"] or "The deploy step" for r in rep
                         if r["state"] == "building"]

    # 2. GitHub deployment records: where Vercel, Netlify, Render or the team's own workflow
    # deployed this commit. Only people and apps that can write to the repository create them.
    # "inactive" counts too: GitHub marks a deployment inactive when another one succeeds in the
    # same environment, and Vercel puts every branch in one "Preview" environment, so the
    # commit's own deployment goes inactive as soon as any other branch deploys.
    newest: set[str] = set()
    for d in deployments or []:              # newest first: one per environment
        name = d.get("environment") or "A deployment"
        if name in newest:
            continue
        newest.add(name)
        url = clean_url(d.get("url") or "")
        if d.get("state") in ("success", "inactive") and url \
                and not is_dashboard(host_of(url)) and not vercel.deployment_ref(url):
            by = d.get("by")
            candidates.append(Candidate(url, "deployment", f"{by} ({name})" if by else name))
        elif d.get("state") in ("pending", "queued", "in_progress"):
            reported_building.append(name)
        elif d.get("state") in ("failure", "error"):
            reported_failed.append(name)

    # 3. Build statuses on the commit: links on known hosts or the team's own addresses.
    sts = read_statuses(statuses, patterns)
    candidates += sts["candidates"]

    # 4. Vercel on Bitbucket links its dashboard: ask Vercel for the deployment's address.
    waiting_on = None
    if not candidates and jira:
        url, problem = await vercel.find_preview(conn, jira, statuses)
        if url:
            candidates.append(Candidate(url, "vercel", "Vercel"))
        elif problem:
            found.blocked = problem
        elif vercel.builds(statuses) and not sts["building"]:
            waiting_on = f"Waiting for Vercel to finish deploying commit `{commit[:7]}`."

    # 5. Address rules, once the commit's builds are done (and its version page shows it).
    if not candidates and not found.blocked and not waiting_on:
        for rule in await address_rules(conn, jira):
            if not _repo_matches(rule["repository"], repo_full_name):
                continue
            url = render_template(rule["template"], pr=pr_number, branch=branch, commit=commit,
                                  repo=repo_full_name)
            if not url:
                continue
            if sts["building"] or reported_building:
                break                          # the note says which builds are running
            if sts["failed"] and not sts["passed"]:
                break
            if rule["version_path"]:
                if not check_versions:
                    candidates.append(Candidate(url, "address_rule", "your address rule"))
                    break
                version_url = urljoin(url.rstrip("/") + "/", rule["version_path"].lstrip("/"))
                res = await fetch(version_url, await access_headers(conn, jira, version_url))
                if res.get("status") == 200 and commit[:7].lower() in res["body"].lower():
                    candidates.append(Candidate(url, "address_rule", "your address rule"))
                else:
                    waiting_on = (f"Waiting for `{version_url}` to show commit "
                                  f"`{commit[:7]}`. TestNinja checks again every few minutes.")
                break
            candidates.append(Candidate(url, "address_rule", "your address rule",
                                        confirmed=bool(statuses or rep)))
            break

    # 6. Links in comments and the description, only when nothing else reports a preview.
    # Not when Vercel builds the commit: its comment links the branch's address, which moves
    # to each new build, so an older build could be tested as this commit.
    unknown_comment_links: list[str] = []
    if not candidates and not found.blocked and not waiting_on and not vercel.builds(statuses):
        # Vercel's own bot comment ("[vc]: ...") links the branch's address even when Vercel
        # skipped or cancelled this commit's build: Vercel previews come from its statuses.
        texts = [(t, "comment") for t in reversed(comments or [])
                 if not (t or "").lstrip().startswith("[vc]:")] + \
                [(description or "", "description")]
        for text, source in texts:
            for url in links_in(text):
                h = host_of(url)
                own = first_match(h, patterns) is not None
                if own or (known_host(h) and not is_dashboard(h)):
                    candidates.append(Candidate(url, source, known_host(h), trusted=own))
                elif not is_dashboard(h):
                    unknown_comment_links.append(url)

    ordered = choose(candidates, patterns)
    found.found = ordered
    if ordered:
        found.preview, found.others = ordered[0], ordered[1:]
    compose_note(found, commit=commit, sts=sts, reported_failed=reported_failed,
                 reported_building=reported_building, waiting_on=waiting_on,
                 unknown_comment_links=unknown_comment_links, patterns=patterns)
    return found


async def resync_waiting(jira_installation: str, limit: int = 20) -> None:
    """Look again for previews of open pull requests that are still waiting for one: after a
    settings change, and every few minutes for version pages that had not updated yet."""
    from .pullrequests import in_background, sync
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select id from pull_requests where jira_installation = %s and state = 'open'
                 and preview_url is null and updated_at > now() - interval '3 days'
               order by updated_at desc limit %s""", (jira_installation, limit))).fetchall()
    for (pr_id,) in rows:
        in_background(sync(str(pr_id)))


# ---------------------------------------------------------------- the TestNinja step

def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class DeploymentReport(BaseModel):
    url: str | None = Field(default=None, max_length=500)
    commit: str = Field(min_length=7, max_length=64)
    repository: str = Field(min_length=3, max_length=200)    # "workspace/repo"
    repositoryUuid: str | None = Field(default=None, max_length=64)
    workspaceUuid: str | None = Field(default=None, max_length=64)
    host: str = Field(default="bitbucket", pattern="^(bitbucket|github)$")
    environment: str | None = Field(default=None, max_length=60)
    status: str = Field(default="ready", pattern="^(ready|failed|building)$")
    pullRequest: int | None = None
    branch: str | None = Field(default=None, max_length=250)
    buildUrl: str | None = Field(default=None, max_length=500)
    name: str | None = Field(default=None, max_length=80)


async def _tenant_for_key(conn, authorization: str) -> str:
    scheme, _, key = authorization.partition(" ")
    if scheme.lower() != "bearer" or not key.strip():
        raise HTTPException(401, {"error": "Send the TestNinja key as 'Authorization: Bearer "
                                           "<key>'. Create one under Previews in TestNinja "
                                           "settings."})
    row = await (await conn.execute(
        "update report_keys set last_used_at = now() where key_hash = %s "
        "returning jira_installation", (_hash(key.strip()),))).fetchone()
    if not row:
        raise HTTPException(401, {"error": "TestNinja does not recognise this key. It may have "
                                           "been replaced; copy the current one from TestNinja "
                                           "settings."})
    return row[0]


async def _check_repository(conn, jira: str, body: DeploymentReport) -> None:
    """The repository must belong to a Bitbucket workspace or GitHub account connected to this
    Jira site (or already have pull requests here)."""
    owner = body.repository.split("/")[0].lower()
    if body.host == "github":
        ok = await (await conn.execute(
            """select 1 from github_installations where linked_jira_installation = %s
                 and lower(account_login) = %s and removed_at is null limit 1""",
            (jira, owner))).fetchone()
    else:
        ok = await (await conn.execute(
            """select 1 from installations where product = 'bitbucket'
                 and linked_jira_installation = %s
                 and (lower(workspace_slug) = %s or workspace_uuid = %s) limit 1""",
            (jira, owner, body.workspaceUuid or ""))).fetchone()
    if not ok:
        ok = await (await conn.execute(
            """select 1 from pull_requests where jira_installation = %s
                 and (repo_uuid = %s or lower(repo_full_name) = %s) limit 1""",
            (jira, body.repositoryUuid or "", body.repository.lower()))).fetchone()
    if not ok:
        where = ("a GitHub account" if body.host == "github" else "a Bitbucket workspace")
        raise HTTPException(400, {"error": f"{body.repository} is not in {where} connected to "
                                           "this TestNinja site. Connect it in TestNinja "
                                           "settings first."})


@router.post("/report/deployment")
async def report_deployment(body: DeploymentReport,
                            authorization: Annotated[str, Header()] = "") -> dict:
    """The TestNinja step: a pipeline says where it deployed a commit (or that it failed)."""
    url = clean_url(body.url or "") if body.url else None
    if body.status == "ready" and not url:
        raise HTTPException(400, {"error": "Send the address the commit was deployed to, "
                                           "starting with https://"})
    commit = body.commit.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{7,64}", commit):
        raise HTTPException(400, {"error": "commit must be the commit's hash"})
    from .pullrequests import in_background, sync
    async with db.pool.connection() as conn:
        jira = await _tenant_for_key(conn, authorization)
        await _check_repository(conn, jira, body)
        repo_uuid = (body.repositoryUuid or "").strip() or None
        detail = body.name or (f"{body.environment} deploy" if body.environment else None)
        async with conn.transaction():
            if url and body.status == "ready":
                # The address now runs this commit, not whatever was reported there before.
                await conn.execute(
                    """update deployments set superseded_at = now()
                       where jira_installation = %s and url = %s and superseded_at is null
                         and not (%s like commit_sha || '%%' or commit_sha like %s || '%%')""",
                    (jira, url, commit, commit))
                await conn.execute(
                    """update pull_requests set preview_url = null, preview_source = null
                       where jira_installation = %s and state = 'open' and preview_url = %s
                         and not (head_commit like %s || '%%'
                                  or (length(head_commit) >= 7
                                      and %s like head_commit || '%%'))
                         and not exists (select 1 from runs r where r.pull_request_id =
                                         pull_requests.id and r.commit_sha = pull_requests.head_commit)""",
                    (jira, url, commit, commit))
            await conn.execute(
                """insert into deployments (jira_installation, host, repo_uuid, repo_full_name,
                                            commit_sha, url, environment, source, source_detail,
                                            state, pull_request, branch)
                   values (%s, %s, %s, lower(%s), %s, %s, %s, 'pipeline', %s, %s, %s, %s)
                   on conflict (jira_installation, host, coalesce(repo_uuid, repo_full_name),
                                commit_sha, coalesce(url, ''), source)
                   do update set state = excluded.state, environment = excluded.environment,
                                 source_detail = excluded.source_detail, reported_at = now(),
                                 superseded_at = null""",
                (jira, body.host, repo_uuid, body.repository, commit, url, body.environment,
                 detail, body.status, body.pullRequest, body.branch))
        rows = await (await conn.execute(
            """select id, pr_number from pull_requests
               where jira_installation = %s and host = %s and state = 'open'
                 and (repo_uuid = %s or lower(repo_full_name) = lower(%s))
                 and (head_commit like %s || '%%'
                      or (length(head_commit) >= 7 and %s like head_commit || '%%'))""",
            (jira, body.host, repo_uuid, body.repository, commit, commit))).fetchall()
    for pr_id, _ in rows:
        in_background(sync(str(pr_id)))
    numbers = [n for _, n in rows]
    short = commit[:7]
    if body.status != "ready":
        message = f"TestNinja noted that commit {short} is {body.status}."
    elif numbers:
        message = (f"TestNinja will test commit {short} at {url} for pull request"
                   f"{'s' if len(numbers) > 1 else ''} " + ", ".join(f"#{n}" for n in numbers)
                   + ".")
    else:
        message = (f"TestNinja recorded {url} for commit {short}. No open pull request has "
                   "this commit yet; TestNinja uses the address when one does.")
    return {"ok": True, "pullRequests": numbers, "message": message}


# ---------------------------------------------------------------- settings page routes

def public_url() -> str:
    from .launcher import backend_url
    return os.environ.get("TESTNINJA_PUBLIC_URL", backend_url()).rstrip("/")


async def settings_view(installation_id: str) -> dict:
    async with db.pool.connection() as conn:
        addresses = await app_addresses(conn, installation_id)
        rules = await address_rules(conn, installation_id)
        access = await (await conn.execute(
            """select id, addresses, kind, name, created_at from preview_access
               where jira_installation = %s order by created_at""",
            (installation_id,))).fetchall()
        key = await (await conn.execute(
            """select hint, created_at, last_used_at from report_keys
               where jira_installation = %s""", (installation_id,))).fetchone()
        repos = await (await conn.execute(
            """select distinct repo_full_name from pull_requests
               where jira_installation = %s and repo_full_name is not null
               order by repo_full_name limit 100""", (installation_id,))).fetchall()
    return {
        "addresses": addresses,
        "rules": [{"id": str(r["id"]), "repository": r["repository"], "template": r["template"],
                   "versionPath": r["version_path"]} for r in rules],
        "access": [{"id": str(i), "addresses": a, "kind": k, "name": n,
                    "createdAt": c.isoformat()} for i, a, k, n, c in access],
        "key": {"hint": key[0], "createdAt": key[1].isoformat(),
                "lastUsedAt": key[2].isoformat() if key[2] else None} if key else None,
        "reportUrl": f"{public_url()}/report/deployment",
        "repositories": [r[0] for r in repos],
    }


def _settings_only(ctx: ForgeContext) -> None:
    from .accounts import require_settings
    require_settings(ctx)


@router.post("/forge/settings/previews/get")
async def previews_get(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .runs import upsert_installation
    await upsert_installation(ctx)
    return await settings_view(ctx.installation_id)


class Addresses(BaseModel):
    addresses: list[str] = Field(default_factory=list, max_length=30)


@router.post("/forge/settings/previews/addresses")
async def previews_addresses(body: Addresses,
                             ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    _settings_only(ctx)
    clean: list[str] = []
    for raw in body.addresses:
        if not raw.strip():
            continue
        p = normalise_pattern(raw)
        if not p:
            raise HTTPException(400, {"error": f"`{raw.strip()[:80]}` is not an address. Use a "
                                               "host such as staging.acme.com or "
                                               "*.preview.acme.com."})
        problem = pattern_problem(p)
        if problem:
            raise HTTPException(400, {"error": problem})
        if p not in clean:
            clean.append(p)
    from .runs import upsert_installation
    await upsert_installation(ctx)
    async with db.pool.connection() as conn:
        await conn.execute("update installations set app_addresses = %s::jsonb "
                           "where installation_id = %s", (json.dumps(clean), ctx.installation_id))
    await resync_waiting(ctx.installation_id)
    return await settings_view(ctx.installation_id)


class Rule(BaseModel):
    id: str | None = None
    repository: str | None = Field(default=None, max_length=200)
    template: str = Field(min_length=8, max_length=300)
    versionPath: str | None = Field(default=None, max_length=200)


@router.post("/forge/settings/previews/rules/save")
async def rules_save(body: Rule, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    _settings_only(ctx)
    problem = template_problem(body.template)
    if problem:
        raise HTTPException(400, {"error": problem})
    version = (body.versionPath or "").strip() or None
    if version and (not version.startswith("/") or "://" in version):
        raise HTTPException(400, {"error": "The version page is a path on the preview, such as "
                                           "/version.json"})
    repo = (body.repository or "").strip().lower() or None
    async with db.pool.connection() as conn:
        if body.id:
            cur = await conn.execute(
                """update address_rules set repository = %s, template = %s, version_path = %s
                   where id = %s and jira_installation = %s returning id""",
                (repo, body.template.strip(), version, body.id, ctx.installation_id))
            if not await cur.fetchone():
                raise HTTPException(404, {"error": "Rule not found"})
        else:
            await conn.execute(
                """insert into address_rules (jira_installation, repository, template,
                                              version_path, created_by)
                   values (%s, %s, %s, %s, %s)""",
                (ctx.installation_id, repo, body.template.strip(), version, ctx.account_id))
    await resync_waiting(ctx.installation_id)
    return await settings_view(ctx.installation_id)


class Ref(BaseModel):
    id: str


@router.post("/forge/settings/previews/rules/delete")
async def rules_delete(body: Ref, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    _settings_only(ctx)
    async with db.pool.connection() as conn:
        await conn.execute("delete from address_rules where id = %s and jira_installation = %s",
                           (body.id, ctx.installation_id))
    return await settings_view(ctx.installation_id)


class Access(BaseModel):
    addresses: str = Field(min_length=3, max_length=200)
    kind: str = Field(pattern="^(vercel|basic|header)$")
    name: str | None = Field(default=None, max_length=200)
    secret: str = Field(min_length=1, max_length=2000)


@router.post("/forge/settings/previews/access/save")
async def access_save(body: Access, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    _settings_only(ctx)
    pattern = normalise_pattern(body.addresses)
    if not pattern:
        raise HTTPException(400, {"error": "Say which addresses this is for, such as "
                                           "*.preview.acme.com or my-app-*.vercel.app"})
    name = (body.name or "").strip() or None
    if body.kind == "header" and (not name or not HEADER_NAME.match(name)
                                  or name.lower() in FORBIDDEN_HEADERS):
        raise HTTPException(400, {"error": "Give the header's name, such as "
                                           "CF-Access-Client-Secret"})
    if body.kind == "basic" and not name:
        raise HTTPException(400, {"error": "Give the username"})
    if body.kind == "vercel":
        name = None
    from .runs import upsert_installation
    await upsert_installation(ctx)
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into preview_access (jira_installation, addresses, kind, name,
                                           secret_ciphertext, created_by)
               values (%s, %s, %s, %s, %s, %s)""",
            (ctx.installation_id, pattern, body.kind, name,
             seal(ctx.installation_id, body.secret.strip()), ctx.account_id))
    return await settings_view(ctx.installation_id)


@router.post("/forge/settings/previews/access/delete")
async def access_delete(body: Ref, ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    _settings_only(ctx)
    async with db.pool.connection() as conn:
        await conn.execute("delete from preview_access where id = %s and jira_installation = %s",
                           (body.id, ctx.installation_id))
    return await settings_view(ctx.installation_id)


@router.post("/forge/settings/previews/key")
async def key_create(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Create the site's key for the TestNinja step, replacing any earlier one. The key is
    shown once; only its hash is stored."""
    _settings_only(ctx)
    from .runs import upsert_installation
    await upsert_installation(ctx)
    key = "tnk_" + secrets.token_urlsafe(30)
    async with db.pool.connection() as conn:
        await conn.execute(
            """insert into report_keys (jira_installation, key_hash, hint, created_by)
               values (%s, %s, %s, %s)
               on conflict (jira_installation) do update set key_hash = excluded.key_hash,
                 hint = excluded.hint, created_by = excluded.created_by, created_at = now(),
                 last_used_at = null""",
            (ctx.installation_id, _hash(key), key[-4:], ctx.account_id))
    return {**await settings_view(ctx.installation_id), "newKey": key}


@router.post("/forge/settings/previews/check")
async def previews_check(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """"Check my setup": for the most recent open pull requests, where TestNinja would test
    each one and whether the browser can get in. Changes nothing."""
    from .pullrequests import host_for
    out = []
    async with db.pool.connection() as conn:
        cur = await conn.execute(
            """select * from pull_requests where jira_installation = %s and state = 'open'
               order by updated_at desc limit 5""", (ctx.installation_id,))
        cols = [c.name for c in cur.description]
        prs = [dict(zip(cols, r)) for r in await cur.fetchall()]
        for pr in prs:
            item = {"repo": pr["repo_full_name"], "number": pr["pr_number"], "title": pr["title"],
                    "commit": pr["head_commit"], "preview": None, "source": None, "note": None,
                    "reachable": None, "problem": None}
            try:
                host = await host_for(conn, pr)
                found = await discover(
                    conn, jira=ctx.installation_id, host=pr["host"], repo_uuid=pr["repo_uuid"],
                    repo_full_name=pr["repo_full_name"], commit=pr["head_commit"],
                    pr_number=pr["pr_number"], branch=pr["source_branch"],
                    statuses=await host.statuses(pr, pr["head_commit"]),
                    deployments=await host.deployments(pr, pr["head_commit"]),
                    comments=await host.comment_texts(pr))
            except Exception as err:  # noqa: BLE001  (one pull request must not hide the rest)
                log.warning("setup check failed for %s: %s", pr["id"], err)
                item["note"] = ("TestNinja could not read this pull request from "
                                f"{'GitHub' if pr['host'] == 'github' else 'Bitbucket'}.")
                out.append(item)
                continue
            item["note"] = found.blocked or found.note
            if found.preview:
                item.update(preview=found.preview.url, source=found.preview.source)
                res = await fetch(found.preview.url,
                                  await access_headers(conn, ctx.installation_id,
                                                       found.preview.url))
                item["reachable"], item["problem"] = describe_response(res)
            out.append(item)
    return {"pullRequests": out}
