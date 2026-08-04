# Usability test scripts — task-based sessions (P4)

**Why this document exists.** The 2026-08-04 UX assessment (PRs #50-#52) diagnosed the
product's "overwhelm" as duplication, invisible programs, and naming drift rather than
nav count — and its P4 rule is *measure before cutting*. The quantitative half is the
surface-view telemetry shipped alongside this document. This is the qualitative half:
two task-based scenarios per persona, ready to run with 3-5 users each. Overwhelm shows
up as hesitation and backtracking, not as opinions — these scripts observe behaviour,
not preferences.

**Method.** Moderated, ~30 minutes, think-aloud. Use a seeded test account per scenario
(state described below). Do not help; when the participant stalls, note where and ask
"what would you try next?" once, then let them continue or fail. Record: path taken
(screens in order), time to first meaningful action, count of backtracks (returning to a
previously-visited screen without having acted), and verbatim confusion quotes.

**Recruiting.** Mid-career professionals, 8-15 years of experience (the primary persona
in `PRODUCT.md`), no prior exposure to Clarumen. 3-5 per persona is enough — the aim is
locating friction, not statistical significance.

---

## Persona A — the Searcher (unclear direction, coach-first path)

**Account seed:** fresh account, onboarding completed as searcher, one closed coach
session, empty career base, no jobs.

### Task A1 — "You're stuck — figure out what to do"

> "You feel stuck in your current job and you're not sure what your next move should
> be. Use the app to make progress on that — whatever progress means to you."

- **Success:** reaches the coach and engages (sends ≥1 message), OR deliberately reaches
  another surface and can explain why it helps their goal.
- **Watch for:** does the Home hero vs. checklist read as one recommendation or two
  competing ones? Do they open "This week"? Do the six nav labels map to their intent
  (can they say what "Strategy Library" is before clicking it)?
- **Probe afterwards:** "Before clicking anything — what did you think each of the six
  tabs contained?" (naming-drift check; note every mismatch verbatim.)

### Task A2 — "Pick up where you left off"

> "You used the app's coach last week. Continue that work."

- **Success:** finds the past session (history panel) or resumes/starts appropriately,
  AND can say what the coach already knows about them (memory card noticed).
- **Watch for:** do they see "What the coach remembers"? Do they find Past sessions
  unprompted? Do they expect the coach to remember, and does the UI confirm it before
  they commit to starting?

---

## Persona B — the Optimizer (clear target, tools-first path)

**Account seed:** career base imported (3 roles), one composed master CV, three jobs on
the board — two with status Offer, one assessed with a fit report.

### Task B1 — "You got an offer — get help deciding"

> "Two companies have made you offers. Use the app to help you decide between them."

- **Success:** reaches `/decide-offer` (via the board banner, the Programs page, the
  coach page link, or Help) and starts the comparison.
- **Watch for:** which of the four routes they take (this directly measures whether the
  Programs index earns its place); whether they see the offer banner on the board at
  all; whether any locked-door message appears and what they do next.

### Task B2 — "Tailor and send"

> "You've found a job ad you like [hand them a printed ad]. Get an application-ready CV
> for it out of the app."

- **Success:** adds the job, reaches the Tailor tab, produces a PDF.
- **Watch for:** click-path length vs. the ~7-9 click warm path from the assessment;
  hesitation inside JobDetail's 8 tabs (which tabs do they open by mistake?); whether
  the "Fit report" tab name reads correctly against nav "Assessments" (the collision was
  renamed — verify the fix lands with real users).

---

## After each session

1. Ask the two mental-model questions: "What does this product think the right order of
   working is?" (compare against the 7-stage path) and "Which parts of the app do you
   feel you haven't seen?" (invisible-surface check).
2. Log results per task: success / assisted / fail, time, backtracks, quotes.
3. File findings against the assessment's P3 candidates (Strategy Library tab demotion,
   JobDetail tab grouping) — the decision rule stays *measure before cutting*: a tab
   gets demoted only when both the telemetry and these sessions agree it is unused or
   mislocated.
