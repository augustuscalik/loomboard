"""Admin commands.

  python -m app.admin add-user EMAIL "FULL NAME" [--admin]
  python -m app.admin import FILE.json --owner EMAIL [--update]

import understands two formats: the seed format (path > record, see examples/w124.json) and the app's own "Download backup" file.
Running it again is safe: existing records are left alone. With --update they are replaced by the file's version.
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

from . import db
from .i18n import t

BACKUP = {"sohbet": "msgs", "parcalar": "parts", "isler": "tasks", "kararlar": "decisions", "notlar": "notes", "altprojeler": "subs",
          "firmalar": "firms", "yorumlar": "comments", "iliskiler": "links",
          "cizimler": "boards"}
KINDS = set(BACKUP.values())


def parse(raw) -> dict:
    """Turns either format into {project_id: {"project": {...}, "parts": {id: {...}}, ...}}."""
    out: dict = {}
    if not isinstance(raw, dict) or not raw:
        raise ValueError(t("The file is empty or in an unrecognized format."))
    if "proje" in raw:
        p = dict(raw["proje"])
        entry = out[p.pop("id")] = {"project": p}
        for tr, kind in BACKUP.items():
            entry[kind] = {r["id"]: {k: v for k, v in r.items() if k != "id"} for r in raw.get(tr) or []}
    else:
        for path, rec in raw.items():
            s = path.split("/")
            if s[0] != "projects" or len(s) not in (2, 4) or (len(s) == 4 and s[2] not in KINDS):
                raise ValueError(t("Unrecognized path: {path}", path=path))
            entry = out.setdefault(s[1], {})
            if len(s) == 2:
                entry["project"] = rec
            else:
                entry.setdefault(s[2], {})[s[3]] = rec
    for pid, e in out.items():
        if not e.get("project", {}).get("name"):
            raise ValueError(t("Project record missing: {id}", id=pid))
    return out


async def import_data(con, raw, owner_email: str, update=False) -> dict:
    data, count = parse(raw), {"yeni": 0, "guncellenen": 0, "atlanan": 0}

    async def put(sql, conflict, *args):
        r = await con.fetchrow(
            f"{sql} ON CONFLICT {conflict if update else 'DO NOTHING'} RETURNING (xmax = 0) AS yeni", *args)
        count["atlanan" if r is None else "yeni" if r["yeni"] else "guncellenen"] += 1
        return r is not None

    async with con.transaction():
        owner = await con.fetchval("SELECT id FROM users WHERE email = $1 AND active", owner_email.lower())
        if not owner:
            raise ValueError(t("The owner is not on the allowlist; run kisi-ekle first."))
        for pid, e in data.items():
            p = e["project"]
            await put(
                "INSERT INTO projects (id,name,descr,rules,archived,last_text,last_at,at,status) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)",
                """(id) DO UPDATE SET name=EXCLUDED.name, descr=EXCLUDED.descr, rules=EXCLUDED.rules,
                   archived=EXCLUDED.archived, status=EXCLUDED.status, version=projects.version+1,
                   last_text=CASE WHEN EXCLUDED.last_at > projects.last_at THEN EXCLUDED.last_text ELSE projects.last_text END,
                   last_at=GREATEST(EXCLUDED.last_at, projects.last_at)""",
                pid, p["name"], p.get("desc") or "", p.get("rules") or "", bool(p.get("archived")),
                p.get("last") or "", p.get("lastAt") or 0, p.get("at") or 0,
                p.get("status") or "active")
            await con.execute(
                """INSERT INTO members SELECT $1, $2, 'owner', (SELECT last_at FROM projects WHERE id=$1)
                   WHERE NOT EXISTS (SELECT 1 FROM members WHERE project_id=$1 AND role='owner')
                   ON CONFLICT (project_id, user_id) DO UPDATE SET role='owner'""", pid, owner)
            for mid, m in sorted(e.get("msgs", {}).items(), key=lambda kv: kv[1].get("at") or 0):
                extra = {k: m[k] for k in ("acts", "src", "img") if m.get(k)}
                await put(
                    """INSERT INTO messages (project_id,id,role,text,extra,at,author_id)
                       VALUES ($1,$2,$3,$4,$5,$6,(SELECT id FROM users WHERE id::text = $7))""",
                    "(project_id,id) DO UPDATE SET text=EXCLUDED.text, extra=EXCLUDED.extra, at=EXCLUDED.at",
                    pid, mid, "claude" if m.get("role") == "claude" else "user", m.get("text") or "", extra, m.get("at") or 0,
                    m.get("authorId"))
            for kind in sorted(KINDS - {"msgs", "boards"}):
                for rid, rec in e.get(kind, {}).items():
                    await put(
                        """INSERT INTO records (project_id,kind,id,data,at,created_by)
                           VALUES ($1,$2,$3,$4,$5,(SELECT id FROM users WHERE id::text = $6))""",
                        "(project_id,kind,id) DO UPDATE SET data=EXCLUDED.data, at=EXCLUDED.at, version=nextval('rev')",
                        pid, kind, rid, {k: v for k, v in rec.items() if k not in ("at", "by", "byId")}, rec.get("at") or 0,
                        rec.get("byId"))
            for bid, b in e.get("boards", {}).items():
                written = await put(
                    "INSERT INTO boards (project_id,id,name,at,sub) VALUES ($1,$2,$3,$4,$5)",
                    "(project_id,id) DO UPDATE SET name=EXCLUDED.name, at=EXCLUDED.at, sub=EXCLUDED.sub, version=nextval('rev')",
                    pid, bid, b.get("name") or t("Drawing"), b.get("at") or 0, b.get("sub") or "")
                if not written:
                    continue
                for kind, key in (("item", "items"), ("wire", "wires")):
                    els = b.get(key) or []
                    await con.execute(
                        "DELETE FROM board_elements WHERE project_id=$1 AND board_id=$2 AND kind=$3 AND id <> ALL($4::text[])",
                        pid, bid, kind, [x["id"] for x in els])
                    for n, x in enumerate(els):
                        await con.execute(
                            """INSERT INTO board_elements (project_id,board_id,kind,id,ord,data) VALUES ($1,$2,$3,$4,$5,$6)
                               ON CONFLICT (project_id,board_id,kind,id) DO UPDATE
                               SET ord=EXCLUDED.ord, data=EXCLUDED.data, version=nextval('rev')""",
                            pid, bid, kind, x["id"], n, {k: v for k, v in x.items() if k != "id"})
    return count


async def main(argv=None):
    ap = argparse.ArgumentParser(prog="admin", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("add-user")
    k.add_argument("email")
    k.add_argument("name")
    k.add_argument("--admin", action="store_true")
    i = sub.add_parser("import")
    i.add_argument("file", help=t("pass - to read from standard input"))
    i.add_argument("--owner", required=True)
    i.add_argument("--update", action="store_true")
    a = ap.parse_args(argv)
    pool = await db.connect()
    try:
        async with pool.acquire() as con:
            if a.cmd == "add-user":
                await con.execute(
                    """INSERT INTO users (email, name, is_admin) VALUES ($1,$2,$3) ON CONFLICT (email) DO UPDATE
                       SET name=EXCLUDED.name, active=true, is_admin=users.is_admin OR EXCLUDED.is_admin""",
                    a.email.strip().lower(), a.name.strip(), a.admin)
                print(t("Added: {name}", name=a.name))
            else:
                text = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")
                try:
                    n = await import_data(con, json.loads(text), a.owner, a.update)
                    print(t("Imported: {new} new, {updated} updated, {skipped} skipped", new=n["yeni"], updated=n["guncellenen"], skipped=n["atlanan"]))
                except (ValueError, KeyError, TypeError) as e:
                    sys.exit(t("Import failed, nothing was written: {error}", error=repr(e)))
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
