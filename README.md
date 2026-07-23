# WWR Patcher

A small web tool that points a *Wibble Wobble* client build at your own private
server, edits its metadata, and resigns it. It handles both the Android `.apk`
and the iOS `.ipa`.

The client reads its server address from the NHN HSP "launching" config: the
active zone in `HSPConfiguration` maps to a launching URL, and the client fetches
`getLaunchingInfos` from there to learn the real game-server hosts. The patcher
rewrites that launching URL for the active zone, so a stock build starts talking
to your server instead of the retail one.

## What it changes

| | Android (`.apk`) | iOS (`.ipa`) |
| --- | --- | --- |
| Server URL | `res/xml/hsp_launching_zone.xml`, active zone | `HSPLaunchingZone.plist`, active zone |
| App name | `strings.xml` label | `CFBundleDisplayName` |
| Version | `versionName` | `CFBundleShortVersionString` |
| Build / version code | `versionCode` | `CFBundleVersion` |
| Bundle id / package | (kept — renaming breaks signatures) | `CFBundleIdentifier` |
| Resign | zipalign + apksigner (generated keystore) | codesign (your signing identity) |

The `/hsp` (Android) or `/hsp/lnc` (iOS) path is appended to the URL you give,
matching what the client expects.

## Requirements

- Python 3.11+ with `aiohttp` (`pip install aiohttp`)
- Node 18+ to build the frontend
- **Android**: `apktool`, plus `apksigner` and `zipalign` from the Android
  build-tools, and a JDK (`keytool`). On macOS:
  `brew install apktool && brew install --cask android-commandlinetools`, then
  `sdkmanager "build-tools;34.0.0"`.
- **iOS**: a codesigning identity in the login keychain (an Apple Development
  certificate from Xcode is enough). `codesign` ships with macOS.

`GET /api/capabilities` reports what the server found.

## Running

```bash
cd web && npm install && npm run build && cd ..
pip install aiohttp
python backend/server.py            # http://127.0.0.1:8090
```

During frontend development you can instead run `npm run dev` in `web/` (it
proxies `/api` to the backend on 8090).

## Signing notes

**Android** is self-signed with a keystore the patcher generates on first use.
The result installs on any device with "unknown sources" enabled. Because it is
a fresh signing key, it installs as a new app rather than an update over a
Play-Store copy.

**iOS** is resigned with your local identity. An **Apple Development** certificate
is a *development* signature: the resulting IPA installs through a sideload tool
(AltStore, Sideloadly) or onto a device registered to that developer account with
a matching provisioning profile. It will **not** install straight from Safari on
stock iOS — that needs a distribution certificate and profile, which a free or
personal Apple ID does not grant. The patcher does the best signing your machine
is capable of and states this in the UI.

## Layout

```
backend/
  server.py    aiohttp app: inspect, patch, download, capabilities
  ios.py       IPA: plist edits + codesign
  android.py   APK: apktool decode/build + zipalign + apksigner
web/           Vite + React + Tailwind + shadcn/ui frontend
work/          scratch (uploads, decode dirs, keystore)
out/           patched builds served for download
```

## Deploying (Android-only) on Fly.io

The Android toolchain runs on Linux, so the whole service can run in a container.
iOS signing needs macOS and is unavailable in this container; the UI reports that
and only offers Android there.

The image bundles a JDK, apktool, the Android build-tools (apksigner, zipalign)
and the built frontend. The aiohttp server serves both the API and the UI.

```bash
brew install flyctl        # or curl -L https://fly.io/install.sh | sh
fly auth login
fly launch --copy-config --no-deploy   # uses the bundled fly.toml
fly deploy
```

The first build downloads the Android build-tools, so it takes a few minutes.
Give the machine at least 1 GB of memory; apktool needs the headroom on larger
APKs. After deploy, `fly open` shows the patcher at its public https URL.

To run the same image anywhere else with Docker:

```bash
docker build -t wwpatcher .
docker run -p 8080:8080 wwpatcher
```
