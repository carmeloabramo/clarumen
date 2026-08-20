# ADR-0004: Self-hosted Docker target, no managed cloud

> ⛔ **SUPERSEDED 2026-08-20.** Production moved to Render (api/worker/cron + managed Postgres, Frankfurt) + Cloudflare Pages (SPA) + Cloudflare R2 (artefacts, EU) + AWS Bedrock `eu-central-1`. The NAS is stopped. Retained as a record of the original reasoning — and note its own closing line predicted "the same images can run on Fly.io, Render, or ECS", which is what happened. Current topology: `docs/07-deployment.md`.


## Context

The application could be deployed as a managed SaaS (Render, Railway, Fly.io, AWS ECS) or as a self-hosted Docker application on a personal NAS or VPS.

## Decision

Self-hosted Docker, primary target TrueNAS Scale 24.10. Images published to GHCR. Deployment via docker-compose.

## Consequences

- **No cloud costs.** The NAS already exists. Running cost is electricity.
- **Data stays local.** Career data (CVs, assessments, API keys) never leaves the home network.
- **No multi-tenant concerns.** Auth, rate limiting, and billing are simpler at personal scale.
- **Ops burden on the owner.** Backups, upgrades, and monitoring are manual. Mitigated by: ZFS snapshots (native TrueNAS), image pinning with GHCR, and a simple upgrade procedure (`docker compose pull && up`).
- **TrueNAS Custom App UX is limited.** The TrueNAS UI for Docker apps is less polished than Portainer or direct compose. The `truenas-app.yaml` file is maintained manually and kept out of git (personal install details, not product code).
- **Transition to SaaS is planned** (Phase 4). The docker-compose architecture maps cleanly to container platforms — the same images can run on Fly.io, Render, or ECS with minimal changes.
