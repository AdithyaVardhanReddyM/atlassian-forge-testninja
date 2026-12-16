"""App builds: what a mobile run installs on its phones.

A build reaches TestNinja three ways:
- The TestNinja step in a pipeline: POST /report/build with the site's key asks for an upload
  link, the step PUTs the file to Cloud Storage, then POST /report/build/{id}/complete. Builds
  carry the repository and commit, so a pull request's head commit finds its build.
- An upload in Jira: the panel asks for a link the same way and uploads from the browser.
- A download link someone pastes (a GitHub release asset, an Expo build page's file).

Android builds are .apk files; iOS builds are simulator builds, a .app folder in a .zip (an .ipa
only runs on real iPhones). TestNinja reads the package name or bundle id, the version and the
name from the file itself, and turns away a build a simulator cannot run with a plain reason.
"""

from __future__ import annotations

import asyncio
import logging
import plistlib
import re
import struct
import zipfile
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from . import db, launcher
from .forge_auth import ForgeContext, forge_context

log = logging.getLogger("testninja.builds")
router = APIRouter()

PLATFORMS = ("android", "ios")
PLATFORM_NAME = {"android": "Android", "ios": "iOS"}
MAX_BYTES = 800 * 1024 * 1024
CONTENT_TYPE = {"android": "application/vnd.android.package-archive", "ios": "application/zip"}
DEVICE_MODELS = {
    "android": ["phone", "tablet", "foldable"],
    "ios": ["iphone", "iphone-se", "iphone-17e", "iphone-16-pro-max", "ipad", "ipad-pro-13"],
}
OS_VERSIONS = {"android": ["14", "15", "16", "17"], "ios": ["17", "18", "26", "27"]}
DEFAULT_SETTINGS = {
    "devices": {"android": {"model": "phone", "os": "15"},
                "ios": {"model": "iphone", "os": "26"}},
    # A pull request whose head commit has an app build is tested on the phones by itself.
    "autoTest": True,
}


# ---------------------------------------------------------------- reading a build file

def platform_for(file_name: str | None, given: str | None = None) -> str | None:
    """android or ios from what the caller said, else from the file name."""
    if given in PLATFORMS:
        return given
    name = (file_name or "").lower()
    if name.endswith((".apk", ".apks", ".aab")):
        return "android"
    if name.endswith((".app.zip", ".zip", ".tar.gz", ".ipa")) and "android" not in name:
        return "ios"
    return None


def file_problem(platform: str, file_name: str | None) -> str | None:
    """Why this kind of file cannot run on a cloud device, or None."""
    name = (file_name or "").lower()
    if name.endswith(".aab"):
        return ("An .aab is for Google Play and cannot be installed on a device. Build an .apk "
                "instead (`./gradlew assembleDebug`, or `bundletool build-apks --mode universal`).")
    if name.endswith(".ipa"):
        return ("An .ipa only runs on real iPhones. Build for the simulator and zip the .app "
                "folder: `xcodebuild -sdk iphonesimulator ...`, then "
                "`ditto -c -k --keepParent MyApp.app MyApp.app.zip`.")
    if platform == "android" and name and not name.endswith((".apk", ".apks")):
        return "Android builds must be .apk files."
    if platform == "ios" and name and not name.endswith((".zip", ".tar.gz")):
        return "iOS builds must be a simulator .app folder in a .zip."
    return None


