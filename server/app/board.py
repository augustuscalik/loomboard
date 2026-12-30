"""Tasks, parts, decisions, notes and drawings.

The endpoints are thin: the real work happens in put_record, drop_record and apply_ops, inside a database transaction.
Publishing is done in the endpoint, after the transaction ends. The Claude tools use the same functions.

Every record and every drawing element has its own version. The client sends the version it saw (0 for a new one);
if someone else changed it in the meantime, nothing is written. A record's version only grows; that is how the client filters out a stale event that arrives late.
"""
import hashlib
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from . import i18n, push
from .api import push_project
from .auth import User
from .common import Status, diff, log, now_ms, role_in

router = APIRouter(prefix="/api/projeler/{pid}")
Id = Annotated[str, StringConstraints(pattern=r"^[^\s./]{1,64}$")]
Kind = Literal["parts", "tasks", "decisions", "notes", "subs", "firms", "comments", "links"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Short = Annotated[str, StringConstraints(max_length=300)]
Long = Annotated[str, StringConstraints(max_length=20000)]
Date = Annotated[str, StringConstraints(pattern=r"^(\d{4}-\d\d-\d\d)?$")]
Version = Annotated[int, Field(ge=0, lt=2**62)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


SubId = Annotated[str, StringConstraints(max_length=64)]  # id of the subproject; empty means general


class Part(Strict):
    name: Title
    qty: Short = ""
    status: Literal["buy", "ordered", "have", "fitted"] = "buy"
    box: Short = ""
    sub: SubId = ""
    where: Short = ""
    note: Long = ""
    code: Short = ""   # part / manufacturer code
    price: Short = ""  # unit price, as typed: "12,50", "3 $"
    url: Annotated[str, StringConstraints(max_length=1000, pattern=r"^(https?://\S+)?$")] = ""  # product page or datasheet


class Check(Strict):
    t: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    done: bool = False


class Task(Strict):
    title: Title
    status: Literal["todo", "doing", "waiting", "done"] = "todo"
    prio: Literal["", "high", "low"] = ""
    checks: Annotated[list[Check], Field(max_length=60)] = []  # checklist
    due: Date = ""
    sub: SubId = ""
    assignee: Annotated[str, StringConstraints(pattern=r"^([0-9a-f-]{36})?$")] = ""  # id of the person who took the task
    note: Long = ""


class Decision(Strict):
    title: Title
    why: Long = ""
    sub: SubId = ""
    date: Date = ""


class Note(Strict):
    title: Title
    text: Long = ""
    sub: SubId = ""


class Sub(Strict):
    name: Title
    status: Status = "active"
    desc: Long = ""


class Firm(Strict):
    name: Title


class Comment(Strict):
    """A note written under a record. Only its author can change it."""
    kind: Literal["parts", "tasks", "decisions", "notes"]
    to: Id
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class Ref(Strict):
    kind: Literal["parts", "tasks", "decisions", "notes", "boards"]
    id: Id


class Link(Strict):
    a: Ref
    b: Ref


MODELS = {"firms": Firm, "comments": Comment, "links": Link, "subs": Sub, "parts": Part, "tasks": Task, "decisions": Decision, "notes": Note}


def check(model, data):
    try:
        return model.model_validate(data).model_dump(exclude_unset=True)
    except ValidationError as e:
        raise HTTPException(422, i18n.t("Invalid field: {field}", field=".".join(str(x) for x in e.errors()[0]["loc"])))


async def publish(app, pid, event):
    await app.state.hub.to_project(app.state.db, pid, {"pid": pid, **event})


# ---- records ----
class RecordIn(BaseModel):
    version: Version
    data: dict


REC_SQL = """SELECT r.*, c.name AS by, e.name AS editor FROM records r
             LEFT JOIN users c ON c.id = r.created_by LEFT JOIN users e ON e.id = r.updated_by """


def rec_out(r):
    return {**r["data"], "id": r["id"], "at": r["at"], "version": r["version"], "by": r["by"], "byId": str(r["created_by"] or ""), "editor": r["editor"],
            "editedAt": r["updated_at"]}


async def one_record(db, pid, kind, rid):
    return await db.fetchrow(REC_SQL + "WHERE r.project_id=$1 AND r.kind=$2 AND r.id=$3", pid, kind, rid)


@router.get("/kayitlar")
async def records(request: Request, user: User, pid: str):
    db = request.app.state.db
    await role_in(db, pid, user)
    out = {k: [] for k in MODELS}
    for r in await db.fetch(REC_SQL + "WHERE r.project_id = $1 ORDER BY r.at, r.id", pid):
        out[r["kind"]].append(rec_out(r))
    return out


async def title_of(con, pid, kind, rid):
    """The record's display name; None if the record does not exist."""
    if kind == "boards":
        return await con.fetchval("SELECT name FROM boards WHERE project_id=$1 AND id=$2", pid, rid)
    return await con.fetchval(
        "SELECT coalesce(data->>'name', data->>'title', '') FROM records WHERE project_id=$1 AND kind=$2 AND id=$3", pid, kind, rid)


async def heading(con, pid, kind, data):
    if kind == "comments":
        return await title_of(con, pid, data["kind"], data["to"]) or ""
    if kind == "links":
        return " ↔ ".join([await title_of(con, pid, data[e]["kind"], data[e]["id"]) or "?" for e in "ab"])
    return data.get("name") or data.get("title") or ""


async def readable(con, pid, changes):
    """The history should show the name of the subproject and the person, not the id."""
    if "sub" in changes:
        changes["sub"] = [await title_of(con, pid, "subs", v) or "" if v else "" for v in changes["sub"]]
    if "assignee" in changes:
        changes["assignee"] = [await con.fetchval("SELECT name FROM users WHERE id::text = $1", v) or "" if v else "" for v in changes["assignee"]]
    return changes


async def learn_firms(con, pid, user, names):
    """A new firm typed on a part enters the suggestion list. Returns the ids of the added records."""
    low = lambda t: t.strip().replace("İ", "i").replace("I", "ı").lower()
    wanted = {low(n): n.strip() for n in names if n and n.strip()}
    if not wanted:
        return []
    have = {low(r["name"]) for r in await con.fetch("SELECT data->>'name' AS name FROM records WHERE project_id=$1 AND kind='firms'", pid)}
    out = []
    for key, name in wanted.items():
        fid = "f" + hashlib.md5(key.encode()).hexdigest()
        if key not in have and await con.fetchval(
                """INSERT INTO records (project_id,kind,id,data,at,created_by) VALUES ($1,'firms',$2,$3,$4,$5)
                   ON CONFLICT DO NOTHING RETURNING 1""", pid, fid, {"name": name}, now_ms(), user["id"]):
            await log(con, user, "ekle", pid, "firms", fid, name)
            out.append(fid)
    return out


def changed():
    return i18n.t("Someone else changed this record in the meantime. Close the window and open it again.")


async def put_record(con, pid, user, kind, rid, version, raw):
    """Adds or changes the record. Returns (record, firm records newly added to the suggestion list)."""
    data, firms = check(MODELS[kind], raw), []
    old = await con.fetchrow("SELECT * FROM records WHERE project_id=$1 AND kind=$2 AND id=$3 FOR UPDATE", pid, kind, rid)
    if old and old["data"] == data and version in (0, old["version"]):
        return rec_out(await one_record(con, pid, kind, rid)), []  # repeat of the same request, or no change
    if version and not old:
        raise HTTPException(409, i18n.t("This record was deleted in the meantime."))
    if old and old["version"] != version:
        raise HTTPException(409, changed())
    if kind == "comments":
        if old and (old["created_by"] != user["id"] or [old["data"]["kind"], old["data"]["to"]] != [data["kind"], data["to"]]):
            raise HTTPException(403, i18n.t("You can only edit your own notes."))
        if await title_of(con, pid, data["kind"], data["to"]) is None:
            raise HTTPException(409, i18n.t("The record you wrote a note on has been deleted."))
    if kind == "links":
        if data["a"] == data["b"] or None in [await title_of(con, pid, data[e]["kind"], data[e]["id"]) for e in "ab"]:
            raise HTTPException(409, i18n.t("The record to link was not found."))
        if await con.fetchval("""SELECT 1 FROM records WHERE project_id=$1 AND kind='links' AND id<>$2
                                 AND ((data->'a'=$3::jsonb AND data->'b'=$4::jsonb) OR (data->'a'=$4::jsonb AND data->'b'=$3::jsonb))""",
                              pid, rid, data["a"], data["b"]):
            raise HTTPException(409, i18n.t("These two records are already linked."))
    if old:
        await con.execute("""UPDATE records SET data=$4, version=nextval('rev'), updated_by=$5, updated_at=$6
                             WHERE project_id=$1 AND kind=$2 AND id=$3""", pid, kind, rid, data, user["id"], now_ms())
    elif not await con.fetchval("""INSERT INTO records (project_id,kind,id,data,at,created_by) VALUES ($1,$2,$3,$4,$5,$6)
                                   ON CONFLICT DO NOTHING RETURNING 1""", pid, kind, rid, data, now_ms(), user["id"]):
        raise HTTPException(409, changed())
    changes = await readable(con, pid, diff(old["data"], data)) if old else {}
    if kind == "comments":
        changes = {"text": changes.get("text", ["", data["text"][:300]])}
    await log(con, user, "degis" if old else "ekle", pid, kind, rid, await heading(con, pid, kind, data), changes)
    # Learn only when the firm field changes: a firm deleted from the list must not come back on another edit.
    if kind == "parts" and data.get("where", "") != (old["data"].get("where", "") if old else ""):
        firms = await learn_firms(con, pid, user, [data.get("where", "")])
    return rec_out(await one_record(con, pid, kind, rid)), [rec_out(await one_record(con, pid, "firms", i)) for i in firms]


async def announce_record(app, pid, kind, rec, firms=()):
    await publish(app, pid, {"t": "rec", "kind": kind, "rec": rec})
    for f in firms:
        await publish(app, pid, {"t": "rec", "kind": "firms", "rec": f})
    if kind in ("subs", "tasks"):
        await push_project(app, pid)  # status and progress in the board on the left


@router.put("/kayitlar/{kind}/{rid}")
async def save_record(request: Request, user: User, pid: str, kind: Kind, rid: Id, body: RecordIn):
    db = request.app.state.db
    await role_in(db, pid, user)
    async with db.acquire() as con, con.transaction():
        was = await con.fetchval("SELECT data->>'assignee' FROM records WHERE project_id=$1 AND kind='tasks' AND id=$2", pid, rid) if kind == "tasks" else None
        out, firms = await put_record(con, pid, user, kind, rid, body.version, body.data)
    await announce_record(request.app, pid, kind, out, firms)
    who = out.get("assignee") if kind == "tasks" else ""
    if who and who != (was or "") and who != str(user["id"]):  # the task was given to someone else: only they are notified
        name = await db.fetchval("SELECT name FROM projects WHERE id=$1", pid)
        push.notify(request.app, pid, user["id"], name or "Loomboard", lambda lang: i18n.t("{name} assigned you a task: {title}", lang=lang, name=user["name"].split()[0], title=out["title"]), only=who)
    return out


class NewPart(BaseModel):
    id: Id
    data: dict


class Bulk(BaseModel):
    parts: Annotated[list[NewPart], Field(min_length=1, max_length=1000)]


@router.post("/parcalar/toplu", status_code=201)
async def add_parts(request: Request, user: User, pid: str, body: Bulk):
    """BOM import: either all rows are written or none. A row sent again with the same id is not added a second time."""
    db = request.app.state.db
    await role_in(db, pid, user)
    t, rows = now_ms(), []
    for n, p in enumerate(body.parts):
        try:
            rows.append((pid, p.id, check(Part, p.data), t + n, user["id"]))
        except HTTPException as e:
            raise HTTPException(422, i18n.t("Part {n}: {error}", n=n + 1, error=e.detail))
    async with db.acquire() as con, con.transaction():
        new = [r for r in rows if await con.fetchval(
            """INSERT INTO records (project_id,kind,id,data,at,created_by) VALUES ($1,'parts',$2,$3,$4,$5)
               ON CONFLICT DO NOTHING RETURNING 1""", *r)]
        firms = [rec_out(await one_record(con, pid, "firms", i)) for i in await learn_firms(con, pid, user, [r[2].get("where", "") for r in new])]
        if new:
            await log(con, user, "bom", pid, "parts", "", i18n.tn("{n} part", "{n} parts", len(new)), {"parcalar": [r[2]["name"][:100] for r in new[:30]]})
    recs = [rec_out(r) for r in await db.fetch(
        REC_SQL + "WHERE r.project_id=$1 AND r.kind='parts' AND r.id = ANY($2::text[]) ORDER BY r.at", pid, [r[1] for r in rows])]
    await publish(request.app, pid, {"t": "recs", "kind": "parts", "recs": recs})
    if firms:
        await publish(request.app, pid, {"t": "recs", "kind": "firms", "recs": firms})
    return recs


async def drop_record(con, pid, user, role, kind, rid, version):
    """Deletes the record, the notes under it and its links. Returns the events to publish."""
    old = await con.fetchrow("SELECT * FROM records WHERE project_id=$1 AND kind=$2 AND id=$3 FOR UPDATE", pid, kind, rid)
    if not old:
        return []
    if old["version"] != version:
        raise HTTPException(409, changed())
    if kind == "comments" and old["created_by"] != user["id"] and role != "owner":
        raise HTTPException(403, i18n.t("You can only delete your own notes."))
    lost = {k: [v[1], ""] for k, v in diff({}, old["data"]).items() if k not in ("kind", "to", "a", "b")}
    await log(con, user, "sil", pid, kind, rid, await heading(con, pid, kind, old["data"]), await readable(con, pid, lost))
    gone = await con.fetch(
        """DELETE FROM records WHERE project_id=$1 AND ((kind=$2 AND id=$3)
             OR (kind='comments' AND data->>'kind'=$2 AND data->>'to'=$3)
             OR (kind='links' AND $4::jsonb IN (data->'a', data->'b')))
           RETURNING kind, id, nextval('rev') AS version""", pid, kind, rid, {"kind": kind, "id": rid})
    events = [{"t": "rec_del", "kind": g["kind"], "id": g["id"], "version": g["version"]} for g in gone]
    if kind == "subs":  # when a subproject goes, its contents fall to "General"; no dangling id
        moved = await con.fetch("""UPDATE records SET data = data - 'sub', version = nextval('rev')
                                   WHERE project_id=$1 AND kind IN ('parts','tasks','decisions','notes') AND data->>'sub' = $2
                                   RETURNING kind, id""", pid, rid)
        for k in sorted({m["kind"] for m in moved}):
            rows = await con.fetch(REC_SQL + "WHERE r.project_id=$1 AND r.kind=$2 AND r.id = ANY($3::text[])",
                                   pid, k, [m["id"] for m in moved if m["kind"] == k])
            events.append({"t": "recs", "kind": k, "recs": [rec_out(x) for x in rows]})
        for b in await con.fetch("UPDATE boards SET sub='', version=nextval('rev') WHERE project_id=$1 AND sub=$2 RETURNING *", pid, rid):
            events.append({"t": "board", "board": board_out(b)})
    return events


@router.delete("/kayitlar/{kind}/{rid}", status_code=204)
async def delete_record(request: Request, user: User, pid: str, kind: Kind, rid: Id, version: Version):
    db = request.app.state.db
    role = await role_in(db, pid, user)
    async with db.acquire() as con, con.transaction():
        events = await drop_record(con, pid, user, role, kind, rid, version)
    for e in events:
        await publish(request.app, pid, e)
    if kind in ("subs", "tasks"):
        await push_project(request.app, pid)


# ---- drawings ----
Num = Annotated[int | float, Field(ge=-1e6, le=1e6)]
Size = Annotated[int | float, Field(ge=0, le=1e5)]
Pin = Annotated[str, StringConstraints(max_length=60)]


Color = Annotated[str, StringConstraints(pattern=r"^[a-z]{1,20}$")]


class Item(Strict):
    type: Annotated[str, StringConstraints(pattern=r"^[a-z0-9]{1,20}$")]
    x: Num
    y: Num
    w: Size | None = None
    h: Size | None = None
    rot: Annotated[int, Field(ge=-360, le=360)] | None = None
    flip: bool | None = None  # mirror: flipped left to right
    label: Annotated[str, StringConstraints(max_length=2000)] | None = None
    note: Annotated[str, StringConstraints(max_length=8000)] | None = None
    color: Color | None = None
    pinsL: Annotated[list[Pin], Field(max_length=60)] | None = None
    pinsR: Annotated[list[Pin], Field(max_length=60)] | None = None
    pts: Annotated[list[Num], Field(max_length=3100)] | None = None


class End(Strict):
    i: Id
    p: Pin


class Wire(Strict):
    a: End
    b: End
    color: Color | None = None
    label: Annotated[str, StringConstraints(max_length=300)] | None = None
    gauge: Annotated[str, StringConstraints(max_length=20)] | None = None  # cross-section: "0.75", "1,5 mm²", "18 AWG"
    len: Annotated[str, StringConstraints(max_length=20)] | None = None    # length: "120", "1,2 m"


class Op(BaseModel):
    kind: Literal["item", "wire"]
    id: Id
    version: Version
    ord: Annotated[int, Field(ge=0, lt=2**31)] = 0
    data: dict | None  # None: delete

    @model_validator(mode="after")
    def valid(self):
        if self.data is not None:
            self.data = (Item if self.kind == "item" else Wire).model_validate(self.data).model_dump(exclude_unset=True)
        return self


class Ops(BaseModel):
    src: Annotated[str, StringConstraints(max_length=64)]  # tab id: lets a tab recognise its own event
    ops: Annotated[list[Op], Field(min_length=1, max_length=500)]


class BoardIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    version: Version = 0
    sub: SubId | None = None  # unchanged if not given


MAX_ELEMENTS = 5000


def board_out(r):
    return {"id": r["id"], "name": r["name"], "at": r["at"], "version": r["version"], "sub": r["sub"]}


EL_SQL = "SELECT b.*, u.name AS by FROM board_elements b LEFT JOIN users u ON u.id = b.created_by "


def el_out(r):
    return {"kind": r["kind"], "id": r["id"], "version": r["version"], "ord": r["ord"], "data": r["data"], "by": r["by"]}


async def load_boards(db, pid):
    async with db.acquire() as con, con.transaction(isolation="repeatable_read", readonly=True):
        out = {r["id"]: {**board_out(r), "els": []}
               for r in await con.fetch("SELECT * FROM boards WHERE project_id=$1 ORDER BY at, id", pid)}
        for r in await con.fetch(EL_SQL + "WHERE b.project_id=$1 ORDER BY b.ord, b.id", pid):
            out[r["board_id"]]["els"].append(el_out(r))
    return list(out.values())


@router.get("/cizimler")
async def boards(request: Request, user: User, pid: str):
    await role_in(request.app.state.db, pid, user)
    return await load_boards(request.app.state.db, pid)


@router.put("/cizimler/{bid}")
async def save_board(request: Request, user: User, pid: str, bid: Id, body: BoardIn):
    db = request.app.state.db
    await role_in(db, pid, user)
    async with db.acquire() as con, con.transaction():
        old = await con.fetchrow("SELECT * FROM boards WHERE project_id=$1 AND id=$2 FOR UPDATE", pid, bid)
        new = {"name": body.name, "sub": body.sub if body.sub is not None else old["sub"] if old else ""}
        if old and new == {"name": old["name"], "sub": old["sub"]}:
            return board_out(old)
        if (old["version"] if old else 0) != body.version:
            raise HTTPException(409, i18n.t("Someone else renamed the drawing in the meantime."))
        if old:
            row = await con.fetchrow("UPDATE boards SET name=$3, sub=$4, version=nextval('rev') WHERE project_id=$1 AND id=$2 RETURNING *",
                                     pid, bid, new["name"], new["sub"])
        else:
            row = await con.fetchrow("""INSERT INTO boards (project_id,id,name,sub,at) VALUES ($1,$2,$3,$4,$5)
                                        ON CONFLICT DO NOTHING RETURNING *""", pid, bid, new["name"], new["sub"], now_ms())
            if not row:
                raise HTTPException(409, i18n.t("This drawing already exists."))
        changes = await readable(con, pid, diff({"name": old["name"], "sub": old["sub"]}, new)) if old else {}
        await log(con, user, "degis" if old else "ekle", pid, "boards", bid, new["name"], changes)
    await publish(request.app, pid, {"t": "board", "board": board_out(row)})
    return board_out(row)


@router.delete("/cizimler/{bid}", status_code=204)
async def delete_board(request: Request, user: User, pid: str, bid: Id, version: Version):
    """Deletes the drawing with all its elements; links made to it go too."""
    db = request.app.state.db
    await role_in(db, pid, user)
    async with db.acquire() as con, con.transaction():
        old = await con.fetchrow("SELECT * FROM boards WHERE project_id=$1 AND id=$2 FOR UPDATE", pid, bid)
        if not old:
            return
        if old["version"] != version:
            raise HTTPException(409, i18n.t("Someone else renamed the drawing in the meantime. Try again."))
        n = await con.fetchval("SELECT count(*) FROM board_elements WHERE project_id=$1 AND board_id=$2", pid, bid)
        await con.execute("DELETE FROM boards WHERE project_id=$1 AND id=$2", pid, bid)
        links = await con.fetch("""DELETE FROM records WHERE project_id=$1 AND kind='links' AND $2::jsonb IN (data->'a', data->'b')
                                   RETURNING id, nextval('rev') AS version""", pid, {"kind": "boards", "id": bid})
        rev = await con.fetchval("SELECT nextval('rev')")
        await log(con, user, "sil", pid, "boards", bid, old["name"], {"oge": n})
    await publish(request.app, pid, {"t": "board_del", "id": bid, "version": rev})
    for g in links:
        await publish(request.app, pid, {"t": "rec_del", "kind": "links", "id": g["id"], "version": g["version"]})


async def log_drawing(con, user, pid, bid, name, before, cur):
    """One-line summary: which elements were added, deleted, changed (with the changed fields)."""
    def brief(e, fields=None):
        d = e["data"]
        return {"t": "kablo" if e["kind"] == "wire" else d["type"], "l": (d.get("label") or "")[:60], **({"f": fields} if fields else {})}
    out = {
        "ekle": [brief(e) for k, e in cur.items() if k not in before],
        "sil": [brief(e) for k, e in before.items() if k not in cur],
        "degis": [brief(e, sorted(diff(before[k]["data"], e["data"]))) for k, e in cur.items()
                  if k in before and before[k]["data"] != e["data"]],
    }
    if any(out.values()):
        detail = {k: v[:20] for k, v in out.items() if v}
        detail["n"] = {k: len(v) for k, v in out.items() if v}
        await log(con, user, "ciz", pid, "boards", bid, name, detail)


async def apply_ops(con, pid, bid, user, ops):
    """Each element is judged separately: those that fit are written, for conflicting ones the server's state is returned."""
    saved, conflicts, gone = [], [], []
    board = await con.fetchval("SELECT name FROM boards WHERE project_id=$1 AND id=$2 FOR UPDATE", pid, bid)
    if board is None:
        raise HTTPException(404, i18n.t("Drawing not found."))
    rows = await con.fetch(EL_SQL + "WHERE b.project_id=$1 AND b.board_id=$2", pid, bid)
    cur = {(r["kind"], r["id"]): el_out(r) for r in rows}
    before = dict(cur)
    rev = lambda: con.fetchval("SELECT nextval('rev')")
    # Items first, then wires: so we can check that both ends of a wire exist.
    for op in sorted(ops, key=lambda o: o.kind == "wire"):
        key, old = (op.kind, op.id), cur.get((op.kind, op.id))
        missing_end = op.kind == "wire" and op.data and any(("item", op.data[e]["i"]) not in cur for e in "ab")
        if (old["version"] if old else 0) != op.version or missing_end:
            if old and old["data"] == op.data:
                saved.append(old)
            elif not old and op.data is None:
                gone.append({"kind": op.kind, "id": op.id, "version": await rev()})
            else:
                conflicts.append(old or {"kind": op.kind, "id": op.id, "version": await rev(), "ord": 0, "data": None})
        elif op.data is None:
            if old:
                await con.execute("DELETE FROM board_elements WHERE project_id=$1 AND board_id=$2 AND kind=$3 AND id=$4",
                                  pid, bid, *key)
                del cur[key]
            gone.append({"kind": op.kind, "id": op.id, "version": await rev()})
        else:
            if not old and len(cur) >= MAX_ELEMENTS:
                raise HTTPException(413, i18n.t("The drawing has grown too large. Continue in a new drawing."))
            r = await con.fetchrow(
                """INSERT INTO board_elements (project_id,board_id,kind,id,ord,data,created_by) VALUES ($1,$2,$3,$4,$5,$6,$7)
                   ON CONFLICT (project_id,board_id,kind,id)
                   DO UPDATE SET data=EXCLUDED.data, version=EXCLUDED.version RETURNING *, $8::text AS by""",
                pid, bid, *key, op.ord, op.data, user["id"], old["by"] if old else user["name"])
            cur[key] = el_out(r)
            saved.append(cur[key])
    # If one person deleted the box while another attached a wire, the wire must not be left dangling.
    if any(g["kind"] == "item" for g in gone):
        for (kind, i), e in list(cur.items()):
            if kind == "wire" and any(("item", e["data"][x]["i"]) not in cur for x in "ab"):
                await con.execute(
                    "DELETE FROM board_elements WHERE project_id=$1 AND board_id=$2 AND kind='wire' AND id=$3", pid, bid, i)
                gone.append({"kind": "wire", "id": i, "version": await rev()})
                saved = [s for s in saved if (s["kind"], s["id"]) != (kind, i)]
                del cur[(kind, i)]
    await log_drawing(con, user, pid, bid, board, before, cur)
    return saved, conflicts, gone


@router.post("/cizimler/{bid}/ogeler")
async def edit_elements(request: Request, user: User, pid: str, bid: Id, body: Ops):
    db = request.app.state.db
    await role_in(db, pid, user)
    async with db.acquire() as con, con.transaction():
        saved, conflicts, gone = await apply_ops(con, pid, bid, user, body.ops)
    if saved or gone:
        await publish(request.app, pid, {"t": "els", "bid": bid, "src": body.src, "set": saved, "del": gone})
    return {"saved": saved, "gone": gone, "conflicts": conflicts}


# ---- drawing versions ----
MAX_SNAPS = 30  # per drawing; older ones are deleted


class SnapIn(BaseModel):
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


async def snap(con, pid, bid, user, note=""):
    """Stores the drawing's current state as a version and returns its id. Does not create a new one if identical to the last version. None if the drawing does not exist."""
    if await con.fetchval("SELECT 1 FROM boards WHERE project_id=$1 AND id=$2 FOR UPDATE", pid, bid) is None:
        return None
    els = [{"kind": r["kind"], "id": r["id"], "ord": r["ord"], "data": r["data"]} for r in await con.fetch(
        "SELECT kind, id, ord, data FROM board_elements WHERE project_id=$1 AND board_id=$2 ORDER BY kind, ord, id", pid, bid)]
    last = await con.fetchrow("SELECT id, data FROM board_snaps WHERE project_id=$1 AND board_id=$2 ORDER BY at DESC, id DESC LIMIT 1", pid, bid)
    if last and last["data"]["els"] == els:
        return last["id"]
    at = max(now_ms(), (await con.fetchval("SELECT max(at) FROM board_snaps WHERE project_id=$1 AND board_id=$2", pid, bid) or 0) + 1)
    sid = f"s{at}"
    await con.execute("INSERT INTO board_snaps (project_id,board_id,id,at,by_id,by_name,note,data) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
                      pid, bid, sid, at, user["id"], user["name"], note, {"els": els})
    await con.execute("""DELETE FROM board_snaps WHERE project_id=$1 AND board_id=$2 AND id NOT IN
                         (SELECT id FROM board_snaps WHERE project_id=$1 AND board_id=$2 ORDER BY at DESC LIMIT $3)""", pid, bid, MAX_SNAPS)
    return sid


async def snaps(con, pid, bid):
    rows = await con.fetch("""SELECT id, at, by_name, note, jsonb_array_length(data->'els') AS n FROM board_snaps
                              WHERE project_id=$1 AND board_id=$2 ORDER BY at DESC""", pid, bid)
    return [{"id": r["id"], "at": r["at"], "by": r["by_name"], "note": r["note"], "count": r["n"]} for r in rows]


@router.get("/cizimler/{bid}/surumler")
async def list_snaps(request: Request, user: User, pid: str, bid: Id):
    db = request.app.state.db
    await role_in(db, pid, user)
    return await snaps(db, pid, bid)


@router.post("/cizimler/{bid}/surumler")
async def save_snap(request: Request, user: User, pid: str, bid: Id, body: SnapIn):
    db = request.app.state.db
    await role_in(db, pid, user)
    async with db.acquire() as con, con.transaction():
        before = await con.fetchval("SELECT max(at) FROM board_snaps WHERE project_id=$1 AND board_id=$2", pid, bid)
        if await snap(con, pid, bid, user, body.note) is None:
            raise HTTPException(404, i18n.t("Drawing not found."))
        if before != await con.fetchval("SELECT max(at) FROM board_snaps WHERE project_id=$1 AND board_id=$2", pid, bid):
            name = await con.fetchval("SELECT name FROM boards WHERE project_id=$1 AND id=$2", pid, bid)
            await log(con, user, "surum", pid, "boards", bid, name, {"not": body.note} if body.note else None)
        return await snaps(con, pid, bid)


@router.post("/cizimler/{bid}/surumler/{sid}/geri")
async def restore_snap(request: Request, user: User, pid: str, bid: Id, sid: Id):
    """Restores the drawing to that version. The current state is stored as a version first; the change reaches other screens element by element."""
    db = request.app.state.db
    await role_in(db, pid, user)
    async with db.acquire() as con, con.transaction():
        name = await con.fetchval("SELECT name FROM boards WHERE project_id=$1 AND id=$2 FOR UPDATE", pid, bid)
        row = await con.fetchrow("SELECT at, data FROM board_snaps WHERE project_id=$1 AND board_id=$2 AND id=$3", pid, bid, sid)
        if name is None or not row:
            raise HTTPException(404, i18n.t("Version not found."))
        await snap(con, pid, bid, user, i18n.t("State before restore"))
        cur = {(r["kind"], r["id"]): r for r in await con.fetch(
            "SELECT kind, id, ord, data, version FROM board_elements WHERE project_id=$1 AND board_id=$2", pid, bid)}
        want = {(e["kind"], e["id"]): e for e in row["data"]["els"]}
        ops = [Op(kind=k, id=i, version=r["version"], data=None) for (k, i), r in cur.items() if (k, i) not in want]
        ops += [Op(kind=k, id=i, version=cur[k, i]["version"] if (k, i) in cur else 0, ord=e["ord"], data=e["data"])
                for (k, i), e in want.items() if (k, i) not in cur or cur[k, i]["data"] != e["data"] or cur[k, i]["ord"] != e["ord"]]
        saved, _, gone = await apply_ops(con, pid, bid, user, ops) if ops else ([], [], [])
        await log(con, user, "geri", pid, "boards", bid, name, {"surum": row["at"]})
    if saved or gone:
        await publish(request.app, pid, {"t": "els", "bid": bid, "src": "surum", "set": saved, "del": gone})
    return {"set": len(saved), "del": len(gone)}


# ---- backup ----
@router.get("/yedek")
async def backup(request: Request, user: User, pid: str):
    """The "Download backup" format of v1; `python -m app.admin import` can restore it."""
    db = request.app.state.db
    await role_in(db, pid, user)
    p = await db.fetchrow("SELECT * FROM projects WHERE id=$1", pid)
    await log(db, user, "yedek", pid, "proje", pid, p["name"])
    recs = {k: [] for k in MODELS}
    for r in await db.fetch(REC_SQL + "WHERE r.project_id=$1 ORDER BY r.at, r.id", pid):
        recs[r["kind"]].append({**r["data"], "id": r["id"], "at": r["at"],
                                **({"byId": str(r["created_by"]), "by": r["by"]} if r["created_by"] else {})})
    msgs = await db.fetch("""SELECT m.*, u.name AS author FROM messages m LEFT JOIN users u ON u.id = m.author_id
                             WHERE project_id=$1 ORDER BY at, seq""", pid)
    pick = lambda b, k: [{**e["data"], "id": e["id"]} for e in b["els"] if e["kind"] == k]
    return {
        "proje": {"id": p["id"], "name": p["name"], "desc": p["descr"], "rules": p["rules"], "archived": p["archived"],
                  "status": p["status"],
                  "last": p["last_text"], "lastAt": p["last_at"], "at": p["at"]},
        "sohbet": [{"id": m["id"], "role": m["role"], "text": m["text"], "at": m["at"], **m["extra"],
                    **({"authorId": str(m["author_id"]), "author": m["author"]} if m["author_id"] else {})} for m in msgs],
        "altprojeler": recs["subs"], "firmalar": recs["firms"], "yorumlar": recs["comments"], "iliskiler": recs["links"],
        "parcalar": recs["parts"], "isler": recs["tasks"], "kararlar": recs["decisions"], "notlar": recs["notes"],
        "cizimler": [{"id": b["id"], "name": b["name"], "sub": b["sub"], "at": b["at"], "items": pick(b, "item"), "wires": pick(b, "wire")}
                     for b in await load_boards(db, pid)],
    }
