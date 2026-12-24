<p align="center">
  <img src="frontend/public/favicon.svg" alt="Clarumen logo" width="88" />
</p>

<h1 align="center">Clarumen: open-source AI career coach</h1>

<p align="center">
  <strong>A self-hosted career coach and job-search workspace that learns who you are.</strong><br />
  Career coaching, job-fit scoring, tailored CVs, cover letters and interview prep, all built on one profile that gets sharper every time you use it.
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-4E7963" alt="License: AGPL-3.0" /></a>
  <img src="https://img.shields.io/badge/self--hosted-Docker%20Compose-4E7963" alt="Self-hosted with Docker Compose" />
  <img src="https://img.shields.io/badge/LLM-Claude-4E7963" alt="Powered by Claude" />
  <img src="https://img.shields.io/badge/languages-EN%20%C2%B7%20IT%20%C2%B7%20ES%20%C2%B7%20FR-4E7963" alt="English, Italian, Spanish, French" />
  <a href="https://github.com/carmeloabramo/clarumen/actions/workflows/ci.yml"><img src="https://github.com/carmeloabramo/clarumen/actions/workflows/ci.yml/badge.svg" alt="CI status" /></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="docs/case-study.md">Case study</a> ·
  <a href="docs/32-self-hosting.md">Self-hosting guide</a> ·
  <a href="docs/README.md">Docs</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

<p align="center">
  <img src="docs/assets/readme/what-clarumen-knows.png" alt="Clarumen's 'What Clarumen knows about you' page: a suggestion learned from the user's edits to tailored CVs, waiting for confirmation, next to the preferences every tool follows" width="860" />
</p>

---

Most career tools treat the job hunt as **Person → Resume → Job**. They polish a document and
forget you. Clarumen treats it as **Person → Self-understanding → Direction → Positioning →
Narrative → Resume**. The CV is the last step of a strategy, not the product.

Clarumen is a full web app you run on your own machine (a NAS, a home server or a small VPS)
with your own Claude API key. Your career history, coaching sessions and documents stay in your
own Postgres database.

