import json
from pathlib import Path

import asyncpg

from . import config

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


async def _init(con):
    await con.set_type_codec(
        "jsonb", schema="pg_catalog", encoder=lambda v: json.dumps(v, ensure_ascii=False), decoder=json.loads
    )


async def connect() -> asyncpg.Pool:
    pool = await asyncpg.create_pool(config.DATABASE_URL, min_size=1, max_size=10, init=_init)
    async with pool.acquire() as con, con.transaction():
        await con.execute("SELECT pg_advisory_xact_lock(724001)")
        await con.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY)")
        done = {r["name"] for r in await con.fetch("SELECT name FROM schema_migrations")}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.name not in done:
                await con.execute(f.read_text(encoding="utf-8"))
                await con.execute("INSERT INTO schema_migrations VALUES ($1)", f.name)
    return pool
