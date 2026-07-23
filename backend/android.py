from __future__ import annotations

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile

ANDROID_NS = "http://schemas.android.com/apk/res/android"


class PatchError(Exception):
    pass


def _tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    bases = ["/opt/homebrew/share/android-commandlinetools/build-tools",
             os.path.expanduser("~/Library/Android/sdk/build-tools")]
    for env in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        root = os.environ.get(env)
        if root:
            bases.append(os.path.join(root, "build-tools"))
    for base in bases:
        if os.path.isdir(base):
            for ver in sorted(os.listdir(base), reverse=True):
                cand = os.path.join(base, ver, name)
                if os.path.exists(cand):
                    return cand
    return None


def tools_available() -> dict:
    return {
        "apktool": bool(_tool("apktool")),
        "apksigner": bool(_tool("apksigner")),
        "zipalign": bool(_tool("zipalign")),
        "keytool": bool(_tool("keytool")),
    }


def _read_zone_from_axml(apk_path: str) -> str | None:
    with zipfile.ZipFile(apk_path) as zf:
        try:
            raw = zf.read("res/xml/hsp_launching_zone.xml")
        except KeyError:
            return None
    urls = re.findall(rb"https?://[\x20-\x7e]+?/hsp", raw)
    if urls:
        return urls[0].decode("latin-1")
    return None


def inspect(apk_path: str, work_dir: str) -> dict:
    name = version = build = package = None
    zone_url = _read_zone_from_axml(apk_path)
    aapt = _tool("aapt2") or _tool("aapt")
    if aapt:
        try:
            out = subprocess.run([aapt, "dump", "badging", apk_path],
                                 capture_output=True, text=True, timeout=30).stdout
            m = re.search(r"package: name='([^']+)' versionCode='([^']+)' "
                          r"versionName='([^']+)'", out)
            if m:
                package, build, version = m.group(1), m.group(2), m.group(3)
            m = re.search(r"application-label:'([^']+)'", out)
            if m:
                name = m.group(1)
        except Exception:
            pass
    t = tools_available()
    return {
        "platform": "android",
        "appName": name,
        "package": package,
        "version": version,
        "build": build,
        "launchingUrl": zone_url,
        "canResign": t["apktool"] and t["apksigner"] and t["zipalign"],
        "tools": t,
    }


def _ensure_keystore(work_dir: str) -> tuple[str, str, str, str]:
    keystore = os.path.join(work_dir, "wwr.keystore")
    alias, store_pass, key_pass = "wwr", "wwrpatcher", "wwrpatcher"
    if not os.path.exists(keystore):
        keytool = _tool("keytool") or "keytool"
        result = subprocess.run(
            [keytool, "-genkeypair", "-v", "-keystore", keystore,
             "-alias", alias, "-keyalg", "RSA", "-keysize", "2048",
             "-validity", "10000", "-storepass", store_pass, "-keypass", key_pass,
             "-dname", "CN=WWR Patcher, OU=WWPS, O=WWPS, C=US"],
            capture_output=True, text=True)
        if result.returncode != 0:
            raise PatchError("keytool failed: " + result.stderr.strip())
    return keystore, alias, store_pass, key_pass


def _set_launching_url(decode_dir: str, url: str) -> str:
    target = url.rstrip("/")
    if not target.endswith("/hsp"):
        target = target + "/hsp"
    zone_file = os.path.join(decode_dir, "res", "xml", "hsp_launching_zone.xml")
    if not os.path.exists(zone_file):
        raise PatchError("hsp_launching_zone.xml not found after decode")
    text = open(zone_file, encoding="utf-8").read()
    patched = re.sub(r"https?://[^\s\"<]+?/hsp\b", target, text, count=0)
    if patched == text:
        raise PatchError("no launching url found to replace in the zone file")
    open(zone_file, "w", encoding="utf-8").write(patched)
    return target


