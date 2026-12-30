"""Shared symbol library: boxes and connectors prepared in a drawing are stored by name and appear in the palette of every project.

A template is a drawing item (validated with board.Item), only without a position. Anyone signed in can add and delete; it is written to the history.
"""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, StringConstraints, ValidationError

from .auth import User
from .i18n import t
from .common import log, now_ms
from .board import Id, Item

router = APIRouter(prefix="/api/semboller")
MAX = 200
KEEP = ("type", "label", "pinsL", "pinsR", "w", "h", "color")


class SymIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    data: dict


def out(r):
    return {"id": r["id"], "name": r["name"], "data": r["data"], "by": r["by_name"], "at": r["at"]}


async def everyone(app, event):
    db = app.state.db
    await app.state.hub.to_users([r["id"] for r in await db.fetch("SELECT id FROM users")], event)


@router.get("")
async def list_symbols(request: Request, user: User):
    return [out(r) for r in await request.app.state.db.fetch("SELECT * FROM symbols ORDER BY lower(name), id")]


@router.put("/{sid}")
async def save_symbol(request: Request, user: User, sid: Id, body: SymIn):
    if body.data.get("type") not in ("box", "conn"):
        raise HTTPException(422, t("Only boxes and connectors can be added to the library."))
    try:
        item = Item.model_validate({**{k: v for k, v in body.data.items() if k in KEEP}, "x": 0, "y": 0}).model_dump(exclude_unset=True)
    except ValidationError as e:
        raise HTTPException(422, t("Invalid field: {field}", field=".".join(str(x) for x in e.errors()[0]["loc"])))
    data = {k: v for k, v in item.items() if k in KEEP and v is not None}
    db = request.app.state.db
    async with db.acquire() as con, con.transaction():
        await con.execute("LOCK TABLE symbols IN SHARE ROW EXCLUSIVE MODE")
        old = await con.fetchval("SELECT 1 FROM symbols WHERE id=$1", sid)
        if not old and await con.fetchval("SELECT count(*) FROM symbols") >= MAX:
            raise HTTPException(413, t("The library is full. Delete the ones you don't use."))
        row = await con.fetchrow("""INSERT INTO symbols (id,name,data,by_id,by_name,at) VALUES ($1,$2,$3,$4,$5,$6)
                                    ON CONFLICT (id) DO UPDATE SET name=$2, data=$3 RETURNING *""",
                                 sid, body.name, data, user["id"], user["name"], now_ms())
        await log(con, user, "degis" if old else "ekle", None, "sembol", sid, body.name)
    await everyone(request.app, {"t": "sym", "sym": out(row)})
    return out(row)


@router.delete("/{sid}", status_code=204)
async def delete_symbol(request: Request, user: User, sid: Id):
    db = request.app.state.db
    async with db.acquire() as con, con.transaction():
        name = await con.fetchval("DELETE FROM symbols WHERE id=$1 RETURNING name", sid)
        if name is not None:
            await log(con, user, "sil", None, "sembol", sid, name)
    if name is not None:
        await everyone(request.app, {"t": "sym_del", "id": sid})
