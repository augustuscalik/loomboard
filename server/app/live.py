"""Live updates. Connections are kept in memory: the application must run as a single process (worker)."""
import asyncio
import json
from collections import defaultdict

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from . import auth, config

router = APIRouter()
CHECK_SECONDS = 60


class Hub:
    def __init__(self):
        self.socks: dict[WebSocket, tuple] = {}  # ws -> (user_id, token_hash)
        self.order = defaultdict(asyncio.Lock)  # per project: keeps the read-then-send order intact
        self.hidden: set[WebSocket] = set()  # those whose tab is in the background: they get notifications

    def watching(self, user_id) -> bool:
        """Whether the person has a page open in the foreground."""
        return any(u == user_id and w not in self.hidden for w, (u, _) in self.socks.items())

    async def _send(self, ws, text):
        try:
            await asyncio.wait_for(ws.send_text(text), 5)
        except Exception:  # disconnected or stuck client: it syncs when it reconnects
            self.socks.pop(ws, None)
            self.hidden.discard(ws)
            await self._close(ws, 1011)

    async def _close(self, ws, code):
        try:
            await asyncio.wait_for(ws.close(code), 5)
        except Exception:
            pass

    async def to_users(self, user_ids, event: dict):
        ids, text = set(user_ids), json.dumps(event, ensure_ascii=False)
        await asyncio.gather(*(self._send(w, text) for w, (u, _) in list(self.socks.items()) if u in ids))

    async def to_project(self, db, pid: str, event: dict):
        # Membership is read from the database on every publish; nothing goes to a removed person.
        rows = await db.fetch("SELECT user_id FROM members WHERE project_id = $1", pid)
        await self.to_users([r["user_id"] for r in rows], event)

    async def _close_where(self, match):
        hit = [w for w, v in self.socks.items() if match(v)]
        for w in hit:
            self.socks.pop(w, None)
        await asyncio.gather(*(self._close(w, 4401) for w in hit))

    async def close_token(self, token_hash):
        await self._close_where(lambda v: v[1] == token_hash)

    async def close_user(self, user_id):
        await self._close_where(lambda v: v[0] == user_id)


@router.websocket("/ws")
async def ws(sock: WebSocket):
    db, hub = sock.app.state.db, sock.app.state.hub
    token = sock.cookies.get(auth.SESSION)
    # The browser does no origin check on WebSocket; we check Origin ourselves.
    from . import claude, ratelimit
    if not ratelimit.hit(ratelimit.addr(sock), "soket") or claude.state() != "ok" or sock.headers.get("origin") != config.PUBLIC_URL or not await auth.user_for(db, token):
        await sock.close(1008)
        return
    await sock.accept()
    user = await auth.user_for(db, token)
    if not user:
        await sock.close(4401)
        return
    hub.socks[sock] = (user["id"], auth.digest(token))
    try:
        await sock.send_text('{"t":"hazir"}')
        while True:
            try:
                said = await asyncio.wait_for(sock.receive_text(), CHECK_SECONDS)
                (hub.hidden.add if said == "h" else hub.hidden.discard)(sock)  # "h": tab in the background, anything else: in the foreground
            except asyncio.TimeoutError:
                pass
            if not await auth.user_for(db, token):
                await sock.close(4401)
                return
    except (WebSocketDisconnect, RuntimeError, KeyError):
        pass
    finally:
        hub.socks.pop(sock, None)
        hub.hidden.discard(sock)
