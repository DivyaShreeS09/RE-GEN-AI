#!/usr/bin/env bash
# Logical PostgreSQL backup of the release stack.
# Usage: REGEN_RELEASE_DIR=/secure/dir ops/backup.sh [backup_dir]
# Credentials stay inside the postgres container environment; nothing secret is printed or put in the file name.
set -euo pipefail
: "${REGEN_RELEASE_DIR:?Set REGEN_RELEASE_DIR to the directory holding postgres.env and backend.env}"
dest="${1:-./backups}"
mkdir -p "$dest"
umask 077
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
file="$dest/regen-$stamp.dump"
compose=(docker compose -f "$(dirname "$0")/../compose.release.yaml")
"${compose[@]}" exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner' > "$file"
if [ ! -s "$file" ]; then
  mv "$file" "$file.failed"
  echo "Backup is empty; kept as $file.failed for inspection." >&2
  exit 1
fi
# A custom-format archive must list cleanly before it counts as a backup.
"${compose[@]}" exec -T postgres pg_restore --list < "$file" > /dev/null
sha256sum "$file" > "$file.sha256"
echo "Backup written: $file ($(wc -c < "$file") bytes). Keep a copy off this machine and rehearse a restore."
