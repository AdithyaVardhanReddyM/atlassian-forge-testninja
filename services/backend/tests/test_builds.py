"""App builds: reading what a build file says about itself, and naming builds and screens.

These tests need no database: they build small APK and simulator-app zips in memory.
"""

import io
import plistlib
import struct
import zipfile

from testninja_backend import builds, screens


def axml(attrs: dict[str, str]) -> bytes:
    """A minimal binary AndroidManifest.xml: a string pool and a <manifest> start element whose
    attributes are plain strings (what aapt writes for package and versionName)."""
    names = list(attrs) + list(attrs.values()) + ["manifest"]
    index = {s: i for i, s in enumerate(dict.fromkeys(names))}
    pool_strings = list(index)
    data = b""
    offsets = []
    for s in pool_strings:
        offsets.append(len(data))
        enc = s.encode("utf-16-le")
        data += struct.pack("<H", len(s)) + enc + b"\x00\x00"
    while len(data) % 4:
        data += b"\x00"
    header = 28
    strings_start = header + 4 * len(offsets)
    pool = struct.pack("<HHIIIIII", 0x0001, header, strings_start + len(data), len(offsets), 0,
                       0, strings_start, 0) + struct.pack(f"<{len(offsets)}I", *offsets) + data
    attr_bytes = b"".join(
        struct.pack("<IIIHBBI", 0xFFFFFFFF, index[k], index[v], 8, 0, 0x03, index[v])
        for k, v in attrs.items())
    ext = struct.pack("<IIHHHHHH", 0xFFFFFFFF, index["manifest"], 20, 20, len(attrs), 0, 0, 0)
    body = ext + attr_bytes
    element = struct.pack("<HHIII", 0x0102, 16, 16 + len(body), 1, 0xFFFFFFFF) + body
    content = pool + element
    return struct.pack("<HHI", 0x0003, 8, 8 + len(content)) + content


def zip_of(files: dict[str, bytes]) -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    buf.seek(0)
    return buf


def test_apk_manifest_reads_package_and_version():
    data = axml({"package": "com.ninja.tasks", "versionName": "1.4.0"})
    assert builds.apk_manifest(data) == {"package": "com.ninja.tasks", "versionName": "1.4.0"}


def test_read_android_build():
    apk = zip_of({"AndroidManifest.xml": axml({"package": "com.ninja.tasks",
                                               "versionName": "2.0"}),
                  "classes.dex": b"dex"})
    info = builds.read_build(apk, "android")
    assert info["appId"] == "com.ninja.tasks" and info["version"] == "2.0"
    assert "problem" not in info


def test_read_ios_simulator_build():
    plist = plistlib.dumps({"CFBundleIdentifier": "com.ninja.tasks", "CFBundleName": "Ninja",
                            "CFBundleDisplayName": "Ninja Tasks",
                            "CFBundleShortVersionString": "1.4", "CFBundleVersion": "12",
                            "CFBundleSupportedPlatforms": ["iPhoneSimulator"]},
                           fmt=plistlib.FMT_BINARY)
    info = builds.read_build(zip_of({"NinjaTasks.app/Info.plist": plist,
                                     "NinjaTasks.app/NinjaTasks": b"bin"}), "ios")
    assert info == {"appId": "com.ninja.tasks", "appName": "Ninja Tasks", "version": "1.4",
                    "buildNumber": "12"}


def test_device_builds_and_ipas_are_turned_away():
    device = plistlib.dumps({"CFBundleIdentifier": "x", "CFBundleSupportedPlatforms":
                             ["iPhoneOS"]})
    assert "simulator" in builds.read_build(zip_of({"X.app/Info.plist": device}), "ios")["problem"]
    ipa = zip_of({"Payload/X.app/Info.plist": device})
    assert ".ipa" in builds.read_build(ipa, "ios")["problem"]
    assert builds.read_build(io.BytesIO(b"not a zip"), "android")["problem"]
    assert "aab" in builds.file_problem("android", "app-release.aab").lower()
    assert builds.file_problem("ios", "App.ipa")
    assert builds.file_problem("android", "app-debug.apk") is None
    assert builds.file_problem("ios", "App.app.zip") is None


def test_platform_from_file_name():
    assert builds.platform_for("app-debug.apk") == "android"
    assert builds.platform_for("NinjaTasks.app.zip") == "ios"
    assert builds.platform_for("android-build.zip") is None
    assert builds.platform_for("whatever.bin", "ios") == "ios"


def test_describing_builds():
    b = {"android": {"name": "Ninja Tasks", "version": "1.4", "buildNumber": "12"},
         "ios": {"name": "Ninja Tasks", "version": "1.4", "buildNumber": "1.4"}}
    assert builds.describe(b) == ("the Android build Ninja Tasks 1.4 (12) and the iPhone "
                                  "build Ninja Tasks 1.4")
    assert builds.where_tested("https://x.vercel.app", None) == "https://x.vercel.app"
    assert builds.where_tested(None, None) == "the app"


def test_screens_with_phones():
    assert screens.normalise(["ios", "desktop", "android"]) == ["desktop", "android", "ios"]
    assert screens.from_text("test it on both platforms", apps=True) == ["android", "ios"]
    assert screens.from_text("check on an iPhone") == ["phone"]
    assert screens.from_text("check on an iPhone", apps=True) == ["ios"]
    assert screens.from_text("on android and desktop", apps=True) == ["desktop", "android"]
    assert screens.describe(["android", "ios"]) == " on Android and iPhone"
    assert screens.label("ios") == "iPhone"