def _set_metadata(decode_dir: str, app_name, version, build):
    yml = os.path.join(decode_dir, "apktool.yml")
    if os.path.exists(yml) and (version or build):
        lines = open(yml, encoding="utf-8").read().splitlines()
        out = []
        for line in lines:
            if version and re.match(r"\s*versionName:", line):
                line = re.sub(r"(versionName:).*", rf"\1 {version}", line)
            if build and re.match(r"\s*versionCode:", line):
                line = re.sub(r"(versionCode:).*", rf"\1 {build}", line)
            out.append(line)
        open(yml, "w", encoding="utf-8").write("\n".join(out) + "\n")

    if app_name:
        strings = os.path.join(decode_dir, "res", "values", "strings.xml")
        if os.path.exists(strings):
            ET.register_namespace("android", ANDROID_NS)
            tree = ET.parse(strings)
            root = tree.getroot()
            manifest = os.path.join(decode_dir, "AndroidManifest.xml")
            label = None
            if os.path.exists(manifest):
                mtext = open(manifest, encoding="utf-8").read()
                m = re.search(r'android:label="@string/([^"]+)"', mtext)
                if m:
                    label = m.group(1)
            changed = False
            for node in root.findall("string"):
                if label and node.get("name") == label:
                    node.text = app_name
                    changed = True
            if changed:
                tree.write(strings, encoding="utf-8", xml_declaration=True)


def patch(apk_path: str, out_path: str, work_dir: str, *,
          launching_url: str | None = None, app_name: str | None = None,
          version: str | None = None, build: str | None = None,
          package: str | None = None, resign: bool = True, log=print) -> dict:
    tools = tools_available()
    if not tools["apktool"]:
        raise PatchError("apktool is not installed")

    apktool = _tool("apktool")
    decode_dir = os.path.join(work_dir, "decode")
    shutil.rmtree(decode_dir, ignore_errors=True)

    log("decoding apk (resources only)")
    result = subprocess.run(
        [apktool, "d", "-s", "-f", "-o", decode_dir, apk_path],
        capture_output=True, text=True)
    if result.returncode != 0:
        raise PatchError("apktool decode failed: " + result.stderr.strip()[-400:])

    changes = {}
    if launching_url:
        changes["launchingUrl"] = _set_launching_url(decode_dir, launching_url)
        log("launching url set to " + changes["launchingUrl"])
    _set_metadata(decode_dir, app_name, version, build)
    if app_name:
        changes["appName"] = app_name
    if version:
        changes["version"] = version
    if build:
        changes["build"] = build

    built = os.path.join(work_dir, "built.apk")
    log("rebuilding apk")
    result = subprocess.run(
        [apktool, "b", "-o", built, decode_dir],
        capture_output=True, text=True)
    if result.returncode != 0:
        raise PatchError("apktool build failed: " + result.stderr.strip()[-400:])

    aligned = os.path.join(work_dir, "aligned.apk")
    if tools["zipalign"]:
        log("zipaligning")
        subprocess.run([_tool("zipalign"), "-f", "-p", "4", built, aligned],
                       capture_output=True, text=True, check=False)
        stage = aligned if os.path.exists(aligned) else built
    else:
        stage = built

    signed = False
    if resign:
        if not tools["apksigner"]:
            raise PatchError("apksigner is not installed; cannot resign the apk")
        keystore, alias, store_pass, key_pass = _ensure_keystore(work_dir)
        log("signing apk")
        result = subprocess.run(
            [_tool("apksigner"), "sign", "--ks", keystore, "--ks-key-alias", alias,
             "--ks-pass", f"pass:{store_pass}", "--key-pass", f"pass:{key_pass}",
             "--out", out_path, stage],
            capture_output=True, text=True)
        if result.returncode != 0:
            raise PatchError("apksigner failed: " + result.stderr.strip()[-400:])
        signed = True
    else:
        shutil.copy(stage, out_path)

    return {"platform": "android", "changes": changes, "resigned": signed,
            "output": out_path}
