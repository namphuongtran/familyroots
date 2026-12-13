#!/usr/bin/env bash
# Offline regression for both early readers in db_backup.sh check 3.
set -euo pipefail
script="$(dirname "$0")/db_backup.sh"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
export BACKUP_TMPDIR="$tmp" DATABASE_URL=unused

# Keep the real gzip, gunzip, grep and pipes. Two MiB of zeros compress to
# just over the 1 KB floor, but cannot fit in the pipe to --list.
pg_dump() {
  if [[ $1 == --version ]]; then echo "fixture pg_dump"; return; fi
  head -c 2097152 /dev/zero
}
pg_restore() {
  case "$1" in
    --version) echo "fixture pg_restore" ;;
    --file=/dev/null) cat >/dev/null ;;
    --list)
      head -c 1 >/dev/null
      echo "1; 0 1 TABLE DATA public ${table_name:-alembic_version} fixture"
      # grep -q can quit with more than a pipe's worth of TOC left.
      printf '%2097152s\n' tail
      return "${list_status:-0}" ;;
    *) return 1 ;;
  esac
}
export -f pg_dump pg_restore

bash "$script" --dry-run

# A matching entry must not hide a failure from pg_restore itself.
if list_status=1 bash "$script" --dry-run > "$tmp/failed.log"; then
  echo "a failed --list was accepted" >&2
  exit 1
fi
grep -Fq 'check 3 failed (pg_restore --list)' "$tmp/failed.log"

if table_name=alembic_version_backup bash "$script" --dry-run > "$tmp/missing.log"; then
  echo "a similarly named table was accepted" >&2
  exit 1
fi
grep -Fq 'check 3 failed (TOC)' "$tmp/missing.log"