def apk_manifest(data: bytes) -> dict:
    """Package name and version from an APK's binary AndroidManifest.xml."""
    out: dict = {}
    strings: list[str] = []
    pos = 8                                   # inside the XML chunk, after its header
    while pos + 8 <= len(data):
        ctype, hsize, csize = struct.unpack_from("<HHI", data, pos)
        if csize < 8:
            break
        if ctype == 0x0001:                   # string pool
            count, _styles, flags, start, _ = struct.unpack_from("<IIIII", data, pos + 8)
            utf8 = bool(flags & 0x100)
            offsets = struct.unpack_from(f"<{count}I", data, pos + hsize)
            base = pos + start
            for off in offsets:
                p = base + off
                if utf8:
                    p += 2 if data[p] & 0x80 else 1          # length in UTF-16 units
                    n = data[p]
                    if n & 0x80:
                        n = ((n & 0x7F) << 8) | data[p + 1]
                        p += 2
                    else:
                        p += 1
                    strings.append(data[p:p + n].decode("utf-8", "replace"))
                else:
                    n = struct.unpack_from("<H", data, p)[0]
                    p += 2
                    if n & 0x8000:
                        n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, p)[0]
                        p += 2
                    strings.append(data[p:p + 2 * n].decode("utf-16-le", "replace"))
        elif ctype == 0x0102 and strings:     # start of an element
            _ns, name, astart, asize, acount = struct.unpack_from("<IIHHH", data, pos + 16)
            tag = strings[name] if name < len(strings) else ""
            if tag == "manifest":
                a = pos + 16 + astart
                for i in range(acount):
                    _n, aname, raw, _sz, _r, dtype, dval = struct.unpack_from(
                        "<IIIHBBI", data, a + i * asize)
                    key = strings[aname] if aname < len(strings) else ""
                    value = strings[raw] if raw != 0xFFFFFFFF and raw < len(strings) \
                        else (str(dval) if dtype in (0x10, 0x11) else None)
                    if key in ("package", "versionName", "versionCode"):
                        out[key] = value
                break
        pos += csize
    return out


def read_build(fileobj, platform: str) -> dict:
    """What the build file says about itself: {appId, appName, version, buildNumber} plus
    `problem` when a device cannot run it. `fileobj` is a seekable file."""
    try:
        zf = zipfile.ZipFile(fileobj)
    except zipfile.BadZipFile:
        return {"problem": "The file is not a valid " +
                ("APK." if platform == "android" else "zip of a simulator .app.")}
    names = zf.namelist()
    if platform == "android":
        if "AndroidManifest.xml" not in names:
            return {"problem": "The .apk has no AndroidManifest.xml."}
        m = apk_manifest(zf.read("AndroidManifest.xml"))
        return {"appId": m.get("package"), "version": m.get("versionName"),
                "buildNumber": m.get("versionCode"), "appName": None}
    if any(n.startswith("Payload/") for n in names):
        return {"problem": file_problem("ios", "x.ipa")}
    plists = sorted((n for n in names if re.fullmatch(r"(?:[^/]+/)*[^/]+\.app/Info\.plist", n)),
                    key=lambda n: n.count("/"))
    if not plists:
        return {"problem": "The zip has no .app folder with an Info.plist. Zip the simulator "
                           ".app folder itself: `ditto -c -k --keepParent MyApp.app "
                           "MyApp.app.zip`."}
    info = plistlib.loads(zf.read(plists[0]))
    supported = [str(x).lower() for x in info.get("CFBundleSupportedPlatforms") or []]
    out = {"appId": info.get("CFBundleIdentifier"),
           "appName": info.get("CFBundleDisplayName") or info.get("CFBundleName"),
           "version": info.get("CFBundleShortVersionString"),
           "buildNumber": info.get("CFBundleVersion")}
    if supported and not any("simulator" in x for x in supported):
        out["problem"] = ("This is a build for real iPhones. TestNinja's iPhones are "
                          "simulators: build with `-sdk iphonesimulator` and zip that .app.")
    return out


async def inspect_stored(path: str, platform: str) -> dict:
    """Read a stored build's details with ranged reads (only the zip's directory and manifest
    are fetched, not the whole file)."""
    def work() -> dict:
        blob = launcher.bucket().blob(path)
        blob.reload()
        size = blob.size or 0
        if size > MAX_BYTES:
            return {"size": size, "problem": "The build is larger than 800 MB."}
        with blob.open("rb") as f:
            info = read_build(f, platform)
        return {"size": size, **info}
    try:
        return await asyncio.to_thread(work)
    except Exception as err:  # noqa: BLE001  (a missing or unreadable file is a plain problem)
        log.warning("could not read build %s: %s", path, err)
        if "404" in str(err) or "No such object" in str(err):
            return {"problem": "The file was not uploaded."}
        return {"problem": f"TestNinja could not read the build ({type(err).__name__})."}


