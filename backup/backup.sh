#!/usr/bin/env bash
# One backup: dump the Temporal databases, then the app database, encrypt each to AGE_RECIPIENT,
# upload to BACKUP_REMOTE/<stamp>/. SHA256SUMS is uploaded last: a stamp without it is incomplete.
#
# ⚠️ Temporal first, app second: every workflow is started after its app row commits, so a Temporal
# dump older than the app dump never holds a workflow whose row is missing from the app dump.
set -euo pipefail

: "${APP_PGHOST:?}" "${APP_PGUSER:?}" "${APP_PGPASSWORD:?}" "${APP_PGDATABASE:?}"
: "${TEMPORAL_PGHOST:?}" "${TEMPORAL_PGUSER:?}" "${TEMPORAL_PGPASSWORD:?}"
: "${AGE_RECIPIENT:?}" "${BACKUP_REMOTE:?}"

log() { printf '%s backup %s\n' "$(date -u +%FT%TZ)" "$*" >&2; }

# HEALTHCHECK_URL (optional): a Healthchecks ping URL — /start now, /<exit code> at the end with the log's tail.
ping() {
  [[ -n ${HEALTHCHECK_URL:-} ]] || return 0
  curl -fsS -m 10 --retry 3 -o /dev/null --data-binary "@${2:-/dev/null}" "$HEALTHCHECK_URL/$1" \
    || log "healthcheck ping /$1 failed"
}

stamp=$(date -u +%Y%m%dT%H%M%SZ)
work=$(mktemp -d "${TMPDIR:-/work}/backup.XXXXXX")
runlog=$(mktemp "${TMPDIR:-/work}/backup-log.XXXXXX")
exec 2> >(tee -a "$runlog" >&2)
finish() {
  local rc=$?
  ping "$rc" <(tail -c 10000 "$runlog")
  rm -rf "$work" "$runlog"
  exit "$rc"
}
trap finish EXIT
ping start

dump() {
  local name=$1 host=$2 user=$3 password=$4 db=$5 out
  out="$work/$name.dump.age"
  PGPASSWORD=$password pg_dump --host="$host" --username="$user" --dbname="$db" \
    --format=custom --no-password \
    | age --encrypt --recipient="$AGE_RECIPIENT" --output="$out"
  log "dumped $name ($(stat -c %s "$out") bytes encrypted)"
}

server_version() {
  PGPASSWORD=$3 psql --host="$1" --username="$2" --dbname="$4" --no-password -XAtc 'show server_version'
}

started=$(date -u +%FT%TZ)
dump temporal "$TEMPORAL_PGHOST" "$TEMPORAL_PGUSER" "$TEMPORAL_PGPASSWORD" temporal
dump temporal_visibility "$TEMPORAL_PGHOST" "$TEMPORAL_PGUSER" "$TEMPORAL_PGPASSWORD" temporal_visibility
dump app "$APP_PGHOST" "$APP_PGUSER" "$APP_PGPASSWORD" "$APP_PGDATABASE"

{
  echo "stamp=$stamp"
  echo "started=$started"
  echo "finished=$(date -u +%FT%TZ)"
  echo "pg_dump=$(pg_dump --version)"
  echo "app_server=$(server_version "$APP_PGHOST" "$APP_PGUSER" "$APP_PGPASSWORD" "$APP_PGDATABASE")"
  echo "temporal_server=$(server_version "$TEMPORAL_PGHOST" "$TEMPORAL_PGUSER" "$TEMPORAL_PGPASSWORD" temporal)"
  echo "app_database=$APP_PGDATABASE"
  echo "order=temporal,temporal_visibility,app"
} > "$work/info.txt"

(cd "$work" && sha256sum ./*.dump.age info.txt > SHA256SUMS)

dest="$BACKUP_REMOTE/$stamp"
rclone copy "$work" "$dest" --exclude SHA256SUMS
rclone check "$work" "$dest" --one-way --exclude SHA256SUMS
rclone copyto "$work/SHA256SUMS" "$dest/SHA256SUMS"
log "uploaded $dest ($(du -cb "$work"/*.age | tail -1 | cut -f1) bytes)"
