# Architecture Decision Records

Significant technical decisions are recorded here so future contributors understand *why* the system is shaped the way it is, not just *what* it does.

> **Superseded ADRs are kept as written** — that is the point of an append-only record. Check the Status column before treating any of them as current; three of the four below have been reversed. The larger, active decision log is `docs/13-decisions.md`.

| # | Decision | Status |
|---|----------|--------|
| [0001](./0001-magic-link-auth.md) | Magic-link email authentication | Accepted |
| [0002](./0002-two-cookie-sessions.md) | Two-cookie session model (account + profile) | ⛔ **Superseded** (2026-05-14, migration `0033`) — profiles collapsed into accounts; one `ja_session` cookie carrying an opaque session id. See `docs/06-auth.md`. |
| [0003](./0003-llm-agent-architecture.md) | Synchronous LLM calls, no task queue | ⛔ **Superseded** (2026-06-06, migration `0146`) — durable `assessment_queue` + a dedicated worker process (`app/worker.py`, `clarumen-worker` on Render). |
| [0004](./0004-self-hosted-deployment.md) | Self-hosted Docker target, no managed cloud | ⛔ **Superseded** (2026-08-20) — migrated to Render + Cloudflare Pages/R2 + AWS Bedrock EU. See `docs/07-deployment.md`. |

## Template

```markdown
# ADR-NNNN: Title

## Context
What situation prompted this decision?

## Decision
What was decided?

## Consequences
What are the trade-offs? What becomes easier or harder?
```
