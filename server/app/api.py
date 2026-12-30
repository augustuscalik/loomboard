"""Projects, membership, chat and the allowlist."""
import re
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, StringConstraints, model_validator

from . import config, files, i18n, push
from .auth import User
from .common import Status, admin_only, diff, log, now_ms, owner_only, role_in

router = APIRouter(prefix="/api")
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Email = Annotated[str, StringConstraints(
    strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]

PROJECT_SQL = """
SELECT p.*, (SELECT json_agg(json_build_object('id', u.id, 'name', u.name, 'role', m.role) ORDER BY m.role DESC, u.name)
             FROM members m JOIN users u ON u.id = m.user_id WHERE m.project_id = p.id)::jsonb AS members,
  (SELECT json_agg(json_build_object('id', s.id, 'name', s.data->>'name', 'status', coalesce(s.data->>'status', 'active'),
      'done', (SELECT count(*) FROM records t WHERE t.project_id = p.id AND t.kind = 'tasks' AND t.data->>'sub' = s.id AND t.data->>'status' = 'done'),
      'total', (SELECT count(*) FROM records t WHERE t.project_id = p.id AND t.kind = 'tasks' AND t.data->>'sub' = s.id)) ORDER BY s.at, s.id)
   FROM records s WHERE s.project_id = p.id AND s.kind = 'subs')::jsonb AS subs,
  (SELECT json_build_object('done', count(*) FILTER (WHERE data->>'status' = 'done'), 'total', count(*))
   FROM records WHERE project_id = p.id AND kind = 'tasks')::jsonb AS tasks
FROM projects p """
MSG_SQL = """
SELECT m.*, u.name AS author FROM messages m LEFT JOIN users u ON u.id = m.author_id """


def project_out(r):
    return {"id": r["id"], "name": r["name"], "desc": r["descr"], "rules": r["rules"], "archived": r["archived"],
            "last": r["last_text"], "lastAt": r["last_at"], "at": r["at"], "version": r["version"],
            "members": r["members"] or [], "status": r["status"], "subs": r["subs"] or [], "tasks": r["tasks"]}


def msg_out(r):
    return {"id": r["id"], "seq": r["seq"], "at": r["at"], "role": r["role"], "text": r["text"],
            "authorId": str(r["author_id"]) if r["author_id"] else None, "author": r["author"],
            "acts": r["extra"].get("acts", []), "src": r["extra"].get("src", []),
            "img": [i for i in r["extra"].get("img", []) if isinstance(i, str)], "asker": r["extra"].get("asker"),
            "edited": r["extra"].get("edited"), "re": r["extra"].get("re"), "pin": r["extra"].get("pin"),
            "react": r["extra"].get("react") or {}}


async def push_project(app, pid):
    """Publishes the project's current state to its members. Lock: so two publishes cannot interleave and the older one go out last."""
    db, hub = app.state.db, app.state.hub
    async with hub.order[pid]:
        row = await db.fetchrow(PROJECT_SQL + "WHERE p.id = $1", pid)
        if not row:
            return None
        p = project_out(row)
        await hub.to_project(db, pid, {"t": "project", "project": p})
    return p


def preview(author, text, lang=None):
    return f"{author}: {re.sub(r'[*#`\s]+', ' ', text).strip()[:90] or i18n.t('Photo', lang=lang)}"


@router.get("/saglik")
async def health(request: Request):
    await request.app.state.db.fetchval("SELECT 1")
    return {"ok": True}


@router.get("/ayar")
async def settings():
    from . import claude
    s = claude.state()
    return {"google": bool(config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET), "claude": s, "kilit": claude.lock_text(s)}


@router.get("/ben")
async def me(request: Request, user: User):
    if user["lang"] != i18n.lang():  # the person's language: notifications go out in it
        await request.app.state.db.execute("UPDATE users SET lang = $1 WHERE id = $2", i18n.lang(), user["id"])
    return {"id": str(user["id"]), "email": user["email"], "name": user["name"], "admin": user["is_admin"],
            "claude": bool(config.ANTHROPIC_API_KEY)}


# ---- projects ----
class ProjectIn(BaseModel):
    name: Name
    desc: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    rules: Annotated[str, StringConstraints(strip_whitespace=True, max_length=8000)] = ""


class ProjectEdit(ProjectIn):
    archived: bool
    version: int
    status: Status | None = None  # unchanged if not given


@router.get("/projeler")
async def projects(request: Request, user: User):
    db = request.app.state.db
    read = {r["project_id"]: r["read_at"] for r in await db.fetch("SELECT project_id, read_at FROM members WHERE user_id = $1", user["id"])}
    rows = await db.fetch(PROJECT_SQL + "WHERE p.id = ANY($1::text[])", list(read))
    # readAt is per person; it is not in the live "project" event, the client keeps its own value.
    return [{**project_out(r), "readAt": read[r["id"]]} for r in rows]


@router.post("/projeler", status_code=201)
async def create_project(request: Request, user: User, body: ProjectIn):
    pid, t = uuid4().hex[:16], now_ms()
    async with request.app.state.db.acquire() as con, con.transaction():
        await con.execute("INSERT INTO projects (id, name, descr, rules, at, last_at) VALUES ($1,$2,$3,$4,$5,$5)",
                          pid, body.name, body.desc, body.rules, t)
        await con.execute("INSERT INTO members (project_id, user_id, role, read_at) VALUES ($1, $2, 'owner', $3)", pid, user["id"], t)
        await log(con, user, "ekle", pid, "proje", pid, body.name)
    return await push_project(request.app, pid)


@router.put("/projeler/{pid}")
async def edit_project(request: Request, user: User, pid: str, body: ProjectEdit):
    db = request.app.state.db
    role = await role_in(db, pid, user)
    if role != "owner" and body.archived != await db.fetchval("SELECT archived FROM projects WHERE id = $1", pid):
        raise HTTPException(403, i18n.t("Only the owner can archive the project."))
    async with db.acquire() as con, con.transaction():
        old = await con.fetchrow("SELECT * FROM projects WHERE id=$1 FOR UPDATE", pid)
        if old["version"] != body.version:
            raise HTTPException(409, i18n.t("The project has changed in the meantime. Close the window and open it again."))
        status = body.status or old["status"]
        await con.execute("""UPDATE projects SET name=$2, descr=$3, rules=$4, archived=$5, status=$6, version=version+1 WHERE id=$1""",
                          pid, body.name, body.desc, body.rules, body.archived, status)
        changed = diff({"name": old["name"], "desc": old["descr"], "rules": old["rules"], "archived": old["archived"], "status": old["status"]},
                              {"name": body.name, "desc": body.desc, "rules": body.rules, "archived": body.archived, "status": status})
        if changed:
            await log(con, user, "degis", pid, "proje", pid, body.name, changed)
    return await push_project(request.app, pid)


@router.delete("/projeler/{pid}", status_code=204)
async def delete_project(request: Request, user: User, pid: str):
    """Permanent deletion. To avoid accidents, only an archived project can be deleted."""
    db = request.app.state.db
    await owner_only(db, pid, user)
    async with db.acquire() as con, con.transaction():
        p = await con.fetchrow("SELECT name, archived FROM projects WHERE id=$1 FOR UPDATE", pid)
        if not p["archived"]:
            raise HTTPException(400, i18n.t("Archive the project first, then you can delete it."))
        ids = [r["user_id"] for r in await con.fetch("SELECT user_id FROM members WHERE project_id=$1", pid)]
        fids = [r["id"] for r in await con.fetch("SELECT id FROM files WHERE project_id=$1", pid)]
        await con.execute("DELETE FROM projects WHERE id=$1", pid)
        await log(con, user, "sil", None, "proje", pid, p["name"])  # the project is gone: the entry stays in the admin history
    files.unlink(fids)
    await request.app.state.hub.to_users(ids, {"t": "project_gone", "id": pid, "deleted": True})


@router.post("/projeler/{pid}/okundu")
async def mark_read(request: Request, user: User, pid: str):
    """I have seen the chat. The mark on the person's other devices is cleared too."""
    db = request.app.state.db
    await role_in(db, pid, user)
    t = await db.fetchval("""UPDATE members m SET read_at = p.last_at FROM projects p
                             WHERE p.id = m.project_id AND m.project_id = $1 AND m.user_id = $2 RETURNING m.read_at""", pid, user["id"])
    await request.app.state.hub.to_users([user["id"]], {"t": "read", "pid": pid, "readAt": t})
    return {"readAt": t}


# ---- membership ----
@router.get("/kisiler")
async def people(request: Request, user: User):
    rows = await request.app.state.db.fetch("SELECT id, name FROM users WHERE active ORDER BY name")
    return [{"id": str(r["id"]), "name": r["name"]} for r in rows]


@router.put("/projeler/{pid}/uyeler/{uid}")
async def add_member(request: Request, user: User, pid: str, uid: UUID):
    db = request.app.state.db
    await owner_only(db, pid, user)
    name = await db.fetchval("SELECT name FROM users WHERE id = $1 AND active", uid)
    if not name:
        raise HTTPException(404, i18n.t("Person not found."))
    async with db.acquire() as con, con.transaction():
        if await con.fetchval("INSERT INTO members VALUES ($1, $2, 'member') ON CONFLICT DO NOTHING RETURNING 1", pid, uid):
            await log(con, user, "ekle", pid, "uye", str(uid), name)
    return await push_project(request.app, pid)


@router.delete("/projeler/{pid}/uyeler/{uid}")
async def remove_member(request: Request, user: User, pid: str, uid: UUID):
    db = request.app.state.db
    await owner_only(db, pid, user)
    async with db.acquire() as con, con.transaction():
        gone = await con.fetchval(
            "DELETE FROM members WHERE project_id=$1 AND user_id=$2 AND role <> 'owner' RETURNING 1", pid, uid)
        if gone:
            await log(con, user, "sil", pid, "uye", str(uid), await con.fetchval("SELECT name FROM users WHERE id=$1", uid))
    if not gone:
        raise HTTPException(400, i18n.t("This person cannot be removed from the project."))
    await request.app.state.hub.to_users([uid], {"t": "project_gone", "id": pid})
    return await push_project(request.app, pid)


# ---- chat ----
class MessageIn(BaseModel):
    id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{8,64}$")]  # generated by the client: a resend does not create a duplicate
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20000)]
    img: Annotated[list[Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]], Field(max_length=4)] = []  # photos uploaded beforehand
    ask: bool = False          # Claude should answer
    board: str | None = None   # the drawing open on the asker's screen
    web: bool = False          # Claude should search the web too (implies asking Claude)
    re: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")] | None = None  # the message being replied to

    @model_validator(mode="after")
    def not_empty(self):
        if not self.text and not self.img:
            raise ValueError(i18n.t("empty message"))
        return self


