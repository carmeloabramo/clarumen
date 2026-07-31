# EU AI Act Assessment

First-pass compliance mapping of Regulation (EU) 2024/1689 (the "AI Act")
onto Clarumen's actual product behavior, done from the codebase outward. No
prior mention of the AI Act existed anywhere in this repo before this
document — GDPR is extensively mapped (see `docs/11-cloud-architecture.md`
and `docs/12-cloud-migration-checklist.md`'s compliance section), the AI Act
was not.

> **This is not legal advice.** I am not a lawyer. This document applies my
> understanding of the Act's structure to how this codebase actually behaves,
> with confidence levels marked throughout. The two classification calls in
> §2 are the ones that matter most — get qualified EU AI-Act counsel to
> confirm them before treating either conclusion as final. The cost of
> confirming is trivial next to the cost of guessing wrong in either
> direction (over-caution paralyzes the product for no reason; under-caution
> creates real regulatory exposure).

**Legend** (same convention as `docs/12-cloud-migration-checklist.md`):
- 🔴 **P0** — confirm/fix before public launch
- 🟠 **P1** — fix soon after, before scaling past friends-and-family
- 🟡 **P2** — hygiene, revisit as the org/product grows

---

## 1. Role classification

Clarumen is the **provider** — not merely a deployer — of each user-facing
AI system it builds on top of the Anthropic Claude API (the coach, the job
assessor, the CV/cover-letter generators, interview prep, LinkedIn content,
etc.). Integrating a general-purpose AI (GPAI) model into your own product
and shipping it under your own brand makes you the provider of that
integrated system; Anthropic remains the GPAI-model provider, carrying its
own separate Chapter V obligations for the model itself.

This matters because "provider" obligations (technical documentation, risk
management, transparency, record-keeping — scaled to whatever risk tier a
given system lands in) attach to Clarumen directly. They are not satisfied
by Anthropic's own compliance work, though Clarumen's obligations do depend
on receiving adequate information from Anthropic about the underlying model
(see §3).

Territorial scope isn't in question: the Act applies wherever an AI system's
output is used in the EU regardless of where the provider is established,
and Clarumen is EU-data-residency-focused with an EU user base already.

## 2. Per-feature risk tiering — two pivotal calls, plus transparency

### 2a. Annex III, point 4 (Employment) — high-risk category

Annex III(4) covers AI systems intended for recruitment/candidate filtering,
or to decide on promotion, task allocation, or performance monitoring of
workers — read as a whole, this is squarely aimed at tools used **by or for
employers** to make decisions about candidates/workers.

Clarumen's assessor scores a job ad against the *candidate's own* career
data, for the *candidate's own* decision (should I apply / how do I frame
my CV for this role). No employer ever sees or acts on a Clarumen score;
Clarumen is not sold to or used by employers as a filtering tool. The same
reasoning extends to the promotion and negotiation coaching features — they
help an individual navigate *their own* promotion/negotiation, not an
employer's decision about that person.

**Working conclusion: likely outside Annex III(4)**, because the Act's
high-risk framework keys off intended purpose/deployment direction, not
subject matter alone — and here the direction is candidate-side, advisory,
self-directed. This is the single highest-stakes call in this document
precisely because the subject matter (jobs, promotion, negotiation) sits
right next to the regulated category even though the direction of use
differs. 🔴 **Confirm with counsel before relying on this.**

### 2b. Article 5(1)(f) — prohibited emotion recognition

