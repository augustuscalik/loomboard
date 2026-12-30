"""Endpoints for reading the history. Writing: common.log."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request

from .auth import User
from .common import admin_only, role_in

router = APIRouter(prefix="/api")


async def rows(db, where, args, person, before, limit):
    n = len(args)
    got = await db.fetch(
        f"""SELECT * FROM audit WHERE {where} AND (${n + 1}::uuid IS NULL OR user_id = ${n + 1})
            AND (${n + 2}::bigint IS NULL OR id < ${n + 2}) ORDER BY id DESC LIMIT ${n + 3}""", *args, person, before, limit + 1)
    people = await db.fetch(
        f"""SELECT DISTINCT ON (user_id) user_id, user_name, count(*) OVER (PARTITION BY user_id) AS n
            FROM audit WHERE {where} AND user_id IS NOT NULL ORDER BY user_id, id DESC""", *args)
    return {
        "rows": [{"id": r["id"], "at": r["at"], "by": r["user_name"], "byId": str(r["user_id"] or ""), "action": r["action"],
                  "kind": r["kind"], "item": r["item_id"], "title": r["title"], "detail": r["detail"]} for r in got[:limit]],
        "more": len(got) > limit,
        "people": sorted(({"id": str(p["user_id"]), "name": p["user_name"], "n": p["n"]} for p in people), key=lambda p: p["name"]),
    }


Limit = Annotated[int, Query(ge=1, le=200)]


@router.get("/projeler/{pid}/gecmis")
async def project_log(request: Request, user: User, pid: str, kisi: UUID | None = None, once: int | None = None, limit: Limit = 100):
    db = request.app.state.db
    await role_in(db, pid, user)
    return await rows(db, "project_id = $1", [pid], kisi, once, limit)


@router.get("/gecmis")
async def system_log(request: Request, user: User, kisi: UUID | None = None, once: int | None = None, limit: Limit = 100):
    """Logins and the allowlist. Project content does not appear here; only members see that."""
    admin_only(user)
    return await rows(request.app.state.db, "project_id IS NULL", [], kisi, once, limit)