# ---------------------------------------------------------------- describing what was tested

def build_name(b: dict) -> str:
    """"Ninja Tasks 1.4 (12)" from a run's build summary."""
    name = b.get("name") or b.get("appId") or "the app"
    version = b.get("version")
    number = b.get("buildNumber")
    if version and number and number != version:
        return f"{name} {version} ({number})"
    return f"{name} {version}" if version else name


def describe(app_builds: dict | None) -> str:
    """"the Android build Ninja Tasks 1.4 (12) and the iPhone build Ninja Tasks 1.4", or ""."""
    names = {"android": "Android", "ios": "iPhone"}
    parts = [f"the {names.get(p, p)} build {build_name(b)}"
             for p, b in sorted((app_builds or {}).items(), key=lambda pb: pb[0])]
    return " and ".join(parts)


def where_tested(preview: str | None, app_builds: dict | None) -> str:
    """The preview address and/or the app builds a run tested."""
    parts = [x for x in (preview, describe(app_builds)) if x]
    return " and ".join(parts) or "the app"


# ---------------------------------------------------------------- storing builds

COLUMNS = ("id, platform, state, source, file_name, file_path, download_url, size_bytes, app_id, "
           "app_name, version, build_number, host, repo_full_name, commit_sha, branch, "
           "pull_request, issue_key, build_url, name, problem, created_by, created_at, ready_at")


def present(row: dict) -> dict:
    return {
        "id": str(row["id"]), "platform": row["platform"], "state": row["state"],
        "source": row["source"], "fileName": row["file_name"], "sizeBytes": row["size_bytes"],
        "appId": row["app_id"], "appName": row["app_name"], "version": row["version"],
        "buildNumber": row["build_number"], "host": row["host"],
        "repository": row["repo_full_name"], "commit": row["commit_sha"],
        "branch": row["branch"], "pullRequest": row["pull_request"],
        "issueKey": row["issue_key"], "buildUrl": row["build_url"], "name": row["name"],
        "problem": row["problem"], "createdBy": row["created_by"],
        "createdAt": row["created_at"].isoformat() if row["created_at"] else None,
        "readyAt": row["ready_at"].isoformat() if row["ready_at"] else None,
        "link": row["download_url"],
    }


async def _rows(conn, where: str, args: tuple, limit: int = 50) -> list[dict]:
    cur = await conn.execute(f"select {COLUMNS} from app_builds where {where} "
                             f"order by created_at desc limit {int(limit)}", args)
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r)) for r in await cur.fetchall()]


async def get_build(conn, installation_id: str, build_id: str) -> dict | None:
    if not re.fullmatch(r"[0-9a-f-]{36}", build_id or ""):
        return None
    rows = await _rows(conn, "jira_installation = %s and id = %s", (installation_id, build_id))
    return rows[0] if rows else None


async def for_commit(conn, jira: str, *, host: str | None, repo_uuid: str | None,
                     repo_full_name: str | None, commit: str | None) -> dict[str, dict]:
    """The newest ready build of each platform for this commit of this repository."""
    if not commit:
        return {}
    rows = await _rows(
        conn, """jira_installation = %s and state = 'ready'
                 and (repo_uuid = %s or repo_full_name = lower(%s))
                 and (%s like commit_sha || '%%' or commit_sha like %s || '%%')""",
        (jira, repo_uuid or "", repo_full_name or "", commit, commit[:40]))
    out: dict[str, dict] = {}
    for r in rows:
        out.setdefault(r["platform"], r)
    return out


async def for_issue(conn, jira: str, issue_key: str) -> dict[str, dict]:
    """The newest ready build of each platform linked to a work item."""
    rows = await _rows(conn, "jira_installation = %s and state = 'ready' and issue_key = %s",
                       (jira, issue_key))
    out: dict[str, dict] = {}
    for r in rows:
        out.setdefault(r["platform"], r)
    return out


