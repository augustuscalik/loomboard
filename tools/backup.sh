#!/bin/sh
# Daily database backup. Each backup is verified by restoring it into a separate database and counting; one that fails the check is not kept.
# Manual run: docker compose exec backup /backup.sh simdi
set -u
cd /yedek || exit 1
umask 077
DAYS="${BACKUP_DAYS:-30}"
COUNT_SQL="SELECT (SELECT count(*) FROM projects) || ' projects, ' || (SELECT count(*) FROM messages) || ' messages, ' || (SELECT count(*) FROM records) || ' records, ' || (SELECT count(*) FROM board_elements) || ' drawing elements, ' || (SELECT count(*) FROM audit) || ' history rows'"

status() { echo "$(date '+%Y-%m-%d %H:%M') $1" > son-durum.txt; echo "$1"; }

backup() {
  name="pano-$(date +%Y-%m-%d).dump"
  rm -f .yeni.dump
  # The count and the dump are not taken at the same instant; if something is written in between the counts differ, so it is tried once more.
  for attempt in 1 2 3; do
    before=$(psql -XAtc "$COUNT_SQL") && pg_dump -Fc -f .yeni.dump || { status "ERROR: backup could not be taken"; return 1; }
    [ "$before" = "$(psql -XAtc "$COUNT_SQL")" ] && break
  done
  dropdb --if-exists --force pano_deneme 2>/dev/null
  if createdb pano_deneme && pg_restore -d pano_deneme --no-owner --exit-on-error .yeni.dump >/dev/null 2>&1 &&
     [ "$(psql -XAt -d pano_deneme -c "$COUNT_SQL")" = "$before" ]; then
    dropdb --force pano_deneme
    mv .yeni.dump "$name"
    # Photos attached to the chat
    if [ -n "$(ls -A /dosyalar 2>/dev/null)" ]; then
      tar -czf .yeni.tgz -C /dosyalar . && mv .yeni.tgz "dosyalar-$(date +%Y-%m-%d).tgz" || rm -f .yeni.tgz
      find . -maxdepth 1 -name 'dosyalar-????-??-??.tgz' -mtime "+$DAYS" -delete
    fi
    find . -maxdepth 1 -name 'pano-????-??-??.dump' -mtime "+$DAYS" -delete
    status "OK: $name ($(du -h "$name" | cut -f1)), restore verified: $before"
  else
    dropdb --if-exists --force pano_deneme 2>/dev/null
    rm -f .yeni.dump
    status "ERROR: backup could not be restored, not kept"; return 1
  fi
}

[ "${1:-}" = simdi ] && { backup; exit $?; }
# On start take a backup right away if today's is missing, then every night at 03:00.
[ -f "pano-$(date +%Y-%m-%d).dump" ] || backup
while :; do
  now=$(date +%s); target=$(date -d "$(date +%Y-%m-%d) 03:00:00" +%s)
  [ "$target" -le "$now" ] && target=$((target + 86400))
  sleep $((target - now)) & wait $!
  backup || { sleep 600 & wait $!; backup; }
done
