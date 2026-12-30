#!/bin/sh
# Walks the English (or given language) interface with the example data: untranslated-text check and README screenshots.
# Usage: tools/tour.sh DIR [lang]   (do not run together with ./test.sh: both use the same test stack)
cd "$(dirname "$0")/.." || exit 1
export OUT="${1:?output directory required}"; lang="${2:-en}"; mkdir -p "$OUT"
dc() { docker compose -f compose.test.yaml "$@"; }
trap 'dc down -v --remove-orphans >/dev/null 2>&1' EXIT
dc build -q || exit 1
dc up -d --wait app >/dev/null 2>&1 && dc up -d proxy >/dev/null 2>&1 || { dc logs app proxy; exit 1; }
dc exec -T app python -m app.admin add-user ada@example.com "Ada" --admin &&
dc exec -T app python -m app.admin import - --owner ada@example.com < examples/w124.json || exit 1
tok=$(dc exec -T app python -c '
import asyncio
from app import db, auth
async def m():
    p = await db.connect()
    print(await auth.new_session(p, await p.fetchval("SELECT id FROM users WHERE email=$1", "ada@example.com")))
asyncio.run(m())') || exit 1
dc run --rm -T --entrypoint "timeout 120 python3 /tour.py" browser "$tok" "$lang" || { dc logs --tail 20 app; exit 1; }
