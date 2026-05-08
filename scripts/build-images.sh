#!/bin/sh
# Build the three custom images locally and tag them for the TrueNAS Custom App YAML.
# Run this once on the TrueNAS box (via SSH) before creating the Custom App.
# Re-run after `git pull` to upgrade.
set -eu

TAG="${TAG:-latest}"

cd "$(dirname "$0")/.."

echo "Building jobapplier/api:${TAG}"
docker build -t "jobapplier/api:${TAG}" ./backend

echo "Building jobapplier/web:${TAG}"
docker build -t "jobapplier/web:${TAG}" ./frontend

echo "Building jobapplier/backup:${TAG}"
docker build -t "jobapplier/backup:${TAG}" ./backup

echo
echo "Done. Images:"
docker images | grep '^jobapplier/' || true
