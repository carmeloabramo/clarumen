#!/bin/sh
# Nightly backup: pg_dump + tar of pdfs. Retention 14 days.
set -eu

DATE=$(date -u +%Y%m%d-%H%M%S)
OUT_DIR=/backups
mkdir -p "$OUT_DIR"

echo "[$(date)] backup start"

PGPASSWORD="$POSTGRES_PASSWORD" pg_dump \
  -h "${POSTGRES_HOST:-db}" \
  -U "$POSTGRES_USER" \
  -d "$POSTGRES_DB" \
  --no-owner --no-acl \
  | gzip > "$OUT_DIR/db-$DATE.sql.gz"

if [ -d /data/pdfs ] && [ "$(ls -A /data/pdfs 2>/dev/null)" ]; then
  tar -czf "$OUT_DIR/pdfs-$DATE.tar.gz" -C /data pdfs
fi

# Retention
find "$OUT_DIR" -name "db-*.sql.gz" -type f -mtime +14 -delete
find "$OUT_DIR" -name "pdfs-*.tar.gz" -type f -mtime +14 -delete

echo "[$(date)] backup done"