async def recent(conn, jira: str, limit: int = 30) -> list[dict]:
    return await _rows(conn, "jira_installation = %s and state <> 'uploading'", (jira,), limit)


async def download_url(row: dict, minutes: int = 120) -> str | None:
    """Where a device downloads the build: a short-lived signed link, or the link given."""
    if row.get("file_path"):
        return await launcher.signed_url(row["file_path"], minutes)
    return row.get("download_url")


async def run_apps(conn, builds: dict) -> dict:
    """The runner's view of a run's builds: {platform: {downloadUrl, appId, name, version}}."""
    out = {}
    for platform, b in (builds or {}).items():
        row = await _rows(conn, "id = %s", (b["id"],))
        if not row:
            continue
        r = row[0]
        out[platform] = {"downloadUrl": await download_url(r), "appId": r["app_id"],
                         "name": r["app_name"] or r["name"], "version": r["version"],
                         "fileName": r["file_name"]}
    return out


def summary(row: dict) -> dict:
    """What a run keeps about the build it tested."""
    return {"id": str(row["id"]), "name": row["app_name"] or row["name"] or row["file_name"],
            "appId": row["app_id"], "version": row["version"],
            "buildNumber": row["build_number"], "commit": row["commit_sha"],
            "source": row["source"]}


async def settings(conn, installation_id: str) -> dict:
    row = await (await conn.execute(
        "select mobile_settings from installations where installation_id = %s",
        (installation_id,))).fetchone()
    saved = (row[0] if row else None) or {}
    devices = {p: {**DEFAULT_SETTINGS["devices"][p], **((saved.get("devices") or {}).get(p) or {})}
               for p in PLATFORMS}
    return {"devices": devices, "autoTest": saved.get("autoTest", DEFAULT_SETTINGS["autoTest"])}


class CannotUse(Exception):
    """A build cannot be used; the message says why."""


async def resolve(conn, installation_id: str, issue_key: str, platforms: list[str], *,
                  explicit: dict | None = None, pr: dict | None = None,
                  previous: dict | None = None, created_by: str | None = None) -> dict:
    """The build each platform of a run installs: one given for the run (an id or a link), the
    pull request's head commit build, the last run's, then the newest for the work item.
    Returns {platform: build row}; raises CannotUse naming what is missing."""
    explicit = explicit or {}
    by_commit = await for_commit(conn, installation_id, host=(pr or {}).get("host"),
                                 repo_uuid=(pr or {}).get("repoUuid"),
                                 repo_full_name=(pr or {}).get("repo"),
                                 commit=(pr or {}).get("commit")) if pr else {}
    by_issue = await for_issue(conn, installation_id, issue_key)
    out: dict[str, dict] = {}
    for platform in platforms:
        given = (explicit.get(platform) or "").strip()
        row = None
        if given.startswith("https://"):
            row = await save_link(conn, installation_id, platform, given, issue_key=issue_key,
                                  created_by=created_by)
        elif given:
            row = await get_build(conn, installation_id, given)
            if not row or row["platform"] != platform:
                raise CannotUse(f"That {PLATFORM_NAME[platform]} build no longer exists.")
        if row is None:
            row = by_commit.get(platform)
        if row is None and previous and (previous.get("builds") or {}).get(platform):
            row = await get_build(conn, installation_id, previous["builds"][platform]["id"])
        if row is None:
            row = by_issue.get(platform)
        if row is None:
            where = (f"commit {pr['commit'][:7]}" if pr and pr.get("commit") else issue_key)
            raise CannotUse(
                f"No {PLATFORM_NAME[platform]} build for {where}. Add the TestNinja step to the "
                "pipeline that builds the app, or upload a build in the panel.")
        if row["state"] != "ready":
            raise CannotUse(row["problem"] or
                            f"The {PLATFORM_NAME[platform]} build is still uploading.")
        out[platform] = row
    return out


