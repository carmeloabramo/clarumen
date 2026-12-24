# Case study: Clarumen

Clarumen is an AI career coach and job-search workspace. I built it from May
to December 2026 for two reasons. The first was a problem that I and many
friends kept running into. The second was to learn, by doing it end to end,
how to build a full and complex product with today's LLM tools.

This page tells the product story: the problem, the bet, what makes it
different from asking a general chatbot, and what building it taught me. The
engineering detail is in the rest of `docs/`. Every decision has a dated entry
in [`13-decisions.md`](13-decisions.md).

## The problem

Mid-career job searches go wrong in the same ways again and again. People apply
to the wrong roles. They can't say clearly what they are good at. Their
professional identity is ten years out of date. They chase status over fit.

Most career tools work on the CV. They extract a document and match it to a
job ad. That helps someone who already knows where they're going, and it
does little for everyone else.

## The bet

The CV is the last step of a strategic process, not the product:

> Person → self-understanding → direction → positioning → narrative → CV → job

The target user is a mid-career professional with 8 to 15 years of
experience. These users come in two types, and each needs a different entry
point ([`PRODUCT.md`](../PRODUCT.md)):

- **The Optimizer** knows what they want and needs sharper execution.
- **The Searcher** is stuck or unsure. Coaching them on CV formatting first
  actively hurts them.

Onboarding separates the two from the first session.

## Why not just ask ChatGPT, Claude or Gemini?

A general chatbot is good at a single answer. A job search runs for weeks,
across dozens of applications and conversations. Clarumen is built for that
long run:

- **One profile that compounds.** Every feature reads from the same profile
  and writes back to it. That includes the coach, the job assessments, the
  CVs and the personality results. Session ten knows everything from sessions
  one to nine, structured, not buried in a chat history.
- **A structured career record.** Roles, achievements with metrics,
  credentials and values (Big Five, RIASEC, Schwartz) are kept as data, so
  each tailored CV picks from them instead of rewriting from scratch.
- **Fit before effort.** Paste a job ad or a link, and Clarumen scores it
  against the profile and explains the gaps before you spend an evening on a
  cover letter.
- **Claims you can check.** The tailoring prompt forbids invented facts.
  A second, independent pass then checks each experience bullet in the
  finished CV against the roles and achievements in the profile, and a
  Sources panel shows what backs each line and flags the ones it can't
  match.
- **Tuned, tested prompts.** Each of the 31 tasks has its own prompt, its own
  model pin and its own evals, rather than one general prompt for everything.
- **A coach with guardrails.** The coach is grounded in ICF competencies,
  motivational interviewing (OARS) and GROW. It sits behind five safety layers:
  distress detection, an off-topic guard, factual and CV-honesty rules,
  moderation, and proposals the user confirms instead of silent writes.
- **Bring your own assistant.** An MCP connector lets Claude, ChatGPT or any
  MCP client read the profile and push in jobs, notes and test results. Your
  usual assistant gets your career context, and everything it adds lands
  visibly in Clarumen.

## What I built

- **Coach.** Conversations that build self-understanding, then direction and
  positioning, and turn what they learn into profile updates you approve.
- **Career Base.** A timeline of roles, achievements and credentials that the
  coach enriches over time.
- **Jobs.** Fit assessment, tailored CVs and cover letters, and a pipeline
  with outcomes and debriefs.
- **Operator tools.** Admin pages for accounts and spend control, a versioned
  prompt editor, a Model lab for A/B runs of prompts across models, a
  moderation queue, a pay survey, an in-house funnel dashboard and a billing
  integration.
- **Four languages.** The interface and marketing site are available in
  English, Italian, Spanish and French.

## Decisions worth explaining

**EU-only by design.** Career data is personal, so the hosted version ran in
Frankfurt. Mail went through an EU region, and the LLM went through an EU
endpoint with zero data retention. That limited which models I could use.
Moving from AWS Bedrock to OpenRouter's EU endpoint took a privacy review of
its own.

**A model pinned per prompt.** Each prompt runs on the smallest model that
passes its evals: Haiku for 14 small tasks, Sonnet for the other 17, none on
Opus. That kept costs low enough for a free tier, and the Model lab makes the
choice a matter of evidence rather than taste.

**Human-in-the-loop writes.** The coach and the connector suggest, and the user
confirms. It is slower than letting the model write straight to the profile.
It is also the only way to build a profile people trust.

**Prompts as data.** All prompts live in the database, are versioned, and can
be edited at runtime from the admin pages. Every model call goes through one
function that enforces per-account budgets and logs usage.

## What building it taught me

I set out to run the whole product cycle myself, with AI tools at every step.

- **Research and strategy.** I wrote user types, segments and competitor
  price anchors, a bottom-up cost model per user, and the free and paid tiers
  that came out of it (the approach is in
  [`business-model.md`](business-model.md)).
- **Compliance.** I did a ROPA, a DPIA, an EU AI Act assessment and a DSAR
  procedure, and learned how much of product work is deciding what not to
  store.
- **Prompt tuning.** I rewrote prompts against named frameworks (ICF, OARS,
  GROW, STAR), with evals and a Model lab to compare models on real tasks.
- **Development.** About 1,500 commits, 298 database migrations and around
  2,300 backend tests, with a decision log of close to 400 entries.
- **Design and QA.** I ran design passes, accessibility checks, a risk-based
  bug hunt and security reviews.
- **Go-to-market.** I built an invite-only beta with a signup cap,
  complimentary access codes and a "would you pay?" survey, plus the
  marketing site.

On the tooling side, I built Clarumen with several AI coding tools: Claude
Code across the CLI, the desktop app and the web, plus OpenAI Codex and Google
Gemini. I adopted new features as they shipped. With Claude Code, that meant
subagents with tight permissions for the database, frontend, prompt and
security lanes; slash commands for postmortems and decisions; hooks; and
finally an MCP server of my own. The repo's `CLAUDE.md` and `.claude/` folder
show how that setup worked in practice.

## Run it yourself

Clarumen is open source under AGPL-3.0, and it runs on Docker Compose or as a
TrueNAS app. See [`32-self-hosting.md`](32-self-hosting.md).
