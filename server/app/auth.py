"""Google OpenID Connect sign-in and server-side sessions."""
import base64
import hashlib
import hmac
import logging
import secrets
import time
from typing import Annotated
from urllib.parse import urlencode

import asyncpg
import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from . import common, config
from .i18n import t

log = logging.getLogger("pano.auth")
router = APIRouter()

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]

# __Host- prefix: this host only, HTTPS only, cannot be overwritten from a subdomain.
SESSION = "__Host-oturum"
FLOW = "__Host-giris"
_jwks: dict = {"at": 0.0, "keys": {}}
DENIED_PER_HOUR = 30


def digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


async def user_for(db, token: str | None):
    if not token:
        return None
    return await db.fetchrow(
        """SELECT u.id, u.email, u.name, u.is_admin, u.lang FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token_hash = $1 AND s.expires_at > now() AND u.active""",
        digest(token),
    )


async def current_user(request: Request):
    user = await user_for(request.app.state.db, request.cookies.get(SESSION))
    if not user:
        raise HTTPException(401, t("You need to sign in."))
    return user


User = Annotated[asyncpg.Record, Depends(current_user)]


async def new_session(db, user_id) -> str:
    token = secrets.token_urlsafe(32)
    await db.execute("DELETE FROM sessions WHERE expires_at < now()")
    await db.execute(
        "INSERT INTO sessions VALUES ($1, $2, now() + make_interval(days => $3))",
        digest(token), user_id, config.SESSION_DAYS,
    )
    return token


def _cookie(resp: Response, name: str, value: str, max_age: int):
    resp.set_cookie(name, value, max_age=max_age, path="/", secure=True, httponly=True, samesite="lax")


def _drop(resp: Response, name: str):
    resp.delete_cookie(name, path="/", secure=True, httponly=True, samesite="lax")


def _fail(code: str):
    resp = RedirectResponse(f"/?hata={code}", 303)
    _drop(resp, FLOW)
    return resp


async def _signing_key(client: httpx.AsyncClient, kid: str):
    age = time.monotonic() - _jwks["at"]
    if not _jwks["at"] or age > 3600 or (kid not in _jwks["keys"] and age > 30):
        r = await client.get(JWKS_URL)
        r.raise_for_status()
        _jwks["keys"] = {k.key_id: k for k in jwt.PyJWKSet.from_dict(r.json()).keys}
        _jwks["at"] = time.monotonic()
    key = _jwks["keys"].get(kid)
    if not key:
        raise jwt.InvalidTokenError("unknown signing key")
    return key.key


@router.get("/auth/google/login")
async def login():
    if not (config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET):
        return _fail("ayar")
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    challenge = base64.urlsafe_b64encode(digest(verifier)).rstrip(b"=").decode()
    resp = RedirectResponse(AUTH_URL + "?" + urlencode({
        "client_id": config.GOOGLE_CLIENT_ID,
        "redirect_uri": config.PUBLIC_URL + "/auth/google/callback",
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }), 303)
    _cookie(resp, FLOW, f"{state}.{nonce}.{verifier}", 600)
    return resp


@router.get("/auth/google/callback")
async def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    parts = request.cookies.get(FLOW, "").split(".")
    if len(parts) != 3 or not hmac.compare_digest(parts[0].encode(), state.encode()):
        return _fail("durum")
    if error or not code:
        return _fail("vazgecildi")
    _, nonce, verifier = parts
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(TOKEN_URL, data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": config.GOOGLE_CLIENT_ID,
                "client_secret": config.GOOGLE_CLIENT_SECRET,
                "redirect_uri": config.PUBLIC_URL + "/auth/google/callback",
                "code_verifier": verifier,
            })
            if r.status_code != 200:
                # Log only Google's error code, not the body.
                try:
                    reason = r.json().get("error")
                except ValueError:
                    reason = "?"
                log.warning("Google code exchange rejected: %s %s", r.status_code, reason)
                return _fail("google")
            token = r.json()["id_token"]
            key = await _signing_key(client, jwt.get_unverified_header(token).get("kid", ""))
        claims = jwt.decode(
            token, key, algorithms=["RS256"], audience=config.GOOGLE_CLIENT_ID, issuer=ISSUERS,
            leeway=30, options={"require": ["exp", "iat", "aud", "iss", "sub"]},
        )
    except (httpx.HTTPError, jwt.PyJWTError, KeyError, ValueError) as e:
        log.warning("Google sign-in could not be verified: %s", type(e).__name__)
        return _fail("google")
    if not hmac.compare_digest(str(claims.get("nonce", "")).encode(), nonce.encode()):
        return _fail("durum")
    if claims.get("email_verified") is not True:
        return _fail("eposta")

    db = request.app.state.db
    # On first sign-in the Google account (sub) is bound to the email; afterwards another account cannot sign in with the same email.
    user_id = await db.fetchval(
        """UPDATE users SET google_sub = $2
           WHERE email = $1 AND active AND (google_sub IS NULL OR google_sub = $2)
             AND NOT EXISTS (SELECT 1 FROM users o WHERE o.google_sub = $2 AND o.email <> $1)
           RETURNING id""",
        str(claims.get("email", "")).lower(), claims["sub"],
    )
    if not user_id:
        # Repeated attempts with unauthorized accounts must not fill the history: at most 30 entries per hour.
        recent = await db.fetchval("SELECT count(*) FROM audit WHERE action = 'giris_red' AND at > $1", common.now_ms() - 3600_000)
        if recent >= DENIED_PER_HOUR:
            return _fail("izin")
        await common.log(db, {"id": None, "name": str(claims.get("email", "")).lower()[:120]}, "giris_red", None, "oturum")
        return _fail("izin")
    await common.log(db, {"id": user_id, "name": await db.fetchval("SELECT name FROM users WHERE id=$1", user_id)}, "giris", None, "oturum")
    resp = RedirectResponse("/", 303)
    _drop(resp, FLOW)
    _cookie(resp, SESSION, await new_session(db, user_id), config.SESSION_DAYS * 86400)
    return resp


@router.post("/auth/cikis", status_code=204)
async def logout(request: Request):
    token = request.cookies.get(SESSION)
    if token:
        user = await user_for(request.app.state.db, token)
        if user:
            await common.log(request.app.state.db, user, "cikis", None, "oturum")
        await request.app.state.db.execute("DELETE FROM sessions WHERE token_hash = $1", digest(token))
        await request.app.state.hub.close_token(digest(token))
    resp = Response(status_code=204)
    _drop(resp, SESSION)
    return resp
