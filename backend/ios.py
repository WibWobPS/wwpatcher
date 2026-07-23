from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import zipfile

LAUNCHING_KEY = "HSP_ADDRESS_LAUNCHING"
ZONE_KEY = "HSP_LAUNCHING_ZONE"


class PatchError(Exception):
    pass


def _find_app(payload_dir: str) -> str:
    for name in os.listdir(payload_dir):
        if name.endswith(".app"):
            return os.path.join(payload_dir, name)
    raise PatchError("no .app bundle found inside Payload/")


def _extract(ipa_path: str, dest: str):
    with zipfile.ZipFile(ipa_path) as zf:
        zf.extractall(dest)


def inspect(ipa_path: str, work_dir: str) -> dict:
    extract_dir = os.path.join(work_dir, "extract")
    shutil.rmtree(extract_dir, ignore_errors=True)
    _extract(ipa_path, extract_dir)
    app = _find_app(os.path.join(extract_dir, "Payload"))

    info = plistlib.load(open(os.path.join(app, "Info.plist"), "rb"))
    launching_url = None
    active_zone = None
    cfg_path = os.path.join(app, "HSPConfiguration.plist")
    zone_path = os.path.join(app, "HSPLaunchingZone.plist")
    if os.path.exists(cfg_path) and os.path.exists(zone_path):
        cfg = plistlib.load(open(cfg_path, "rb"))
        active_zone = cfg.get(ZONE_KEY)
        zones = plistlib.load(open(zone_path, "rb"))
        entry = zones.get(active_zone) if active_zone else None
        if entry:
            launching_url = entry.get(LAUNCHING_KEY)

    return {
        "platform": "ios",
        "appName": info.get("CFBundleDisplayName") or info.get("CFBundleName"),
        "bundleId": info.get("CFBundleIdentifier"),
        "version": info.get("CFBundleShortVersionString"),
        "build": info.get("CFBundleVersion"),
        "launchingZone": active_zone,
        "launchingUrl": launching_url,
        "canResign": bool(_signing_identity()),
    }


def _signing_identity() -> str | None:
    env = os.environ.get("WWR_SIGN_IDENTITY")
    if env:
        return env
    try:
        out = subprocess.run(
            ["security", "find-identity", "-v", "-p", "codesigning"],
            capture_output=True, text=True, timeout=15).stdout
    except Exception:
        return None
    for line in out.splitlines():
        if '"' in line and ("Apple Development" in line or "Apple Distribution" in line
                            or "iPhone Developer" in line):
            return line.split('"')[1]
    return None


def _entitlements(bundle_id: str, dest: str) -> str:
    ent = {
        "application-identifier": bundle_id,
        "com.apple.developer.team-identifier": bundle_id.split(".")[0],
        "get-task-allow": True,
    }
    path = os.path.join(dest, "entitlements.plist")
    with open(path, "wb") as fh:
        plistlib.dump(ent, fh)
    return path


def patch(ipa_path: str, out_path: str, work_dir: str, *,
          launching_url: str | None = None, app_name: str | None = None,
          version: str | None = None, build: str | None = None,
          bundle_id: str | None = None, resign: bool = True,
          log=print) -> dict:
    extract_dir = os.path.join(work_dir, "extract")
    shutil.rmtree(extract_dir, ignore_errors=True)
    log("unpacking ipa")
    _extract(ipa_path, extract_dir)
    app = _find_app(os.path.join(extract_dir, "Payload"))

    changes = {}

    info_path = os.path.join(app, "Info.plist")
    info = plistlib.load(open(info_path, "rb"))
    if app_name:
        info["CFBundleDisplayName"] = app_name
        changes["appName"] = app_name
    if version:
        info["CFBundleShortVersionString"] = version
        changes["version"] = version
    if build:
        info["CFBundleVersion"] = build
        changes["build"] = build
    if bundle_id:
        info["CFBundleIdentifier"] = bundle_id
        changes["bundleId"] = bundle_id
    with open(info_path, "wb") as fh:
        plistlib.dump(info, fh)

    if launching_url:
        cfg_path = os.path.join(app, "HSPConfiguration.plist")
        zone_path = os.path.join(app, "HSPLaunchingZone.plist")
        if not (os.path.exists(cfg_path) and os.path.exists(zone_path)):
            raise PatchError("HSP launching config not found in this ipa")
        cfg = plistlib.load(open(cfg_path, "rb"))
        active_zone = cfg.get(ZONE_KEY)
        zones = plistlib.load(open(zone_path, "rb"))
        if active_zone not in zones:
            raise PatchError(f"active zone {active_zone} missing from launching plist")
        target = launching_url.rstrip("/")
        if not target.endswith("/hsp/lnc"):
            target = target + "/hsp/lnc"
        zones[active_zone][LAUNCHING_KEY] = target
        with open(zone_path, "wb") as fh:
            plistlib.dump(zones, fh)
        changes["launchingUrl"] = target
        log(f"launching url set to {target} (zone {active_zone})")

    signed = False
    if resign:
        identity = _signing_identity()
        if not identity:
            raise PatchError("no codesigning identity found; cannot resign the ipa")
        current_bundle = info["CFBundleIdentifier"]
        ent = _entitlements(current_bundle, work_dir)
        shutil.rmtree(os.path.join(app, "_CodeSignature"), ignore_errors=True)
        log(f"signing with identity {identity[:10]}...")
        result = subprocess.run(
            ["codesign", "--force", "--sign", identity, "--entitlements", ent,
             "--timestamp=none", "--generate-entitlement-der", app],
            capture_output=True, text=True)
        if result.returncode != 0:
            raise PatchError("codesign failed: " + result.stderr.strip())
        signed = True

    log("repacking ipa")
    if os.path.exists(out_path):
        os.remove(out_path)
    _zip_dir(extract_dir, out_path)

    return {"platform": "ios", "changes": changes, "resigned": signed,
            "output": out_path}


def _zip_dir(root: str, out_path: str):
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, _, files in os.walk(root):
            for name in files:
                full = os.path.join(base, name)
                rel = os.path.relpath(full, root)
                zf.write(full, rel)
