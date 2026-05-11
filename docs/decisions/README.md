# Architecture Decision Records

Significant technical decisions are recorded here so future contributors understand *why* the system is shaped the way it is, not just *what* it does.

| # | Decision | Status |
|---|----------|--------|
| [0001](./0001-magic-link-auth.md) | Magic-link email authentication | Accepted |
| [0002](./0002-two-cookie-sessions.md) | Two-cookie session model (account + profile) | Accepted |
| [0003](./0003-llm-agent-architecture.md) | Synchronous LLM calls, no task queue | Accepted |
| [0004](./0004-self-hosted-deployment.md) | Self-hosted Docker target, no managed cloud | Accepted |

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