async def save_link(conn, installation_id: str, platform: str, url: str, *,
                    issue_key: str | None, created_by: str | None,
                    app_id: str | None = None) -> dict:
    """A build at a download link someone gave. The device downloads it itself."""
    name = url.rstrip("/").rsplit("/", 1)[-1].split("?")[0][:120] or "build"
    problem = file_problem(platform, name) if "." in name else None
    row = await (await conn.execute(
        f"""insert into app_builds (jira_installation, platform, state, source, file_name,
                                    download_url, app_id, issue_key, created_by, problem,
                                    ready_at)
            values (%s, %s, %s, 'link', %s, %s, %s, %s, %s, %s, now())
            returning {COLUMNS}""",
        (installation_id, platform, "failed" if problem else "ready", name, url, app_id,
         issue_key, created_by, problem))).fetchone()
    return dict(zip([c.strip() for c in COLUMNS.split(",")], row))


async def create_upload(conn, installation_id: str, *, platform: str, file_name: str,
                        size: int | None, source: str, details: dict) -> tuple[dict, str]:
    """A build waiting for its file; returns (row, upload link)."""
    problem = file_problem(platform, file_name)
    if problem:
        raise CannotUse(problem)
    if size and size > MAX_BYTES:
        raise CannotUse("The build is larger than 800 MB.")
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", file_name)[-100:] or "build"
    row = await (await conn.execute(
        f"""insert into app_builds (jira_installation, platform, source, file_name, size_bytes,
                                    host, repo_uuid, repo_full_name, commit_sha, branch,
                                    pull_request, issue_key, build_url, name, app_id,
                                    created_by)
            values (%s, %s, %s, %s, %s, %s, %s, lower(%s), %s, %s, %s, %s, %s, %s, %s, %s)
            returning {COLUMNS}""",
        (installation_id, platform, source, file_name, size, details.get("host"),
         details.get("repoUuid"), details.get("repository"), details.get("commit"),
         details.get("branch"), details.get("pullRequest"), details.get("issueKey"),
         details.get("buildUrl"), details.get("name"), details.get("appId"),
         details.get("createdBy")))).fetchone()
    build = dict(zip([c.strip() for c in COLUMNS.split(",")], row))
    path = f"{installation_id}/builds/{build['id']}/{safe}"
    await conn.execute("update app_builds set file_path = %s where id = %s", (path, build["id"]))
    build["file_path"] = path
    return build, await launcher.signed_upload_url(path, CONTENT_TYPE[platform], minutes=60)


async def complete(conn, installation_id: str, build_id: str) -> dict:
    """The file is uploaded: read it and mark the build ready (or failed, with the reason)."""
    build = await get_build(conn, installation_id, build_id)
    if not build:
        raise CannotUse("No such build.")
    if build["state"] == "ready":
        return build
    info = await inspect_stored(build["file_path"], build["platform"])
    problem = info.get("problem")
    app_id = build.get("app_id") or info.get("appId")
    if app_id and not info.get("appName"):
        # An APK keeps its display name in compiled resources; the same app's iOS build or an
        # earlier build usually has it in plain text.
        row = await (await conn.execute(
            """select app_name from app_builds where jira_installation = %s and app_id = %s
                 and app_name is not null order by created_at desc limit 1""",
            (installation_id, app_id))).fetchone()
        if row:
            info["appName"] = row[0]
    await conn.execute(
        """update app_builds set state = %s, problem = %s, size_bytes = coalesce(%s, size_bytes),
                  app_id = coalesce(app_id, %s), app_name = %s, version = %s,
                  build_number = %s, ready_at = case when %s then now() end
           where id = %s""",
        ("failed" if problem else "ready", problem, info.get("size"), info.get("appId"),
         info.get("appName"), info.get("version"), info.get("buildNumber"), not problem,
         build_id))
    return await get_build(conn, installation_id, build_id)


# ---------------------------------------------------------------- the TestNinja step

class BuildReport(BaseModel):
    platform: Literal["android", "ios"] | None = None
    fileName: str | None = Field(default=None, max_length=200)
    size: int | None = None
    url: str | None = Field(default=None, max_length=1000)   # a download link instead of a file
    commit: str = Field(min_length=7, max_length=64)
    repository: str = Field(min_length=3, max_length=200)
    repositoryUuid: str | None = Field(default=None, max_length=64)
    workspaceUuid: str | None = Field(default=None, max_length=64)
    host: str = Field(default="bitbucket", pattern="^(bitbucket|github)$")
    pullRequest: int | None = None
    branch: str | None = Field(default=None, max_length=250)
    buildUrl: str | None = Field(default=None, max_length=500)
    name: str | None = Field(default=None, max_length=80)
    appId: str | None = Field(default=None, max_length=200)