@router.get("/projeler/{pid}/mesajlar")
async def messages(request: Request, user: User, pid: str, at: int | None = None, seq: int | None = None,
                   limit: Annotated[int, Query(ge=1, le=200)] = 100):
    db = request.app.state.db
    await role_in(db, pid, user)
    rows = await db.fetch(
        MSG_SQL + """WHERE m.project_id = $1 AND ($2::bigint IS NULL OR (m.at, m.seq) < ($2, $3::bigint))
                     ORDER BY m.at DESC, m.seq DESC LIMIT $4""", pid, at, seq or 0, limit + 1)
    pins = await db.fetch(MSG_SQL + "WHERE m.project_id = $1 AND m.extra ? 'pin' ORDER BY m.at, m.seq", pid)
    return {"msgs": [msg_out(r) for r in reversed(rows[:limit])], "more": len(rows) > limit, "pins": [msg_out(r) for r in pins]}


@router.post("/projeler/{pid}/mesajlar", status_code=201)
async def send(request: Request, user: User, pid: str, body: MessageIn):
    db, hub = request.app.state.db, request.app.state.hub
    await role_in(db, pid, user)
    async with db.acquire() as con, con.transaction():
        # Lock the project row: so the order of messages written at the same time and the "last message" stay consistent.
        last = await con.fetchval("SELECT last_at FROM projects WHERE id = $1 FOR UPDATE", pid)
        t = max(now_ms(), last)
        extra = {"img": body.img} if body.img else {}
        if body.re:  # a summary of the replied-to message is copied: it shows even if the original is deleted or not loaded on screen
            src = await con.fetchrow(MSG_SQL + "WHERE m.project_id=$1 AND m.id=$2", pid, body.re)
            if src:
                extra["re"] = {"id": src["id"], "who": "Claude" if src["role"] == "claude" else src["author"] or i18n.t("Old record"),
                               "text": re.sub(r"[*#`\s]+", " ", src["text"]).strip()[:140] or i18n.t("Photo")}
        new = await con.fetchval(
            """INSERT INTO messages (project_id, id, author_id, role, text, at, extra) VALUES ($1,$2,$3,'user',$4,$5,$6)
               ON CONFLICT DO NOTHING RETURNING seq""", pid, body.id, user["id"], body.text, t, extra)
        if new and body.img:  # the photo must have been uploaded to this project, by this person, and not attached to another message
            got = await con.fetch("""UPDATE files SET message_id=$3 WHERE project_id=$1 AND id = ANY($2::text[]) AND message_id IS NULL
                                     AND created_by=$4 RETURNING id""", pid, body.img, body.id, user["id"])
            if len(got) != len(set(body.img)):
                raise HTTPException(400, i18n.t("Photo not found, add it again."))
        if new:
            await con.execute("UPDATE projects SET last_text=$2, last_at=$3 WHERE id=$1",
                              pid, preview(user["name"].split()[0], body.text), t)
            await con.execute("UPDATE members SET read_at=$3 WHERE project_id=$1 AND user_id=$2", pid, user["id"], t)
            await log(con, user, "ekle", pid, "mesaj", body.id)  # the text is not written to the history: a deleted message must really be deleted
        row = await con.fetchrow(MSG_SQL + "WHERE m.project_id=$1 AND m.id=$2", pid, body.id)
    if row["author_id"] != user["id"] or row["text"] != body.text:
        raise HTTPException(409, i18n.t("Message ID already used."))
    out = msg_out(row)
    if new:
        await hub.to_project(db, pid, {"t": "msg", "pid": pid, "msg": out})
        await hub.to_users([user["id"]], {"t": "read", "pid": pid, "readAt": out["at"]})
        await push_project(request.app, pid)
        name = await db.fetchval("SELECT name FROM projects WHERE id=$1", pid)
        push.notify(request.app, pid, user["id"], name or "Loomboard", lambda lang: preview(user["name"].split()[0], body.text, lang))
        if body.ask or body.web or re.search(r"(?i)(^|\s)@claude\b", body.text):
            from . import claude  # claude uses the helpers in this file
            why = await claude.ask(request.app, pid, user, body.board, body.web)
            if why:
                out["claudeErr"] = why
    return out


