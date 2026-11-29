#!/usr/bin/env bash
# Download one backup, check it against its SHA256SUMS, decrypt each dump into OUTDIR.
#   fetch.sh <stamp|latest> <outdir>      (needs AGE_IDENTITY_FILE and BACKUP_REMOTE)
# `latest` = the newest stamp that has SHA256SUMS. Restore with pg_restore (see the runbook).
set -euo pipefail

: "${AGE_IDENTITY_FILE:?}" "${BACKUP_REMOTE:?}"
want=${1:?usage: fetch.sh <stamp|latest> <outdir>}
out=${2:?usage: fetch.sh <stamp|latest> <outdir>}

if [[ $want == latest ]]; then
  want=""
  while read -r dir; do
    if rclone lsf "$BACKUP_REMOTE/$dir" --include SHA256SUMS | grep -qx SHA256SUMS; then
      want=${dir%/}
      break
    fi
  done < <(rclone lsf "$BACKUP_REMOTE" --dirs-only | sort -r)
  [[ -n $want ]] || { echo "no complete backup under $BACKUP_REMOTE" >&2; exit 1; }
fi

mkdir -p "$out"
enc=$(mktemp -d "${TMPDIR:-/work}/fetch.XXXXXX")
trap 'rm -rf "$enc"' EXIT
rclone copy "$BACKUP_REMOTE/$want" "$enc"
[[ -f $enc/SHA256SUMS ]] || { echo "$want is incomplete: no SHA256SUMS" >&2; exit 1; }
(cd "$enc" && sha256sum -c --quiet SHA256SUMS)

for f in "$enc"/*.dump.age; do
  name=$(basename "$f" .age)
  age --decrypt --identity="$AGE_IDENTITY_FILE" --output="$out/$name" "$f"
done
cp "$enc/info.txt" "$out/"
echo "fetched $want into $out:" >&2
ls -l "$out" >&2