async def _issue_for(conn, jira: str, body: BuildReport) -> str | None:
    """The work item a pipeline build belongs to: its pull request's, else the branch's key."""
    from .pullrequests import find_issue_key, jira_projects
    if body.pullRequest:
        row = await (await conn.execute(
            """select issue_key from pull_requests where jira_installation = %s
                 and (repo_uuid = %s or lower(repo_full_name) = lower(%s)) and pr_number = %s""",
            (jira, body.repositoryUuid or "", body.repository, body.pullRequest))).fetchone()
        if row and row[0]:
            return row[0]
    return find_issue_key(body.branch, projects=await jira_projects(jira))


@router.post("/report/build")
async def report_build(body: BuildReport, authorization: Annotated[str, Header()] = "") -> dict:
    """The TestNinja step, for mobile apps: a pipeline hands over an app build for a commit.
    Returns an upload link (PUT the file with the given Content-Type), then the step calls
    /report/build/{id}/complete. With `url`, the build is a download link and is ready now."""
    from .previews import _check_repository, _tenant_for_key, DeploymentReport
    commit = body.commit.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{7,64}", commit):
        raise HTTPException(400, {"error": "commit must be the commit's hash"})
    platform = platform_for(body.fileName or body.url, body.platform)
    if not platform:
        raise HTTPException(400, {"error": "Say which platform the build is for "
                                           "(platform: android or ios)."})
    async with db.pool.connection() as conn:
        jira = await _tenant_for_key(conn, authorization)
        await _check_repository(conn, jira, DeploymentReport(
            commit=commit, repository=body.repository, repositoryUuid=body.repositoryUuid,
            workspaceUuid=body.workspaceUuid, host=body.host))
        details = {"host": body.host, "repoUuid": (body.repositoryUuid or "").strip() or None,
                   "repository": body.repository, "commit": commit, "branch": body.branch,
                   "pullRequest": body.pullRequest, "buildUrl": body.buildUrl,
                   "name": body.name, "appId": body.appId,
                   "issueKey": await _issue_for(conn, jira, body)}
        try:
            if body.url:
                if not body.url.startswith("https://"):
                    raise CannotUse("The build link must start with https://")
                row = await save_link(conn, jira, platform, body.url,
                                      issue_key=details["issueKey"], created_by=None,
                                      app_id=body.appId)
                await conn.execute(
                    """update app_builds set source = 'pipeline', host = %s, repo_uuid = %s,
                              repo_full_name = lower(%s), commit_sha = %s, branch = %s,
                              pull_request = %s, build_url = %s, name = %s where id = %s""",
                    (body.host, details["repoUuid"], body.repository, commit, body.branch,
                     body.pullRequest, body.buildUrl, body.name, row["id"]))
                await _after_ready(jira, body.host, details["repoUuid"], body.repository, commit)
                return {"ok": True, "buildId": str(row["id"]),
                        "message": f"TestNinja will test this {PLATFORM_NAME[platform]} build "
                                   f"of commit {commit[:7]}."}
            if not body.fileName:
                raise CannotUse("Send fileName (and size) to get an upload link, or url.")
            row, upload = await create_upload(conn, jira, platform=platform,
                                              file_name=body.fileName, size=body.size,
                                              source="pipeline", details=details)
        except CannotUse as err:
            raise HTTPException(400, {"error": str(err)}) from err
    from .previews import public_url
    return {"ok": True, "buildId": str(row["id"]), "uploadUrl": upload,
            "uploadHeaders": {"Content-Type": CONTENT_TYPE[platform]},
            "completeUrl": f"{public_url()}/report/build/{row['id']}/complete",
            "message": f"Upload the {PLATFORM_NAME[platform]} build, then call completeUrl."}


