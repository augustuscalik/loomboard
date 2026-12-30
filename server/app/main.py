import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import api, auth, board, claude, config, db, files, history, i18n, live, push, ratelimit, symbols

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data: blob:; "
       "connect-src 'self'; manifest-src 'self'; worker-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")


OPEN = ("/api/saglik", "/api/ayar")  # open even when locked: the health check and the settings the lock screen reads


@asynccontextmanager
async def lifespan(app):
    app.state.db = await db.connect()
    app.state.hub = live.Hub()
    checker = asyncio.create_task(claude.verify_loop())
    reminder = asyncio.create_task(push.remind_loop(app)) if os.environ.get("REMINDERS", "1") != "0" else None
    yield
    checker.cancel()
    if reminder:
        reminder.cancel()
    for task in list(claude.running.values()):  # Claude replies still in progress
        task.cancel()
    await app.state.db.close()


app = FastAPI(title="Loomboard", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


MAX_BODY = 8 * 1024 * 1024


def slow():
    return JSONResponse({"detail": i18n.t("Too many requests. Try again in a minute.")}, 429, {"Retry-After": "60"})


def refuse(request: Request):
    """Returns the response if the request must be turned away without processing."""
    path, ip = request.url.path, ratelimit.addr(request)
    if not ratelimit.hit(ip, "hepsi") or (path.startswith("/auth/") and not ratelimit.hit(ip, "giris")):
        return slow()
    if path.startswith("/api/") and path not in OPEN and ratelimit.over(ip, "girissiz") and not request.cookies.get(auth.SESSION):
        return slow()
    if request.method not in ("GET", "HEAD"):
        if request.headers.get("origin") != config.PUBLIC_URL:
            return JSONResponse({"detail": i18n.t("Invalid origin.")}, 403)
        size = request.headers.get("content-length", "")
        if "chunked" in request.headers.get("transfer-encoding", "").lower() or (size and (not size.isdigit() or int(size) > MAX_BODY)):
            return JSONResponse({"detail": i18n.t("Request too large.")}, 413)
    if path.startswith(("/api/", "/auth/")) and path not in OPEN and claude.state() != "ok":  # without a Claude key no endpoint works
        return JSONResponse({"detail": claude.lock_text(claude.state()), "kilit": claude.state()}, 503)
    return None


@app.middleware("http")
async def guard(request: Request, call_next):
    i18n.cur.set(i18n.pick(request.cookies.get("dil"), request.headers.get("accept-language")))
    resp = refuse(request) or await call_next(request)
    path = request.url.path
    if resp.status_code == 401:  # attempt without a session: counted per address
        ratelimit.hit(ratelimit.addr(request), "girissiz")
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    private = path.startswith(("/api/", "/auth/"))
    if request.method == "GET" and resp.status_code == 200 and "/dosyalar/" in path:
        # A photo never changes (its id is random); it is cached in the person's own browser and not downloaded again on every refresh.
        resp.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    else:
        resp.headers["Cache-Control"] = "no-store" if private else "no-cache"
    return resp


app.include_router(auth.router)
app.include_router(api.router)
app.include_router(board.router)
app.include_router(history.router)
app.include_router(claude.router)
app.include_router(files.router)
app.include_router(push.router)
app.include_router(symbols.router)
app.include_router(live.router)
app.mount("/", StaticFiles(directory=config.WEB_DIR, html=True))
