from __future__ import annotations

import asyncio
import os
import secrets
import time
import traceback

from aiohttp import web

import android
import ios

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")
OUT = os.path.join(ROOT, "out")
WEB_DIST = os.path.join(ROOT, "web", "dist")
UPLOAD_LIMIT = 300 * 1024 * 1024

os.makedirs(WORK, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

_jobs: dict[str, dict] = {}


def _detect_platform(filename: str) -> str | None:
    lower = filename.lower()
    if lower.endswith(".ipa"):
        return "ios"
    if lower.endswith(".apk"):
        return "android"
    return None


async def _save_upload(request: web.Request) -> tuple[str, str]:
    reader = await request.multipart()
    field = await reader.next()
    if field is None or field.name != "file":
        raise web.HTTPBadRequest(text="expected a file field")
    filename = os.path.basename(field.filename or "upload")
    platform = _detect_platform(filename)
    if platform is None:
        raise web.HTTPBadRequest(text="file must be an .apk or .ipa")
    dest = os.path.join(WORK, f"in_{secrets.token_hex(6)}_{filename}")
    size = 0
    with open(dest, "wb") as fh:
        while True:
            chunk = await field.read_chunk()
            if not chunk:
                break
            size += len(chunk)
            if size > UPLOAD_LIMIT:
                fh.close()
                os.remove(dest)
                raise web.HTTPRequestEntityTooLarge(
                    max_size=UPLOAD_LIMIT, actual_size=size)
            fh.write(chunk)
    return dest, platform


def _module(platform: str):
    return ios if platform == "ios" else android


async def inspect(request: web.Request) -> web.Response:
    path, platform = await _save_upload(request)
    try:
        info = await asyncio.to_thread(_module(platform).inspect, path, WORK)
    finally:
        pass
    job = secrets.token_hex(8)
    _jobs[job] = {"input": path, "platform": platform, "created": time.time()}
    info["job"] = job
    return web.json_response(info)


async def patch(request: web.Request) -> web.Response:
    body = await request.json()
    job = body.get("job")
    meta = _jobs.get(job)
    if not meta:
        raise web.HTTPBadRequest(text="unknown or expired job; inspect a file first")
    platform = meta["platform"]
    module = _module(platform)
    ext = "ipa" if platform == "ios" else "apk"
    out_name = f"WWR_patched_{secrets.token_hex(4)}.{ext}"
    out_path = os.path.join(OUT, out_name)
    log_lines: list[str] = []

    def log(msg):
        log_lines.append(msg)

    kwargs = dict(
        launching_url=(body.get("launchingUrl") or "").strip() or None,
        app_name=(body.get("appName") or "").strip() or None,
        version=(body.get("version") or "").strip() or None,
        build=(body.get("build") or "").strip() or None,
        resign=body.get("resign", True),
        log=log,
    )
    if platform == "ios":
        if body.get("bundleId"):
            kwargs["bundle_id"] = body["bundleId"].strip()
    else:
        if body.get("package"):
            kwargs["package"] = body["package"].strip()

    try:
        result = await asyncio.to_thread(
            module.patch, meta["input"], out_path, WORK, **kwargs)
    except (ios.PatchError, android.PatchError) as ex:
        return web.json_response({"error": str(ex), "log": log_lines}, status=400)
    except Exception as ex:
        traceback.print_exc()
        return web.json_response(
            {"error": f"{type(ex).__name__}: {ex}", "log": log_lines}, status=500)

    result["log"] = log_lines
    result["download"] = "/api/download/" + out_name
    return web.json_response(result)


async def download(request: web.Request) -> web.Response:
    name = os.path.basename(request.match_info["name"])
    path = os.path.join(OUT, name)
    if not os.path.exists(path):
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers={
        "Content-Disposition": f'attachment; filename="{name}"'})


async def capabilities(request: web.Request) -> web.Response:
    return web.json_response({
        "ios": {"available": bool(ios._signing_identity()),
                "identity": ios._signing_identity()},
        "android": android.tools_available(),
    })


async def index(request: web.Request) -> web.Response:
    page = os.path.join(WEB_DIST, "index.html")
    if os.path.exists(page):
        return web.FileResponse(page)
    return web.Response(
        text="Frontend not built. Run `npm install && npm run build` in web/.",
        content_type="text/plain")


def build_app() -> web.Application:
    app = web.Application(client_max_size=UPLOAD_LIMIT)
    app.router.add_get("/api/capabilities", capabilities)
    app.router.add_post("/api/inspect", inspect)
    app.router.add_post("/api/patch", patch)
    app.router.add_get("/api/download/{name}", download)
    app.router.add_get("/", index)
    if os.path.isdir(WEB_DIST):
        app.router.add_static("/assets/", os.path.join(WEB_DIST, "assets"))
    return app


def main():
    port = int(os.environ.get("PORT", 8090))
    print(f"WWR patcher on http://127.0.0.1:{port}")
    web.run_app(build_app(), host="0.0.0.0", port=port, print=None)


if __name__ == "__main__":
    main()
