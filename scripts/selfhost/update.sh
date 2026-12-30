#!/usr/bin/env bash
# Update a self-hosted Clarumen.
#
#   scripts/selfhost/update.sh         # newest release
#   scripts/selfhost/update.sh main    # newest code on main, released or not
#
# Backs up first (migrations are forward-only: a restore is the only way
# back), checks out the new version, rebuilds and restarts. The migrate service
# applies new database migrations before the API starts.
set -euo pipefail

cd "$(dirname "$0")/../.."

case "${1:-release}" in
  release)
    git fetch --tags origin
    target="$(git tag -l 'v*' --sort=-v:refname | sed -nE '/^v[0-9]+\.[0-9]+\.[0-9]+$/{p;q;}')"
    if [ -z "$target" ]; then
      echo "No release found." >&2
      exit 1
    fi
    # Going back to an older release would run old code on a newer database.
    if ! git merge-base --is-ancestor HEAD "$target"; then
      echo "This install has commits that are not in $target, the newest release." >&2
      echo "Wait for the next release, or run: scripts/selfhost/update.sh main" >&2
      exit 1
    fi
    ;;
  main)
    git fetch origin main
    target=main
    ;;
  *)
    echo "Usage: scripts/selfhost/update.sh [main]" >&2
    exit 2
    ;;
esac

scripts/selfhost/backup.sh
if [ "$target" = main ]; then
  git checkout main
  git merge --ff-only origin/main
else
  git -c advice.detachedHead=false checkout "$target"
fi
docker compose up -d --build
docker compose ps
echo "Updated to $target. Database version:"
docker compose exec -T db psql -U clarumen -d clarumen -tAc "SELECT version_num FROM alembic_version"
