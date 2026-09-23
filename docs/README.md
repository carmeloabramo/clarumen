# Clarumen — Documentation Index

Start here. Read in this order if you're new to the codebase.

| # | Doc | Read when you need to... |
|---|-----|--------------------------|
| 01 | [Architecture](./01-architecture.md) | Understand the system shape end-to-end |
| 02 | [Data Model](./02-data-model.md) | Navigate the schema or write a migration |
| 03 | [Backend](./03-backend.md) | Add an endpoint, service, or agent |
| 04 | [Frontend](./04-frontend.md) | Add a page or component |
| 05 | [Agents](./05-agents.md) | Understand or modify an LLM task |
| 06 | [Auth](./06-auth.md) | Understand the login flow or session model |
| 07 | [Deployment](./07-deployment.md) | **Production topology** — what runs where, what deploys it, DNS, rollback |
| 08 | [Environment](./08-environment.md) | Find what an env var does |
| 09 | [Roadmap](./09-roadmap.md) | Understand what's built and what's next |
| 10 | [Conventions](./10-conventions.md) | Follow existing code and git style |

| 11 | [Cloud architecture](./11-cloud-architecture.md) | ⛔ Historical — an abandoned Vercel/Fly/Supabase target |
| 12 | [Cloud migration checklist](./12-cloud-migration-checklist.md) | ⛔ Historical — same; superseded by `cloud-migration-status.md` |
| 13 | [Decisions](./13-decisions.md) | Why something is the way it is (ADR log) |
| 14 | [Pricing](./14-pricing.md) | Tiers, quotas, unit economics |
| 15 | [UAT readiness](./15-uat-readiness-assessment.md) | 📌 Dated snapshot (2026-05-26) |
| 16 | [CV golden rules](./16-cv-golden-rules.md) | The CV quality rubric |
| 17 | [EU AI Act](./17-eu-ai-act-assessment.md) | Risk-tier classification + Art. 50 transparency |
| 18 | [DPIA draft](./18-dpia-draft.md) | GDPR Art. 35 — **DRAFT, no counsel engaged** |
| 19 | [Usability test scripts](./19-usability-test-scripts.md) | Task-based test protocol |
| 20 | [Backup & restore](./20-backup-and-restore.md) | **LIVE since 2026-08-22** — how the off-platform backup works, the retention schedule, the Art. 17 position, and the restore runbook |
| 29 | [Identity & accounts](./29-identity-and-accounts.md) | **Which email for what, across all projects** — provider logins, AWS account roots, public addresses, machine senders |
| — | [Cloud migration status](./cloud-migration-status.md) | Live migration record + what is still open |

Architecture decisions are recorded in [`decisions/`](./decisions/README.md) — **check the
Status column**, three of the four are superseded. The larger active log is
[`13-decisions.md`](./13-decisions.md).