class MessageEdit(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]


@router.put("/projeler/{pid}/mesajlar/{mid}")
async def edit_message(request: Request, user: User, pid: str, mid: str, body: MessageEdit):
    """Only the author can edit. The message shows "edited"; the old text is not kept."""
    db = request.app.state.db
    await role_in(db, pid, user)
    async with db.acquire() as con, con.transaction():
        await con.execute("SELECT 1 FROM projects WHERE id = $1 FOR UPDATE", pid)
        row = await con.fetchrow("SELECT author_id, role, text FROM messages WHERE project_id=$1 AND id=$2", pid, mid)
        if not row:
            raise HTTPException(404, i18n.t("Message not found."))
        if row["role"] != "user" or row["author_id"] != user["id"]:
            raise HTTPException(403, i18n.t("You can only edit your own messages."))
        if row["text"] != body.text:
            await con.execute("UPDATE messages SET text=$3, extra = extra || $4 WHERE project_id=$1 AND id=$2", pid, mid, body.text, {"edited": now_ms()})
            await con.execute("""UPDATE projects p SET last_text=$2 WHERE id=$1 AND
                                 $3 = (SELECT id FROM messages WHERE project_id=$1 ORDER BY at DESC, seq DESC LIMIT 1)""",
                              pid, preview(user["name"].split()[0], body.text), mid)
            await log(con, user, "degis", pid, "mesaj", mid)
        out = msg_out(await con.fetchrow(MSG_SQL + "WHERE m.project_id=$1 AND m.id=$2", pid, mid))
    if row["text"] != body.text:
        await request.app.state.hub.to_project(db, pid, {"t": "msg_edit", "pid": pid, "msg": out})
        await push_project(request.app, pid)
    return out


