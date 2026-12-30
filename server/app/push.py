"""Web push notifications: announce a new message while the app is closed or in the background.

The signing key (VAPID) is generated when first needed and kept in the database. The notification content is
encrypted with the browser's key; the push service in between (Google, Apple, Mozilla) cannot see the text.
"""
import asyncio
import base64
import json
import logging
from typing import Annotated
from urllib.parse import urlparse

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, StringConstraints
from pywebpush import WebPushException, webpush

from . import auth, config
from .auth import User
from .i18n import t
from .common import now_ms

logger = logging.getLogger("pano.push")
router = APIRouter(prefix="/api/bildirim")
# The server sends requests only to known push services (it never blindly goes to an address given by the user).
HOSTS = ("fcm.googleapis.com", ".push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")
MAX_PER_USER = 10
tasks: set[asyncio.Task] = set()
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
Key = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{16,200}$")]


def allowed(endpoint: str) -> bool:
    u = urlparse(endpoint)
    host = u.hostname or ""
    return u.scheme == "https" and u.port in (None, 443) and any(host == h or (h[0] == "." and host.endswith(h)) for h in HOSTS)


async def keys(db) -> dict:
    """{"private", "public"}: generated if missing. Even if two requests arrive at once, a single key remains."""
    k = await db.fetchval("SELECT value FROM settings WHERE key='vapid'")
    if not k:
        p = ec.generate_private_key(ec.SECP256R1())
        new = {"private": b64(p.private_numbers().private_value.to_bytes(32, "big")),
               "public": b64(p.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))}
        await db.execute("INSERT INTO settings (key, value) VALUES ('vapid', $1) ON CONFLICT DO NOTHING", new)
        k = await db.fetchval("SELECT value FROM settings WHERE key='vapid'")
    return k


class Sub(BaseModel):
    endpoint: Annotated[str, StringConstraints(max_length=1000)]
    p256dh: Key
    auth: Key


class Gone(BaseModel):
    endpoint: Annotated[str, StringConstraints(max_length=1000)]


@router.get("")
async def public_key(request: Request, user: User):
    return {"key": (await keys(request.app.state.db))["public"]}


@router.post("", status_code=204)
async def subscribe(request: Request, user: User, body: Sub):
    if not allowed(body.endpoint):
        raise HTTPException(400, t("This browser's notification service is not supported."))
    db = request.app.state.db
    async with db.acquire() as con, con.transaction():
        await con.execute(
            """INSERT INTO push_subs (endpoint,user_id,session,p256dh,auth,at) VALUES ($1,$2,$3,$4,$5,$6)
               ON CONFLICT (endpoint) DO UPDATE SET user_id=$2, session=$3, p256dh=$4, auth=$5, at=$6""",
            body.endpoint, user["id"], auth.digest(request.cookies.get(auth.SESSION)), body.p256dh, body.auth, now_ms())
        await con.execute("""DELETE FROM push_subs WHERE user_id=$1 AND endpoint NOT IN
                             (SELECT endpoint FROM push_subs WHERE user_id=$1 ORDER BY at DESC LIMIT $2)""", user["id"], MAX_PER_USER)


@router.delete("", status_code=204)
async def unsubscribe(request: Request, user: User, body: Gone):
    await request.app.state.db.execute("DELETE FROM push_subs WHERE endpoint=$1 AND user_id=$2", body.endpoint, user["id"])


def deliver(sub: dict, payload: str, private: str) -> int:
    """Sends a single notification, returns the HTTP status (0: unreachable). Blocks; called in a thread."""
    try:
        webpush({"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}}, payload,
                vapid_private_key=private, vapid_claims={"sub": config.PUBLIC_URL}, ttl=86400, timeout=10)
        return 201
    except WebPushException as e:
        return e.response.status_code if e.response is not None else 0
    except Exception:  # network error or a broken subscription key: a lost notification must not affect the app
        logger.exception("notification could not be sent")
        return 0


async def send(app, pid: str, skip_user, title, body, only=None, always=False):
    """Notifies the project members who are not looking at the app right now. only: just that person. always: even if they are looking.
    title, body: plain text, or a function that takes a language code and returns text (translated text is written in each recipient's own language)."""
    db, hub = app.state.db, app.state.hub
    rows = await db.fetch(
        """SELECT p.endpoint, p.p256dh, p.auth, p.user_id, u.lang FROM push_subs p JOIN users u ON u.id = p.user_id
           JOIN members m ON m.user_id = p.user_id AND m.project_id = $1
           JOIN sessions s ON s.token_hash = p.session AND s.expires_at > now()
           WHERE p.user_id IS DISTINCT FROM $2 AND ($3::text IS NULL OR p.user_id::text = $3)""", pid, skip_user, only and str(only))
    rows = [r for r in rows if always or not hub.watching(r["user_id"])]
    if not rows:
        return
    private = (await keys(db))["private"]
    text = lambda x, r: x(r["lang"] or config.LANG) if callable(x) else x
    payload = lambda r: json.dumps({"title": text(title, r)[:80], "body": text(body, r)[:160], "pid": pid}, ensure_ascii=False)
    codes = await asyncio.gather(*(asyncio.to_thread(deliver, dict(r), payload(r), private) for r in rows))
    dead = [r["endpoint"] for r, c in zip(rows, codes) if c in (404, 410)]  # the browser cancelled the subscription
    if dead:
        await db.execute("DELETE FROM push_subs WHERE endpoint = ANY($1::text[])", dead)


def notify(app, pid, skip_user, title, body, only=None):
    """Sends in the background: the message author does not wait."""
    async def run():
        try:
            await send(app, pid, skip_user, title, body, only)
        except Exception:
            logger.exception("notification could not be sent")
    task = asyncio.create_task(run())
    tasks.add(task)
    task.add_done_callback(tasks.discard)


# ---- due date reminder ----
CHECK_EVERY = 600


def local_now():
    """Now in the configured time zone (TIMEZONE), whatever the server's own zone is."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    try:
        return datetime.now(ZoneInfo(config.TIMEZONE))
    except Exception:  # unknown zone name or no tz database
        return datetime.now(timezone.utc)


async def remind(app, today: str | None = None) -> int:
    """Announces unfinished tasks that are due today or overdue, once (per task and date). Returns the number of tasks sent."""
    db, today = app.state.db, today or local_now().strftime("%Y-%m-%d")
    rows = await db.fetch(
        """SELECT r.project_id, r.id, r.data, p.name FROM records r JOIN projects p ON p.id = r.project_id AND NOT p.archived
           WHERE r.kind = 'tasks' AND coalesce(r.data->>'due','') <> '' AND r.data->>'due' <= $1 AND coalesce(r.data->>'status','todo') <> 'done'
             AND NOT EXISTS (SELECT 1 FROM reminders x WHERE x.project_id = r.project_id AND x.task_id = r.id AND x.due = r.data->>'due')""", today)
    for r in rows:
        d = r["data"]
        await db.execute("INSERT INTO reminders (project_id, task_id, due, at) VALUES ($1,$2,$3,$4) ON CONFLICT DO NOTHING", r["project_id"], r["id"], d["due"], now_ms())
        key, title = "Past due: {title}" if d["due"] < today else "Due today: {title}", d.get("title", "")
        await send(app, r["project_id"], None, r["name"], lambda lang, key=key, title=title: t(key, lang=lang, title=title), d.get("assignee") or None, True)
    return len(rows)


async def remind_loop(app):
    while True:
        try:
            if local_now().hour >= config.REMINDER_HOUR:
                await remind(app)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("reminder could not be sent")
        await asyncio.sleep(CHECK_EVERY)