@router.post("/report/build/{build_id}/complete")
async def report_build_complete(build_id: str,
                                authorization: Annotated[str, Header()] = "") -> dict:
    from .previews import _tenant_for_key
    async with db.pool.connection() as conn:
        jira = await _tenant_for_key(conn, authorization)
        try:
            row = await complete(conn, jira, build_id)
        except CannotUse as err:
            raise HTTPException(404, {"error": str(err)}) from err
    if row["state"] != "ready":
        raise HTTPException(400, {"error": row["problem"] or "The build could not be used."})
    prs = await _after_ready(jira, row["host"], None, row["repo_full_name"], row["commit_sha"])
    what = " ".join(x for x in (row["app_name"], row["version"]) if x) or row["file_name"]
    message = (f"TestNinja has {PLATFORM_NAME[row['platform']]} build {what} "
               f"({row['app_id'] or 'app id unknown'}) for commit {(row['commit_sha'] or '')[:7]}")
    message += (f" and will test pull request{'s' if len(prs) > 1 else ''} "
                + ", ".join(f"#{n}" for n in prs) + "." if prs else
                ". No open pull request has this commit yet; TestNinja uses the build when one "
                "does.")
    return {"ok": True, "build": present(row), "pullRequests": prs, "message": message}


async def _after_ready(jira: str, host: str | None, repo_uuid: str | None,
                       repository: str | None, commit: str | None) -> list[int]:
    """Open pull requests on this commit look again: they may now have something to test."""
    if not commit:
        return []
    from .pullrequests import in_background, sync
    async with db.pool.connection() as conn:
        rows = await (await conn.execute(
            """select id, pr_number from pull_requests
               where jira_installation = %s and state = 'open'
                 and (repo_uuid = %s or lower(repo_full_name) = lower(%s))
                 and head_commit like %s || '%%'""",
            (jira, repo_uuid or "", repository or "", commit))).fetchall()
    for pr_id, _ in rows:
        in_background(sync(str(pr_id)))
    return [n for _, n in rows]


# ---------------------------------------------------------------- Jira panel and settings

class IssueBuilds(BaseModel):
    issueKey: str