@router.delete("/projeler/{pid}/mesajlar/{mid}", status_code=204)
async def delete_message(request: Request, user: User, pid: str, mid: str):
    db = request.app.state.db
    role = await role_in(db, pid, user)
    async with db.acquire() as con, con.transaction():
        await con.execute("SELECT 1 FROM projects WHERE id = $1 FOR UPDATE", pid)
        author = await con.fetchrow("""SELECT m.author_id, m.role, u.name FROM messages m LEFT JOIN users u ON u.id = m.author_id
                                       WHERE m.project_id=$1 AND m.id=$2""", pid, mid)
        if not author:
            raise HTTPException(404, i18n.t("Message not found."))
        if role != "owner" and author["author_id"] != user["id"]:
            raise HTTPException(403, i18n.t("You can only delete your own messages."))
        await con.execute("DELETE FROM messages WHERE project_id=$1 AND id=$2", pid, mid)
        fids = [r["id"] for r in await con.fetch("DELETE FROM files WHERE project_id=$1 AND message_id=$2 RETURNING id", pid, mid)]
        await log(con, user, "sil", pid, "mesaj", mid, "", {"yazan": "Claude" if author["role"] == "claude" else author["name"]})
        # The deleted text must not linger in the preview in the project list.
        prev = await con.fetchrow(MSG_SQL + "WHERE m.project_id=$1 ORDER BY m.at DESC, m.seq DESC LIMIT 1", pid)
        who = "" if not prev else "Claude" if prev["role"] == "claude" else (prev["author"] or i18n.t("Old record")).split()[0]
        await con.execute("UPDATE projects SET last_text=$2 WHERE id=$1", pid, preview(who, prev["text"]) if prev else "")
    files.unlink(fids)
    await request.app.state.hub.to_project(db, pid, {"t": "msg_del", "pid": pid, "id": mid})
    await push_project(request.app, pid)


