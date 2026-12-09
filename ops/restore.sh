#!/usr/bin/env bash
# Restore a backup into a SCRATCH database and validate it. It never touches the live database.
# Usage: REGEN_RELEASE_DIR=/secure/dir ops/restore.sh backups/regen-<stamp>.dump
set -euo pipefail
: "${REGEN_RELEASE_DIR:?Set REGEN_RELEASE_DIR}"
file="${1:?Give the backup file}"
[ -f "$file" ] || { echo "No such backup." >&2; exit 1; }
[ ! -f "$file.sha256" ] || sha256sum --check "$file.sha256"
compose=(docker compose -f "$(dirname "$0")/../compose.release.yaml")
scratch="regen_restore_check"
"${compose[@]}" exec -T postgres sh -c "dropdb -U \"\$POSTGRES_USER\" --if-exists $scratch && createdb -U \"\$POSTGRES_USER\" $scratch"
"${compose[@]}" exec -T postgres sh -c "pg_restore -U \"\$POSTGRES_USER\" -d $scratch --no-owner --exit-on-error" < "$file"
echo "Validation (scratch database $scratch):"
"${compose[@]}" exec -T postgres sh -c "psql -U \"\$POSTGRES_USER\" -d $scratch -At \
  -c \"SELECT 'schema_revision', version FROM regen_schema_revision\" \
  -c \"SELECT 'tables', count(*) FROM information_schema.tables WHERE table_schema='public'\" \
  -c \"SELECT 'sites', count(*) FROM facility_sites\" \
  -c \"SELECT 'observations', count(*) FROM hw_observations\" \
  -c \"SELECT 'alerts', count(*) FROM mon_alerts\""
"${compose[@]}" exec -T postgres sh -c "dropdb -U \"\$POSTGRES_USER\" $scratch"
echo "Restore validated; scratch database dropped. For a real restore stop backend, worker and monitor first (docs/OPERATIONS.md)."
