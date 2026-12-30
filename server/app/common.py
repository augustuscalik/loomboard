"""Shared pieces of the endpoints: time, membership, permissions and the history entry. Does not depend on any other application module."""
import time
from typing import Literal

from fastapi import HTTPException

from .i18n import t

Status = Literal["plan", "active", "waiting", "done"]  # project and subproject


def now_ms() -> int:
    return int(time.time() * 1000)


async def role_in(db, pid: str, user) -> str:
    """Every project endpoint goes through here. A non-member cannot even learn that the project exists."""
    role = await db.fetchval("SELECT role FROM members WHERE project_id = $1 AND user_id = $2", pid, user["id"])
    if not role:
        raise HTTPException(404, t("Project not found."))
    return role


async def owner_only(db, pid, user):
    if await role_in(db, pid, user) != "owner":
        raise HTTPException(403, t("Only the project owner can do this."))


def admin_only(user):
    if not user["is_admin"]:
        raise HTTPException(403, t("Only an admin can do this."))


# ---- history (audit): every change is written, with the person who made it, inside the same transaction ----
def clip(v, n=300):
    if isinstance(v, list):  # checklist: should be readable in the history
        v = ", ".join(("✓ " if x.get("done") else "○ ") + str(x.get("t", "")) if isinstance(x, dict) else str(x) for x in v)
    return v if v is None or isinstance(v, (bool, int, float)) else str(v)[:n]


def diff(old: dict, new: dict) -> dict:
    """Changed fields: {field: [old, new]}"""
    return {k: [clip(old.get(k, "")), clip(new.get(k, ""))] for k in {**old, **new} if old.get(k, "") != new.get(k, "")}


async def log(con, user, action, pid=None, kind="", item="", title="", detail=None):
    if user.get("via"):  # Claude did this at the person's request
        detail = {**(detail or {}), "claude": True}
    await con.execute(
        "INSERT INTO audit (at,project_id,user_id,user_name,action,kind,item_id,title,detail) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)",
        now_ms(), pid, user["id"], user["name"], action, kind, item, clip(title, 200), detail or {})