EMOJI = ("👍", "✅", "❤️", "😂", "❓", "👀")


class ReactIn(BaseModel):
    emoji: str


class PinIn(BaseModel):
    on: bool


async def touch_message(request, user, pid, mid, change, action):
    """Changes the message's extra data (reaction, pin) and publishes it to everyone. change(extra) returns the new extra."""
    db = request.app.state.db
    await role_in(db, pid, user)
    async with db.acquire() as con, con.transaction():
        extra = await con.fetchval("SELECT extra FROM messages WHERE project_id=$1 AND id=$2 FOR UPDATE", pid, mid)
        if extra is None:
            raise HTTPException(404, i18n.t("Message not found."))
        new = change(dict(extra))
        if new != extra:
            await con.execute("UPDATE messages SET extra=$3 WHERE project_id=$1 AND id=$2", pid, mid, new)
            await log(con, user, action, pid, "mesaj", mid)
        out = msg_out(await con.fetchrow(MSG_SQL + "WHERE m.project_id=$1 AND m.id=$2", pid, mid))
    if new != extra:
        await request.app.state.hub.to_project(db, pid, {"t": "msg_edit", "pid": pid, "msg": out})
    return out


@router.post("/projeler/{pid}/mesajlar/{mid}/tepki")
async def react(request: Request, user: User, pid: str, mid: str, body: ReactIn):
    """Toggles the reaction (if the same person presses the same reaction a second time, it is removed)."""
    if body.emoji not in EMOJI:
        raise HTTPException(422, i18n.t("This reaction is not available."))

    def change(extra):
        all_ = {k: list(v) for k, v in (extra.get("react") or {}).items()}
        who = [w for w in all_.get(body.emoji, []) if w["id"] != str(user["id"])]
        if len(who) == len(all_.get(body.emoji, [])):
            who.append({"id": str(user["id"]), "name": user["name"]})
        all_[body.emoji] = who
        all_ = {k: v for k, v in all_.items() if v}
        return {**{k: v for k, v in extra.items() if k != "react"}, **({"react": all_} if all_ else {})}
    return await touch_message(request, user, pid, mid, change, "tepki")


@router.post("/projeler/{pid}/mesajlar/{mid}/sabit")
async def pin(request: Request, user: User, pid: str, mid: str, body: PinIn):
    def change(extra):
        if body.on:
            return extra if extra.get("pin") else {**extra, "pin": {"by": user["name"], "at": now_ms()}}
        return {k: v for k, v in extra.items() if k != "pin"}
    return await touch_message(request, user, pid, mid, change, "sabit" if body.on else "sabit_kaldir")


# ---- search: across all projects the person is a member of ----
FOLD = str.maketrans("ıİIşŞğĞüÜöÖçÇ", "iiisSgGuUoOcC")


def fold(t) -> str:
    return str(t or "").translate(FOLD).casefold()


def around(text, q, n=120):
    """A short excerpt from around the match."""
    text = re.sub(r"\s+", " ", text).strip()
    i = max(0, fold(text).find(q) - 40)
    return ("…" if i else "") + text[i:i + n] + ("…" if len(text) > i + n else "")


