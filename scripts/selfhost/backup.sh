#!/usr/bin/env bash
# Local database + files backup for a self-hosted Clarumen.
#
#   scripts/selfhost/backup.sh [BACKUP_DIR]      (default: ./backups)
#
# Writes a custom-format pg_dump (restore with pg_restore) and a tarball of
# generated files, then keeps the newest KEEP (default 14) of each. Run it from
# the repo root, by hand before an update (update.sh does) and nightly from
# cron or a TrueNAS cron job. For an off-site copy, sync BACKUP_DIR elsewhere
# (rclone, ZFS replication) or set the BACKUP_* bucket in .env.
set -euo pipefail

cd "$(dirname "$0")/../.."
DIR="${1:-./backups}"
KEEP="${KEEP:-14}"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DIR"
chmod 700 "$DIR"

env_value() { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- || true; }
DATA_ROOT="$(env_value DATA_ROOT)"
FILES_DIR="$(env_value FILES_DIR)"
FILES_DIR="${FILES_DIR:-${DATA_ROOT:-./data}/files}"

echo "Dumping the database..."
docker compose exec -T db pg_dump -U clarumen -d clarumen -Fc > "$DIR/clarumen-$STAMP.dump.partial"
# A dump pg_restore cannot list is not a backup.
docker compose exec -T db pg_restore --list < "$DIR/clarumen-$STAMP.dump.partial" > /dev/null
mv "$DIR/clarumen-$STAMP.dump.partial" "$DIR/clarumen-$STAMP.dump"

if [ -d "$FILES_DIR" ]; then
  echo "Archiving generated files..."
  tar -czf "$DIR/clarumen-files-$STAMP.tar.gz" -C "$(dirname "$FILES_DIR")" "$(basename "$FILES_DIR")"
fi

ls -1t "$DIR"/clarumen-*.dump 2>/dev/null | tail -n +"$((KEEP + 1))" | xargs -r rm -f
ls -1t "$DIR"/clarumen-files-*.tar.gz 2>/dev/null | tail -n +"$((KEEP + 1))" | xargs -r rm -f
echo "Backup written to $DIR (clarumen-$STAMP)."