@router.post("/forge/jira/builds")
async def builds_for_issue(body: IssueBuilds,
                           ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    """Builds the panel can pick from: this work item's, its pull requests' commits', then the
    site's newest; and the device choices."""
    async with db.pool.connection() as conn:
        mine = await _rows(conn, "jira_installation = %s and issue_key = %s and state <> "
                                 "'uploading'", (ctx.installation_id, body.issueKey), 20)
        prs = await (await conn.execute(
            """select repo_uuid, repo_full_name, head_commit from pull_requests
               where jira_installation = %s and issue_key = %s and state = 'open'""",
            (ctx.installation_id, body.issueKey))).fetchall()
        for repo_uuid, repo, commit in prs:
            for row in (await for_commit(conn, ctx.installation_id, host=None,
                                         repo_uuid=repo_uuid, repo_full_name=repo,
                                         commit=commit)).values():
                if all(str(m["id"]) != str(row["id"]) for m in mine):
                    mine.append(row)
        others = [r for r in await recent(conn, ctx.installation_id, 20)
                  if all(str(m["id"]) != str(r["id"]) for m in mine)]
        conf = await settings(conn, ctx.installation_id)
    return {"builds": [present(r) for r in mine], "recent": [present(r) for r in others],
            "settings": conf, "models": DEVICE_MODELS, "osVersions": OS_VERSIONS}


class UploadRequest(BaseModel):
    issueKey: str | None = None
    platform: Literal["android", "ios"] | None = None
    fileName: str = Field(max_length=200)
    size: int | None = None


@router.post("/forge/jira/builds/upload")
async def upload_from_jira(body: UploadRequest,
                           ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    platform = platform_for(body.fileName, body.platform)
    if not platform:
        raise HTTPException(400, {"error": "Choose an Android .apk or an iOS simulator build "
                                           "(.app in a .zip)."})
    async with db.pool.connection() as conn:
        try:
            row, upload = await create_upload(
                conn, ctx.installation_id, platform=platform, file_name=body.fileName,
                size=body.size, source="upload",
                details={"issueKey": body.issueKey, "createdBy": ctx.account_id})
        except CannotUse as err:
            raise HTTPException(400, {"error": str(err)}) from err
    return {"buildId": str(row["id"]), "uploadUrl": upload,
            "contentType": CONTENT_TYPE[platform], "platform": platform}


class BuildRef(BaseModel):
    buildId: str


@router.post("/forge/jira/builds/complete")
async def complete_from_jira(body: BuildRef,
                             ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    async with db.pool.connection() as conn:
        try:
            row = await complete(conn, ctx.installation_id, body.buildId)
        except CannotUse as err:
            raise HTTPException(404, {"error": str(err)}) from err
    return {"build": present(row)}


class LinkRequest(BaseModel):
    issueKey: str | None = None
    platform: Literal["android", "ios"]
    url: str = Field(max_length=1000)
    appId: str | None = Field(default=None, max_length=200)


@router.post("/forge/jira/builds/link")
async def link_from_jira(body: LinkRequest,
                         ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    if not body.url.strip().startswith("https://"):
        raise HTTPException(400, {"error": "The link must start with https://"})
    async with db.pool.connection() as conn:
        row = await save_link(conn, ctx.installation_id, body.platform, body.url.strip(),
                              issue_key=body.issueKey, created_by=ctx.account_id,
                              app_id=(body.appId or "").strip() or None)
    if row["state"] != "ready":
        raise HTTPException(400, {"error": row["problem"]})
    return {"build": present(row)}


@router.post("/forge/settings/mobile/get")
async def mobile_get(ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .previews import settings_view
    from .runs import upsert_installation
    await upsert_installation(ctx)
    async with db.pool.connection() as conn:
        conf = await settings(conn, ctx.installation_id)
        builds = [present(r) for r in await recent(conn, ctx.installation_id, 40)]
    previews = await settings_view(ctx.installation_id)
    from .previews import public_url
    return {"settings": conf, "builds": builds, "models": DEVICE_MODELS,
            "osVersions": OS_VERSIONS, "key": previews["key"],
            "reportUrl": f"{public_url()}/report/build"}


class MobileSettings(BaseModel):
    devices: dict
    autoTest: bool = True


@router.post("/forge/settings/mobile/save")
async def mobile_save(body: MobileSettings,
                      ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .accounts import require_settings
    require_settings(ctx)
    devices = {}
    for p in PLATFORMS:
        d = body.devices.get(p) or {}
        model = d.get("model") if d.get("model") in DEVICE_MODELS[p] else \
            DEFAULT_SETTINGS["devices"][p]["model"]
        os_version = str(d.get("os")) if str(d.get("os")) in OS_VERSIONS[p] else \
            DEFAULT_SETTINGS["devices"][p]["os"]
        devices[p] = {"model": model, "os": os_version}
    async with db.pool.connection() as conn:
        await conn.execute(
            """update installations set mobile_settings = %s::jsonb
               where installation_id = %s""",
            (__import__("json").dumps({"devices": devices, "autoTest": body.autoTest}),
             ctx.installation_id))
        conf = await settings(conn, ctx.installation_id)
    return {"settings": conf}


@router.post("/forge/settings/mobile/delete-build")
async def mobile_delete_build(body: BuildRef,
                              ctx: Annotated[ForgeContext, Depends(forge_context)]) -> dict:
    from .accounts import require_settings
    require_settings(ctx)
    async with db.pool.connection() as conn:
        row = await get_build(conn, ctx.installation_id, body.buildId)
        if not row:
            raise HTTPException(404, {"error": "No such build."})
        await conn.execute("delete from app_builds where id = %s", (body.buildId,))
    if row.get("file_path"):
        try:
            await asyncio.to_thread(launcher.bucket().blob(row["file_path"]).delete)
        except Exception as err:  # noqa: BLE001
            log.warning("could not delete build file: %s", err)
    return {"ok": True}