@router.get("/ara")
async def search(request: Request, user: User, q: Annotated[str, Query(min_length=2, max_length=80)]):
    db, q = request.app.state.db, fold(q.strip())
    if len(q) < 2:
        return []
    pids = [r["project_id"] for r in await db.fetch("SELECT project_id FROM members WHERE user_id=$1", user["id"])]
    out = []
    for r in await db.fetch("""SELECT project_id, kind, id, data FROM records WHERE project_id = ANY($1::text[])
                               AND kind IN ('tasks','parts','decisions','notes') ORDER BY at DESC""", pids):
        d = r["data"]
        body = " · ".join(str(d[k]) for k in ("note", "why", "text", "where", "box", "code", "url") if d.get(k))
        title = d.get("name") or d.get("title") or ""
        if q in fold(title) or q in fold(body):
            out.append({"pid": r["project_id"], "t": r["kind"], "id": r["id"], "title": title[:160], "text": around(body, q) if q in fold(body) else ""})
    for r in await db.fetch("SELECT project_id, id, name FROM boards WHERE project_id = ANY($1::text[]) ORDER BY at DESC", pids):
        if q in fold(r["name"]):
            out.append({"pid": r["project_id"], "t": "boards", "id": r["id"], "title": r["name"], "text": ""})
    seen = set()
    for r in await db.fetch("""SELECT e.project_id, e.board_id, e.id, e.data->>'label' AS label, b.name FROM board_elements e
                               JOIN boards b ON b.project_id = e.project_id AND b.id = e.board_id
                               WHERE e.project_id = ANY($1::text[]) AND e.kind = 'item' AND coalesce(e.data->>'label','') <> ''""", pids):
        if q in fold(r["label"]) and (r["project_id"], r["board_id"]) not in seen and len(seen) < 20:
            seen.add((r["project_id"], r["board_id"]))
            out.append({"pid": r["project_id"], "t": "boards", "id": r["board_id"], "el": r["id"], "title": r["name"], "text": i18n.t("In drawing: {label}", label=r["label"].replace("\n", " ")[:100])})
    out = out[:60]
    n = 0
    for r in await db.fetch(MSG_SQL + "WHERE m.project_id = ANY($1::text[]) ORDER BY m.at DESC, m.seq DESC LIMIT 20000", pids):
        if q in fold(r["text"]):
            out.append({"pid": r["project_id"], "t": "msg", "id": r["id"], "at": r["at"],
                        "title": "Claude" if r["role"] == "claude" else r["author"] or i18n.t("Old record"), "text": around(r["text"], q)})
            n += 1
            if n >= 40:
                break
    return out


# ---- allowlist (admin) ----
class AllowIn(BaseModel):
    email: Email
    name: Name


@router.get("/izinler")
async def allowlist(request: Request, user: User):
    admin_only(user)
    rows = await request.app.state.db.fetch(
        "SELECT id, email, name, is_admin, google_sub IS NOT NULL AS seen FROM users WHERE active ORDER BY name")
    return [{"id": str(r["id"]), "email": r["email"], "name": r["name"], "admin": r["is_admin"], "seen": r["seen"]}
            for r in rows]


@router.post("/izinler", status_code=201)
async def allow(request: Request, user: User, body: AllowIn):
    admin_only(user)
    async with request.app.state.db.acquire() as con, con.transaction():
        uid = await con.fetchval(
            """INSERT INTO users (email, name) VALUES ($1, $2)
               ON CONFLICT (email) DO UPDATE SET name = EXCLUDED.name, active = true RETURNING id""", body.email, body.name)
        await log(con, user, "ekle", None, "izin", str(uid), f"{body.name} ({body.email})")
    return await allowlist(request, user)


@router.delete("/izinler/{uid}")
async def disallow(request: Request, user: User, uid: UUID):
    admin_only(user)
    if uid == user["id"]:
        raise HTTPException(400, i18n.t("You cannot remove yourself from the list."))
    async with request.app.state.db.acquire() as con, con.transaction():
        gone = await con.fetchrow("UPDATE users SET active = false, is_admin = false WHERE id = $1 AND active RETURNING name, email", uid)
        if gone:
            await log(con, user, "sil", None, "izin", str(uid), f"{gone['name']} ({gone['email']})")
        await con.execute("DELETE FROM sessions WHERE user_id = $1", uid)
    await request.app.state.hub.close_user(uid)
    return await allowlist(request, user)