Article 5(1)(f) prohibits emotion-recognition systems "in the areas of
workplace and education," except for medical or safety reasons.
`backend/app/agents/safety.py` runs a Haiku classifier that infers distress/
crisis signal from the user's chat text (`check_distress`, `safety.py:181-
232`) and short-circuits the coach turn into a scripted, localized
crisis-handoff message with hotline resources (`safety.py:128-157`) when it
trips. `MoodLog` (1-5 self-reported score + optional note) separately feeds
the coach's system-prompt context (`backend/app/agents/__init__.py:765-807`).

Two facts point toward **likely not triggered**:
- The Act's "emotion recognition" definition is tied to processing of
  **biometric data** — inferring distress from what someone *types* is a
  materially different technical category from, say, facial- or voice-based
  emotion recognition. Text-sentiment classification over chat content does
  not obviously fall under the biometric-data-anchored definition.
- Even if it did, the prohibition targets workplace-*deployment* (an
  employer imposing emotion recognition on workers), not a voluntary
  personal coaching tool an individual uses on themselves.

Same "confirm with counsel" flag applies — this deserves real scrutiny
precisely because the product does touch workplace-adjacent topics
(promotion, negotiation coaching sit right next to "workplace" as a
keyword, even though the deployment relationship is personal/voluntary, not
employer-over-worker).

### 2c. Article 50 — transparency obligations (limited-risk tier)

These apply **regardless of how 2a/2b land** — they're a separate, lower
bar that catches systems interacting with people or generating content,
independent of the high-risk/prohibited analysis above.

- **50(1) — AI-interaction disclosure.** Systems intended to interact
  directly with natural persons must make that clear to users, unless
  obvious from context. **Current gap**: no explicit, persistent "you're
  interacting with an AI system" statement exists inside the coach chat UI
  itself. What exists today is indirect — a privacy note ("Sent to
  Anthropic (US) for processing," `CoachChat.tsx:296-299`, only shown in
  the empty-conversation state) and Help-page copy explicitly framing the
  coach as "not a chatbot" (`en.json:427-428`) — which, read charitably, is
  a UX/positioning statement about multi-turn depth, but doesn't function
  as an AI-interaction disclosure and could arguably read the opposite way
  to a casual reader. See §4 P0.
- **50(2) — synthetic content marking.** Tailored CVs, cover letters, and
  similar generated documents are drafted, then reviewed and edited by the
  user before use (`TailoringView.tsx`'s editable TipTap field, confirmed
  no auto-submission path exists anywhere in the codebase — the only
  "auto-apply" references found are FAQ copy explicitly disclaiming that
  Clarumen does this, `en.json:1625,1825-1826`). This human-editorial-
  responsibility pattern likely takes it outside the strict machine-
  readable-marking expectation the way an unreviewed, auto-published AI
  image generator would face it — worth a one-line confirmation, not a
  structural fix.
- **50(3) — emotion-recognition disclosure to exposed persons.** Ties back
  to §2b. Given the reasoned-but-uncertain read there, recommend disclosing
  anyway (see §4 P1) — it's cheap, and it's good practice independent of
  whether the strict legal trigger applies.

## 3. GPAI supply-chain note

Anthropic carries GPAI-model-provider obligations under the Act's Chapter V
(including extra obligations if the model is ever designated as carrying
systemic risk). Clarumen's angle as a downstream integrator is relying on —
and periodically checking — Anthropic's own published compliance
documentation (model card, EU-specific terms) to support Clarumen's own
provider obligations for the systems it builds on top. No independent
action needed today beyond a watch item (§4 P2).

## 4. Remediation checklist

🔴 **P0**
- [ ] Get qualified EU AI-Act counsel to confirm the two pivotal calls in
      §2a/§2b before treating either conclusion as final.
- [ ] Add an explicit, persistent, plain-language AI-interaction disclosure
      inside the coach chat UI itself (Article 50(1)) — not just in the
      privacy policy. Small frontend copy change (composer footer or
      first-turn system line, e.g. "You're chatting with Clarumen's AI
      coach, not a human"), similar effort to a typical i18n copy pass
      (4 locale files).
- [ ] Get `Privacy.tsx`/`Terms.tsx` out of "working draft, not
      legally-reviewed" status before public launch — they carry the
      load-bearing automated-processing/advisory-only language (Privacy.tsx's
      "Automated processing" section, which already disclaims GDPR Art. 22
      and states outputs are "advisory only") that this whole assessment
      leans on.
- [ ] Fold this AI-Act-relevant processing (distress detection, automated
      advisory scoring, mood inference) explicitly into the DPIA already
      tracked as a pre-launch blocker in `docs/12-cloud-migration-
      checklist.md` §Compliance documentation, rather than running a
      separate workstream — it's the same underlying processing, same
      analysis, one document.

🟠 **P1**
- [ ] Reconcile in-product assessment copy ("the assessor's **verdict**",
      "**brutally honest**", no hedging anywhere in the prompt or UI — see
      `AssessmentView.tsx`'s tooltip, the Help page's fit-score section, and
      the `0170_assessment_v4_headline.py` prompt body) with Privacy.tsx's
      "advisory only... does not make decisions about you" framing. A
      handful of UI strings. Also strengthens the §2a "not employer-facing"
      argument rhetorically, not just legally — the felt experience should
      match the legal position.
- [ ] Add a persisted audit record for distress-detection trips. Currently
      zero rows are written anywhere when `check_distress` trips (cross-
      references the deferred item already noted in `docs/13-decisions.md`:
      *"persisting distress detections + a 'review session' transcript
      viewer — needs a DPIA"*). This is a GDPR special-category
      accountability gap regardless of the AI Act angle, but relevant here
      too — no audit trail means no way to demonstrate how the safety net
      actually performs in production.
- [ ] Reconcile the `auth_events` retention inconsistency: the model
      docstring (`backend/app/models/auth_event.py`) says 90 days, but
      `docs/11-cloud-architecture.md`'s compliance table says 12 months.
      Pick one, document the decision, flag the stale reference — per this
      project's own convention (surface conflicts, don't average them).
- [ ] Add a one-line plain-language note (in product copy near the mood/
      coach features, or in Privacy.tsx) that an automated check may pause
      a conversation and surface crisis resources — cheap, and defensible
      regardless of how §2b resolves.

🟡 **P2**
- [ ] Version `model`/`thinking_effort` prompt-config changes in
      `PromptTemplateVersion`, not just content changes — currently only
      content edits are archived (`backend/app/api/admin.py`'s
      `_archive_current`), so a model/effort swap leaves no audit trail.
- [ ] Revisit the single-admin prompt-edit model (any `is_admin` account
      with a session <1h old can edit/revert a live prompt unilaterally, no
      second-reviewer approval) if the org grows past a solo founder, or if
      any feature's risk-tier classification ever changes.
- [ ] Monitor Anthropic's own published EU AI Act / GPAI compliance posture
      as an upstream dependency (§3) — no action today, just a watch item.
- [ ] Re-verify the timeline in §5 against the current consolidated Act
      text before public launch.

## 5. Timeline (verify before relying on specific dates)

Regulation entered into force 1 Aug 2024. Prohibited-practice provisions
(Article 5) and AI-literacy obligations applicable from 2 Feb 2025. GPAI-
model obligations (Chapter V) applicable from 2 Aug 2025. Most other
provisions — including high-risk-system obligations under Annex III — apply
from 2 Aug 2026; systems already embedded in certain already-regulated
products (Annex I) get until 2 Aug 2027.

⚠️ Phase-in details and possible simplification amendments have been
publicly discussed since this assessment was written — verify against the
current consolidated text (or counsel) before treating any date here as
final.

## What's already in reasonably good shape

Not everything here is a gap — worth naming what the codebase already gets
right, since it's relevant context for §2's classification calls and for
counsel review:

- **Human oversight, no autonomous consequential actions.** Assessment
  output is read-only and user-reviewed; CV/cover-letter output is editable
  before any use; nothing in the codebase auto-submits anything to an
  employer or third party (confirmed by repo-wide search — the only
  "auto-apply"-adjacent strings are FAQ copy disclaiming it). This
  materially supports the "advisory, not decisional" position in §2a.
- **Defense-in-depth safety design.** `safety.py` and `topic_classifier.py`
  both fail open on classifier error (a documented availability trade-off),
  but the coach's own in-band crisis-handling instructions (prompt v11 per
  `docs/05-agents.md`) are the stated mitigation for that gap — i.e. the
  fail-open risk is knowingly designed around, not accidental.
- **Real prompt change-management.** Every prompt content edit is archived
  with a diff view and one-click revert, gated behind step-up
  re-authentication (`require_recent_admin`) — a genuinely solid audit/
  quality-management pattern for a solo-founder-stage product.
- **A real spend circuit breaker**, not just an alert — `budget.py` blocks
  further calls once a configurable daily cap is hit, separate from the
  detective-only `spend_anomaly.py`.

## See also

- `docs/12-cloud-migration-checklist.md` — the pre-existing GDPR DPIA
  blocker this document's P0 items should be folded into, not run alongside.
- `docs/13-decisions.md` — the deferred distress-detection-logging item
  referenced in §4 P1.
- `docs/05-agents.md` — the guardrail architecture (`call()` wrapper,
  bypass roster, fail-open observability) referenced throughout §2/§4.