> **About this project.** I built Clarumen solo, from May to December 2026, to solve a problem my
> friends and I kept hitting and to learn how to ship a complex product end to end with AI tools:
> research, prompt tuning, development, design, QA, compliance and go-to-market. The
> [case study](docs/case-study.md) tells that story; [How it was built](#how-it-was-built) has the
> short version.

## Why Clarumen

- **One profile that compounds.** Every tab feeds the same profile: your career history, master
  CVs, achievements, personality results, preferences and what the coach remembers. A job
  assessment, a tailored CV and a coaching session all read from it, and what you do in one
  improves the others. Clarumen notices patterns (say, you delete the summary from every tailored
  CV) and suggests a preference. Nothing is used until you confirm it.
- **A coach, not a chatbot.** The career coach follows the GROW model (Goal, Reality, Options,
  Will), remembers past sessions, tracks your commitments and turns a conversation into lasting
  notes for your profile, for you to review.
- **Honest job fit.** Paste a job ad and get a scored match and gap report that cites evidence
  from your own history, with the CV it recommends and talking points for the interview.
- **Claims you can check.** Tailored CVs can't invent facts. A second, independent pass checks
  every bullet against your roles and achievements, and a Sources panel shows what backs each
  line and flags what it can't match.
- **Yours to run.** Docker Compose, one Postgres database, no Redis and no paid service other
  than the LLM. Password or Google sign-in; no email provider needed.
- **Works from Claude.** A built-in MCP server lets Claude read your profile and save jobs,
  notes and achievements to Clarumen from any chat.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/assets/readme/fit-report.png" alt="Fit report for a Senior Product Manager role: a one-line read, the one gap to be honest about with a mitigation, and the asks the profile meets" /><br /><sub><b>Fit report</b>: an honest read of a job ad against your own history</sub></td>
    <td width="50%"><img src="docs/assets/readme/coach-conversation.png" alt="Coach conversation comparing two offers, with GROW stages and a tone switch at the top" /><br /><sub><b>Coach</b>: a conversation that starts from what it already knows about you</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/assets/readme/today.jpg" alt="Today page: a recommended next step and open loops, such as an interview with no prep yet" /><br /><sub><b>Today</b>: the next step that matters, from everything you've done</sub></td>
    <td width="50%"><img src="docs/assets/readme/applications.jpg" alt="Applications kanban board with columns To assess, Applied, Interview, Offer and Closed" /><br /><sub><b>Applications</b>: every opportunity from first look to offer</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/assets/readme/your-career.jpg" alt="Your Career page with personal details, roles and a prompt to start a development conversation" /><br /><sub><b>Your career</b>: roles and proof in your own words</sub></td>
    <td width="50%"><img src="docs/assets/readme/coach.jpg" alt="Career coach start page with coach memory, a focus field and guided programs" /><br /><sub><b>Coach home</b>: memory, a focus field and guided programs</sub></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/assets/readme/admin-prompts.jpg" alt="Admin prompt editor listing every agent prompt with its version, model and thinking effort" /><br /><sub><b>Admin</b>: every prompt versioned and editable, with its model and thinking effort</sub></td>
  </tr>
</table>

<sub>Screens show the built-in sample account (Admin → Demo), not real people.</sub>

## Features

### Understand yourself

- **Career coach** with GROW stages, a choice of tone (facilitative, balanced, directive), memory
  across sessions, commitments and session summaries.
- **Personality assessments**: Big Five, RIASEC interests, work importance and work agency. The
  results feed every other tool.
- **Today**: an optional mood check-in, a weekly reflection and what changed since your last visit.
- **What Clarumen knows**: one page that shows everything the app has learned about you, so you
  can correct it.

### Build your career base

- **Career history**: roles, education, certifications, courses, volunteering, publications,
  patents and interests. Import from an uploaded CV or pasted text, then edit anything.
- **Strategy library**: up to three master CVs (one per target role), an achievement library, a
  positioning statement, a LinkedIn profile draft and a generated career brief.

### Apply with a strategy

- **Job assessment**: a scored match and gap analysis for any job ad, run in the background.
- **CV tailoring**: a role-specific CV, exported as an ATS-friendly PDF (three templates) or DOCX.
- **Cover letters**: from the same profile, in the same formats.
- **Interview prep and mock interviews**: likely questions, the concerns a hiring manager will
  have, which of your stories answer them, and a practice loop.
- **Guided programs** for choosing between offers, making the case for a promotion, negotiating
  salary and testing whether a role fits.
- **Applications board**: a kanban board from first look to offer.

### Run your own instance

- **Admin**: users, per-account LLM spend and daily caps, prompt editing with version history,
  a model lab to compare LLMs on fixed test suites, moderation, invites and service health.
- **Four languages**: English, Italian, Spanish and French. The interface language is separate
  from your CV language, so you can use the app in Italian and write a CV in English.
- **Claude connector (MCP)**: 20 tools over OAuth to read your profile and save to it from Claude.

## Quick start

You need Docker with Compose, about 3 GB of RAM and an
[Anthropic API key](https://console.anthropic.com/) (or an OpenRouter key).

```bash
git clone https://github.com/carmeloabramo/clarumen.git
cd clarumen
cp .env.example .env && chmod 600 .env
# Fill in POSTGRES_PASSWORD, SESSION_SECRET and DATA_ENCRYPTION_KEY
# (openssl rand -hex 32 each), BASE_URL, CORS_ORIGINS and ANTHROPIC_API_KEY.
docker compose up -d --build
docker compose run --rm api python -m app.cli create-admin you@example.com --name "Your Name"
docker compose run --rm api python -m app.cli single-user
```

Open your `BASE_URL` and sign in. `single-user` closes sign-ups so the instance is yours alone.

HTTPS behind a reverse proxy, Google sign-in, the Claude connector, backups and updates are in
the [self-hosting guide](docs/32-self-hosting.md).

## How it works

```
Browser ── nginx (web) ── FastAPI (api) ── Postgres 16
                              │              ├─ your data
                              │              ├─ job queue
                              │              └─ sessions and rate limits
                              ├── worker   runs job assessments from the queue
                              ├── cron     nightly retention, coach memory and profile pass
                              └── Claude   via the Anthropic API or OpenRouter
```

- **Agents**: each task (coach, job assessment, CV tailoring, cover letter, interview prep,
  extraction and more) has its own prompt, stored in the database and editable from the admin
  panel. Your profile is assembled once per request and sent with prompt caching, so the shared
  context stays cheap. See [docs/05-agents.md](docs/05-agents.md).
- **Prompts as tested code**: 31 tasks, each with its own prompt, a pinned model (Haiku 5.5 for
  14 small tasks, Sonnet 5.5 for the rest) and test cases. A Model lab runs the same cases
  across models side by side, and CI blocks a prompt change unless its eval results match or
  beat the previous version, or the drop is explained.
- **Safety**: a fast distress check and an off-topic guard run before the coach answers. CV
  honesty rules, a moderation queue and confirm-before-save writes cover the rest.
- **Documents**: PDFs rendered with WeasyPrint, DOCX with pandoc, stored on the local disk or in
  any S3-compatible bucket.

| Layer | Tech |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2.0, Alembic |
| Frontend | React 18, TypeScript (strict), Vite, Tailwind CSS, shadcn/ui, TipTap |
| Database | Postgres 16 (data, job queue, rate limiter and sessions) |
| LLM | Claude Sonnet and Haiku, via the Anthropic API or OpenRouter |
| Deployment | Docker Compose |

## How it was built

One person, about eight months, with AI coding tools at every step: Claude Code (CLI, desktop
and web), OpenAI Codex and Google Gemini.

- **Scale**: about 1,500 commits, 298 database migrations, about 2,300 backend tests and a
  frontend test suite, with CI on every push.
- **Decisions in writing**: close to 400 dated entries in the [decision log](docs/13-decisions.md),
  from the model choice to why profile writes always wait for the user.
- **The whole product cycle**: user research and segments, a [business model](docs/business-model.md),
  privacy work (ROPA, DPIA, an [EU AI Act assessment](docs/17-eu-ai-act-assessment.md)),
  [usability test scripts](docs/19-usability-test-scripts.md), design and accessibility passes,
  a risk-based bug hunt, security reviews, a marketing site and an invite-only beta.
- **An AI-native workflow**: [`CLAUDE.md`](CLAUDE.md) holds the project conventions, and
  `.claude/` defines subagents with narrow permissions (database, frontend, prompts, security,
  code review) and slash commands for postmortems and decisions.

## Documentation

| Doc | Read it to… |
|---|---|
| [Self-hosting](docs/32-self-hosting.md) | Install, secure, back up and update your instance |
| [Case study](docs/case-study.md) | Why Clarumen was built, and what building it taught |
| [Product brief](PRODUCT.md) | Understand the thinking behind the product |
| [Business model](docs/business-model.md) | See how tiers and costs were approached |
| [Architecture](docs/01-architecture.md) | See how the system fits together |
| [Data model](docs/02-data-model.md) | Navigate the schema or write a migration |
| [Agents](docs/05-agents.md) | Understand or change an LLM task |
| [Environment](docs/08-environment.md) | Look up a setting |
| [Roadmap](docs/09-roadmap.md) | See what is built and what is next |
| [Decisions](docs/13-decisions.md) | Find out why something is the way it is |
| [Architecture decision records](docs/decisions/) | Read the four foundational ADRs |
| [CV golden rules](docs/16-cv-golden-rules.md) | The rubric every generated CV follows |

The full index is in [docs/README.md](docs/README.md).

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) for the branch and
commit conventions, and the [code of conduct](CODE_OF_CONDUCT.md). Report security problems
privately as described in [SECURITY.md](SECURITY.md). The repo also ships a `CLAUDE.md` and Claude Code subagents in
`.claude/agents/`, if you work with Claude Code.

## License

Clarumen is released under the [GNU Affero General Public License v3.0](LICENSE). You can use,
change and self-host it freely. If you offer a modified version to others over a network, you
must publish your changes under the same license.

[NOTICE.md](NOTICE.md) adds one term under the license's section 7(b): keep the copyright
notice and the "Clarumen by Carmelo Abramo" credit, with its link to this repository, visible in
the app.

**Commercial licences** are available on request if the AGPL doesn't fit your use. Get in touch
through [my GitHub profile](https://github.com/carmeloabramo).

Built by [Carmelo Abramo](https://github.com/carmeloabramo).
