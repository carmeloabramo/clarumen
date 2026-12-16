#!/usr/bin/env bash
# Update a self-hosted Clarumen to the latest code on the current branch.
#
#   scripts/selfhost/update.sh
#
# Backs up first (migrations are forward-only: a restore is the only way
# back), pulls, rebuilds and restarts. The migrate service applies new
# database migrations before the API starts.
set -euo pipefail

cd "$(dirname "$0")/../.."
scripts/selfhost/backup.sh
git pull --ff-only
docker compose up -d --build
docker compose ps
echo "Updated. Database version:"
docker compose exec -T db psql -U clarumen -d clarumen -tAc "SELECT version_num FROM alembic_version"
