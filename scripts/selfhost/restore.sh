#!/usr/bin/env bash
# Restore a pg_dump into a self-hosted Clarumen (first install or disaster
# recovery). REPLACES the current database.
#
#   scripts/selfhost/restore.sh path/to/clarumen-YYYYMMDD-HHMMSS.dump
#
# The dump may come from another Clarumen install (for example the hosted
# one). No column is encrypted with DATA_ENCRYPTION_KEY yet (2026-12), so this
# install's own key is fine; if that changes, use the source install's key.
set -euo pipefail

cd "$(dirname "$0")/../.."
DUMP="${1:?usage: restore.sh <dump file>}"
read -r -p "This replaces the Clarumen database with $DUMP. Type 'restore' to go on: " ok
[ "$ok" = "restore" ] || { echo "Stopped."; exit 1; }

docker compose stop api worker cron web
docker compose up -d db
docker compose exec -T db sh -c 'until pg_isready -U clarumen -d clarumen; do sleep 1; done'
docker compose exec -T db dropdb -U clarumen --if-exists clarumen
docker compose exec -T db createdb -U clarumen clarumen
# --no-owner: the source database may have used another role name.
docker compose exec -T db pg_restore -U clarumen -d clarumen --no-owner --no-acl < "$DUMP"
docker compose up -d
echo "Restored. Database version:"
docker compose exec -T db psql -U clarumen -d clarumen -tAc "SELECT version_num FROM alembic_version"
