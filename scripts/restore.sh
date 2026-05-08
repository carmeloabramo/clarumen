#!/bin/sh
# Restore a Postgres dump into the running db container.
# Usage: ./scripts/restore.sh data/backups/db-20260508-031500.sql.gz
set -eu

if [ $# -ne 1 ]; then
  echo "Usage: $0 <db-YYYYMMDD-HHMMSS.sql.gz>"
  exit 1
fi

DUMP=$1
if [ ! -f "$DUMP" ]; then
  echo "File not found: $DUMP"
  exit 1
fi

echo "Restoring $DUMP ..."
gunzip -c "$DUMP" | docker compose exec -T db psql -U "${POSTGRES_USER:-jobapplier}" -d "${POSTGRES_DB:-jobapplier}"
echo "Done."
