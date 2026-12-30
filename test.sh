#!/bin/sh
# Runs the unit tests and the two-user browser test side by side. Screenshots go to $OUT.
cd "$(dirname "$0")" || exit 1
export OUT="${OUT:-$(mktemp -d)}"
dc() { docker compose -f compose.test.yaml "$@"; }
trap 'dc down -v --remove-orphans >/dev/null 2>&1' EXIT
dc build -q || exit 1

unit() { dc run --rm -T unit; }
browser() {
  dc up -d --wait app >/dev/null 2>&1 && dc up -d proxy >/dev/null 2>&1 || { dc logs app proxy; return 1; }
  dc exec -T app python -m app.admin add-user ali@x.com "Ali Deneme" --admin &&
  dc exec -T app python -m app.admin add-user veli@x.com "Veli Deneme" &&
  dc exec -T app python -m app.admin import - --owner ali@x.com < server/tests/seed-tr.json || return 1
  tok=$(dc exec -T app python -c '
import asyncio
from app import db, auth
async def m():
    p = await db.connect()
    print(*[await auth.new_session(p, await p.fetchval("SELECT id FROM users WHERE email=$1", e)) for e in ("ali@x.com", "veli@x.com")])
asyncio.run(m())') || return 1
  dc run --rm -T browser $tok || { dc logs --tail 30 app; return 1; }
}
unit > "$OUT/unit.log" 2>&1 & p1=$!
browser > "$OUT/browser.log" 2>&1 & p2=$!
wait $p1; r1=$?; wait $p2; r2=$?
cat "$OUT/unit.log" "$OUT/browser.log"
echo "unit=$r1 browser=$r2 screenshots=$OUT"
[ $r1 = 0 ] && [ $r2 = 0 ]
