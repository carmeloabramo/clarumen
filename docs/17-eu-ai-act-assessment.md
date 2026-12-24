# EU AI Act Assessment

> **Historical context.** Until January 2027 Clarumen also ran as a hosted
> service on Render and Cloudflare Pages, with AWS SES for mail and AWS Bedrock,
> later OpenRouter EU, for the LLM. That setup is retired. Clarumen is now
> self-hosted only: see [32-self-hosting.md](32-self-hosting.md). Passages
> below that describe Render, Cloudflare, Bedrock, SES or a production service
> are kept as a record of how it ran, not as current instructions.

First-pass compliance mapping of Regulation (EU) 2024/1689 (the "AI Act")
onto Clarumen's actual product behavior, done from the codebase outward. No
prior mention of the AI Act existed anywhere in this repo before this
document — GDPR is extensively mapped (see `docs/11-cloud-architecture.md`
and `docs/12-cloud-migration-checklist.md`'s compliance section — **both now historical; see `docs/07-deployment.md` and `docs/cloud-migration-status.md`**), the AI Act
was not.

> **This is not legal advice.** I am not a lawyer. This document applies my
> understanding of the Act's structure to how this codebase actually behaves,
> with confidence levels marked throughout. §2's two classification calls
> have already been through one internal adversarial pass (a second review
> instructed to argue against the conclusions as hard as legitimately
> possible, using verbatim text pulled from the Act rather than memory) —
> both conclusions survived, at 70% and 78% confidence respectively, not
> higher. That is not a substitute for qualified EU AI-Act counsel. The cost
> of confirming is trivial next to the cost of guessing wrong in either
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

**Working conclusion: likely outside Annex III(4), ~70% confidence** —
survived an adversarial pass but not comfortably. The Act's high-risk
framework keys off intended purpose/deployment direction, not subject
matter alone, and here the direction is candidate-side, advisory,
self-directed. This is the single highest-stakes call in this document
precisely because the subject matter (jobs, promotion, negotiation) sits
right next to the regulated category even though the direction of use
differs. 🔴 **Confirm with counsel before relying on this.**

**Two things the adversarial pass surfaced that sharpen this call:**

- **The "employer-side only" reading is an inference, not stated text.**
  Annex III(4)(b)'s actual wording — "AI systems intended to be used to make
  decisions affecting terms of work-related relationships, the promotion or
  termination of work-related contractual relationships..." — doesn't say
  "by the employer." Recital 57's framing ("work-related contractual
  relationships should... involve employees and persons providing services
  through platforms") is the textual anchor for reading this as
  employer-direction, but it's contextual reasoning bridging a gap, not an
  express exemption for worker-side tools. **Neither this document nor the
  adversarial review found any place in the Act that expressly carves out
  voluntary, self-directed, worker-side use** — that gap is the real thing
  to put in front of counsel (see §2d).
- **Article 6(3) removes the fallback if the primary argument is wrong.**
  Even a narrow/preparatory-looking Annex III system is "always... considered
  high-risk where the AI system performs profiling of natural persons"
  (Art. 6(3)). GDPR Art. 4(4) defines profiling to include evaluating
  "performance at work" by name — squarely what the assessor does. This
  doesn't change the primary conclusion (it only matters if Annex III(4) is
  found to apply in the first place), but it means there's no narrow-task
  consolation prize if the employer-direction reading doesn't hold — the
  stakes of the primary call are higher than "high-risk vs. not," it's
  "high-risk vs. not, with no partial credit."

**Concrete weak point: the promotion/negotiation coaching feature.** Its
subject matter maps almost word-for-word onto Annex III(4)(b) ("terms of
work-related relationships," "promotion... of work-related contractual
relationships") — closer than the assessor does. Worth considering,
independent of and before any counsel conversation: reframing this feature's
copy/positioning as explicit rehearsal/practice-conversation coaching, with
no outcome-guarantee language ("get promoted," "win the negotiation"), to
widen the gap between what the feature visibly does and Annex III(4)(b)'s
language. See §4 P0.

### 2b. Article 5(1)(f) — prohibited emotion recognition

Article 5(1)(f) prohibits emotion-recognition systems "in the areas of
workplace and education," except for medical or safety reasons.
`backend/app/agents/safety.py` runs a Haiku classifier that infers distress/
crisis signal from the user's chat text (`check_distress`, `safety.py:181-
232`) and short-circuits the coach turn into a scripted, localized
crisis-handoff message with hotline resources (`safety.py:128-157`) when it
trips. `MoodLog` (1-5 self-reported score + optional note) separately feeds
the coach's system-prompt context (`backend/app/agents/__init__.py:765-807`).

**Working conclusion: likely not triggered, ~78% confidence** — the
strongest of the two calls in this document, but still not settled:
- The Act's "emotion recognition **system**" *defined term* (Article 3(39))
  is tied to processing of **biometric data** — inferring distress from what
  someone *types* is a materially different technical category from, say,
  facial- or voice-based emotion recognition, because biometric data
  requires signal used for identification, not semantic content
  classification. Recital 44 explicitly derives the Article 5(1)(f)
  prohibition from that same biometric-data framing ("AI systems
  identifying or inferring emotions... on the basis of their biometric
  data... **Therefore**, the placing on the market... should be
  prohibited") — a clean interpretive chain, though notably **Article
  5(1)(f)'s own operative text doesn't repeat the word "biometric"** — it
  prohibits systems "to infer emotions... in the areas of workplace and
  education institutions" without naming the defined term. The biometric
  limitation is imported from the recital plus the unreferenced Art. 3(39)
  definition, not restated where the actual prohibition lives. That's a
  real (if narrow) drafting gap a hostile reading could exploit.
- Even if it did apply, the prohibition targets workplace-*deployment* (an
  employer imposing emotion recognition on workers), not a voluntary
  personal coaching tool an individual uses on themselves — same
  unstated-carve-out issue as §2a (see §2d).

Confirm with counsel — this deserves real scrutiny precisely because the
product does touch workplace-adjacent topics (promotion, negotiation
coaching sit right next to "workplace" as a keyword, even though the
deployment relationship is personal/voluntary, not employer-over-worker).

**Not yet checked**: Article 5(1)(c) (manipulation/exploitation of
vulnerabilities) hasn't been verified against the Act's actual text the way
5(1)(f) and Annex III(4) have. The distress-detection net is protective by
design (redirects to crisis resources, never exploits), so exposure is
expected to be low — but this is an open item, not a cleared one.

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

### 2d. The single open question underneath both §2a and §2b

Both classification calls above ultimately rest on the same unstated
assumption: that a **voluntary, self-directed-use carve-out** exists for
Annex III(4) and Article 5(1)(f) — i.e. that a system's "intended purpose"
being personal/self-directed rather than employer-deployed takes it outside
scope. That reading is well-supported by context (Recital 57's framing of
"work-related contractual relationships," Recital 44's "imbalance of power"
rationale), but **it is not written anywhere in the Act's operative text as
an express exemption**. This is the single most important thing to put in
front of counsel — not "is §2a right" or "is §2b right" independently, but:
**does EU AI Act practice (official guidance, AI Office FAQs, any early
enforcement pattern) actually recognize a self-directed/personal-use
carve-out, or is Clarumen relying on an inference nobody has tested yet.**
If that carve-out doesn't hold up, both conclusions weaken together, not
independently — which is also why it's worth confirming once rather than
litigating §2a and §2b as unrelated questions.

### 2e. Product-scoping guardrail: personality testing

Currently self-directed like the assessor (same low-exposure profile as
interview prep) — no separate concern *today*. But this is a hard boundary
to hold, not a settled conclusion: any future feature that lets a
personality/psychometric result be shared with, exported to, or viewed by
an employer would immediately convert it into Annex III(4)(a) territory
(candidate evaluation) and should trigger a full re-classification before
shipping, not an incremental review. Worth a one-line note in
`docs/09-roadmap.md` or wherever employer-facing features get scoped, so
this isn't rediscovered under deadline pressure later.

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
- [x] Add an explicit, persistent, plain-language AI-interaction disclosure
      inside the coach chat UI itself (Article 50(1)) — not just in the
      privacy policy. Small frontend copy change (composer footer or
      first-turn system line, e.g. "You're chatting with Clarumen's AI
      coach, not a human"), similar effort to a typical i18n copy pass
      (4 locale files).
- [ ] Get qualified EU AI-Act counsel to confirm §2d's question — does a
      voluntary/self-directed-use carve-out actually exist in AI Act
      practice, or is Clarumen relying on an untested inference — before
      treating §2a or §2b as final. This is the one question that matters
      more than litigating either conclusion independently.
- [x] Reframe the promotion coaching feature's copy — dropped the causal
      "plan that get[s] you to the next level" framing (all 4 locales,
      `promotion.subtitle` + `careerBase.promotionNudge.body`) in favor of
      "a plan for the next level... to bring into the conversations with
      your manager, not a promise about how those conversations go."
      Negotiation copy was already framed as preparation ("your range, the
      levers worth pulling, a script you can use") — no change needed there.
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
      analysis, one document. Scope outline for the DPIA is drafted (§6);
      the DPIA itself still needs to actually be written, which — like the
      Privacy.tsx/Terms.tsx item above — needs real legal review, not just
      engineering work.

🟠 **P1**
- [x] Reconcile in-product assessment copy — "the assessor's **verdict**"
      → "the assessor's **read**" in the fit-score tooltip (the Help page
      and empty-state copy already used the softer framing; only the
      tooltip still had the decisional word). **Flagged by the adversarial
      review as directly load-bearing for §2a, not just a UX nit.**
- [ ] Add a persisted audit record for distress-detection trips. Deferred,
      not dropped — **⚠ its sequencing event has passed without it landing: it was chained to the KMS-wrapped key, and KMS was deferred indefinitely (`crypto.py` has zero callers), so this item now has no trigger and needs re-anchoring.** Was sequenced into `docs/12-cloud-migration-checklist.md`'s
      new "Recommended sequencing" §Bucket B: build it once, encrypted with
      the KMS-wrapped key landing as part of the cloud cutover (then framed as "Supabase/AWS" — Supabase was never adopted),
      rather than logging special-category-adjacent data with the current
      plaintext-env-var-derived key. Resolves the real conflict this item
      had with `docs/13-decisions.md`'s "deferred pending DPIA" note on the
      same processing.
- [x] Reconcile the `auth_events` retention inconsistency — turned out not
      to be a clean contradiction to arbitrate: the two numbers describe
      different stages of one two-stage policy (90 days = anonymise via
      `account_id` SET NULL, 12 months = purge the anonymised row). Fixed
      the model docstring + `docs/11` + `docs/06-auth.md` to state this
      precisely, and flagged the real gap — neither stage has a scheduled
      job yet, so today every row persists indefinitely.
- [x] Add a one-line plain-language note that an automated check may pause
      a conversation and surface crisis resources — folded into the
      persistent coach-chat AI-disclosure line shipped earlier (all 4
      locales), rather than a separate UI element.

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

## 4b. Re-verification pass — 2026-08-04 (Art. 50 now applicable)

Article 50 became applicable 2026-08-02. A code-level compliance pass on
2026-08-04 audited every AI touchpoint against §2c and found the original
50(1) remediation correct but **scoped too narrowly** ("the coach chat UI"
rather than "every AI surface"). Gap map and same-day remediation:

| Gap found | Severity | Status |
|---|---|---|
| **Mock interview** — a second fully interactive AI chat (`MockInterviewView.tsx`, LLM-driven questions + feedback) with no disclosure in any of its four states and no crisis helpline | Hard 50(1) failure | ✅ Fixed — disclosure footer in all four states, with a **surface-accurate variant**: the coach line's "automated check" sentence would be false here (the distress classifier runs on coach contexts only), so the mock-interview key discloses the AI interviewer without it. Helpline now present (the classifier-independent-helpline rationale from `docs/13-decisions.md` applied). |
| **Synthesis/output states** — `/coach` synthesis phase + all four program views unmount the chat (and its footer) exactly when the AI's artifact fills the screen; `CoachSessionView` (post-dates the original pass) replayed AI transcripts/syntheses unmarked | Soft — 50(1) timing was already met during the chat | ✅ Fixed — `coachChat.aiGeneratedNote` variant rendered on all six output surfaces. |
| **50(2) machine-readable marking** — PDFs carried no metadata whatsoever; DOCX likewise; the §2c carve-out position never became a checklist item and never covered the shareable Career Brief | Unresolved position + zero implementation | ✅ Marking shipped as belt-and-braces: `<meta name="generator">` → PDF Creator field ("Clarumen — AI-assisted draft, reviewed by the user") in every PDF wrapper; pandoc `subject` metadata → DOCX core properties. Guarded by `tests/services/test_pdf_marking.py`. The carve-out question itself remains a counsel item (below). |
| **"Not a chatbot" Help copy** — the exact string §2c flagged as reading the opposite way was still live | Copy conflict | ✅ Reworded (all 4 locales): "A multi-turn coaching conversation with Clarumen's AI coach…" |
| Disclosure prominence (10px, 70% opacity) vs 50(5) "clear and distinguishable" | Counsel question | ⚠️ Partially mitigated — disclosure sentence bumped to 11px full muted-foreground in the shared `AiDisclosureFooter.tsx`; adequacy remains for counsel. |

All disclosure rendering now flows through one shared component
(`frontend/src/components/AiDisclosureFooter.tsx`) with three
surface-accurate variants — the original failure mode (two hand-copied
footers, new surfaces silently missing them) is structurally closed.

**Remaining open items from this pass (both counsel-facing):**
- [ ] Confirm the 50(2) assistive/human-editorial carve-out position (§2c)
      — the marking above ships regardless, so the downside of an adverse
      answer is now bounded; the Career Brief (composed, shareable, not
      TipTap-edited) needs its own look in that confirmation.
- [ ] Confirm 50(5) prominence adequacy of the footer treatment.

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

## 6. DPIA scope note

This is a **scope outline**, not the DPIA itself — the actual DPIA (GDPR
Art. 35) is a formal document that should go through the same legal review
as Privacy.tsx/Terms.tsx (§4 P0), not ship as engineering-only work. This
exists so whoever drafts it (counsel, a DPO, or the `privacy-legal`
plugin's PIA generator once its onboarding is run) starts from a concrete
list of what to cover instead of reverse-engineering it from the codebase.

**Processing activities in scope:**
1. **Distress/crisis detection** (`safety.py`) — text-based inference over
   chat messages to detect crisis signal. The DPIA needs an explicit Art. 9
   analysis (special-category health/mental-state data), not just the
   Art. 6(1)(b) contract-performance basis Privacy.tsx currently cites for
   career data generally — Art. 9 processing needs its own legal basis
   (most likely explicit consent). Flag the zero-audit-trail gap (§4 P1) as
   a live accountability risk to document, not something to note as
   already mitigated.
2. **Mood logging** (`MoodLog`) — self-reported wellbeing score + optional
   note, feeding coach context. Already has an existing user-facing
   disclosure (collapsed "why are we asking" panel) and a documented
   guardrail that mood never solely drives the assessor's `energy_alignment`
   tier — both are real mitigations worth citing.
3. **Automated advisory scoring** (assessor `fit_score`/`tier`/
   `apply_recommendation`) — this is GDPR Art. 4(4) profiling (evaluates
   job-fit, adjacent to "performance" per the defined term). Document the
   existing Art. 22 disclaimer and the human-review/no-auto-action
   mitigation from Privacy.tsx's "Automated processing" section as the
   necessity/proportionality answer — but note §4 P1's copy-reconciliation
   item ("verdict" language) as something that should land *before* or
   *alongside* the DPIA, since the DPIA's own accuracy depends on the
   product actually matching the advisory-only description.
4. **Personality/psychometric testing** — Big5, RIASEC, WIP, work-agency
   results feed coaching and document generation. Currently self-directed,
   never employer-visible (§2e's hard boundary — worth restating in the
   DPIA explicitly as a documented constraint, not an incidental fact).
5. **CV/cover-letter/LinkedIn content generation** — processing career
   history + the above to produce documents. Human-reviewed before any use
   (see "What's already in reasonably good shape" below) — cite this as a
   mitigation, not an assumption.

**Cross-cutting risks the DPIA should assess, already flagged elsewhere in
this document:**
- ~~Third-country transfer to Anthropic (US) — SCCs already relied upon per
  Privacy.tsx~~ — **RESOLVED 2026-08-20: the transfer no longer occurs.**
  **Update 2026-12-07:** inference now runs through OpenRouter's EU endpoint
  (OpenRouter, Inc., US, as processor; Bedrock EU / Vertex EU as its
  sub-processors). Inference stays in Europe; OpenRouter's account and
  operational metadata may be stored in the US. Details and open items:
  `docs/18-dpia-draft.md` §Sharing. The Bedrock text below is history.
  Inference runs on AWS Bedrock EU (`LLM_PROVIDER=bedrock`,
  `eu.anthropic.*` cross-region inference profiles); AWS is processor of
  record with Anthropic as its sub-processor. This is a **completed
  mitigation**, not a roadmap item. Reasoning and the precise claim to
  make: `docs/07-deployment.md` §LLM residency. **One** open verification
  remains before it can be asserted unqualified: ~~AWS's Bedrock-specific
  service terms~~ — **VERIFIED 2026-08-22** (no training on customer content;
  model providers have no access to prompts or completions; `eu.` = Geographic
  inference profile, routed within the EU geography). Quotes and sources in
  `docs/18-dpia-draft.md`. **Nothing is left open behind the residency claim.** The `gcp-us-west1-1` label in Render's CNAME chain was
  **resolved 2026-08-22 by measurement** — a generic origin-pool name, no
  US transit (6.7 ms to the resolved address vs 156.9 ms to a real
  `us-west1` host; see `docs/cloud-migration-status.md`).
- Fail-open guardrail behavior (`safety.py`/`topic_classifier.py`) — a
  residual risk with a documented mitigation (the coach's in-band crisis
  net); the DPIA should state both the risk and the mitigation, not just
  the mitigation.
- The `auth_events` retention inconsistency (§4 P1) should be resolved
  *before* the DPIA is finalized, so the DPIA states one retention period,
  not two conflicting ones pulled from different docs.

## What's already in reasonably good shape

- **Fabrication control on the CV output (2026-09-06, migration `0202`).** An independent Haiku verifier (`agents/cv_provenance.py`) checks every tailored-CV Experience bullet against the candidate's own Career Base and marks unsourced or overreaching lines before export; the candidate sees the Sources panel and decides (flag-don't-block, once per CV version). Relevant to the Annex III(4) / Art. 14 human-oversight framing in §2a: the output that reaches an employer is reviewable line by line against evidence the candidate supplied, and the unsourced-claim rate is measured (`cv_provenance_checked` analytics event).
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

- `docs/12-cloud-migration-checklist.md` — ⛔ **historical** — the pre-existing GDPR DPIA
  blocker this document's P0 items should be folded into, not run alongside.
  Its "Recommended sequencing" section (added 2026-08-01) sorts this
  document's remaining P1/P0 items alongside every other open compliance
  and migration item into one bucketed roadmap.
- `docs/13-decisions.md` — the deferred distress-detection-logging item
  referenced in §4 P1; the 2026-08-01 entry recording the Bedrock vs.
  Vertex/direct-Anthropic/OpenRouter re-evaluation.
- `docs/05-agents.md` — the guardrail architecture (`call()` wrapper,
  bypass roster, fail-open observability) referenced throughout §2/§4.

---

## Verification against the Regulation text — 2026-08-26

**Why this section exists.** Everything above was reasoned from knowledge of the Act, adversarially
reviewed, and honest about its confidence — but the Regulation text itself had never been opened.
It has now been read (OJ L, 2024/1689). **Every citation checks out**, and the primary text
strengthens two of the conclusions rather than weakening them.

Recorded because "70% from careful reasoning" and "70% with the wording confirmed" are different
things to hand a lawyer.

### Annex III(4) — confirmed, and the employer-side framing is clearer in the text

Verbatim:

> **(a)** *"AI systems intended to be used for the **recruitment or selection of natural persons**, in
> particular to place targeted job advertisements, to analyse and filter job applications, and to
> evaluate candidates;"*
>
> **(b)** *"AI systems intended to be used to **make decisions** affecting terms of work-related
> relationships, the promotion or termination of work-related contractual relationships, to allocate
> tasks based on individual behaviour or personal traits or characteristics or to monitor and
> evaluate the performance and behaviour of persons in such relationships."*

**Every verb in both limbs is something done *to* a worker by whoever holds power over the
relationship** — recruit, select, filter, evaluate candidates, make decisions, promote, terminate,
allocate, monitor. Clarumen is used *by* the candidate, about opportunities they are choosing
between. Nobody is recruited or selected by it, and it makes no decisions.

§2a's concern that the salary-negotiation feature maps onto (b) is worth restating precisely: (b)
catches systems *"intended to be used to make decisions affecting terms"*. Advising the employee
what to ask for is not making the decision — the employer makes it. That reads as further from (b)
than §2a allowed, though it does not move the call by itself.

### Art. 6(3) — the override is confirmed, and the fallback is worse than §2a says

Verbatim: *"Notwithstanding the first subparagraph, an AI system referred to in Annex III shall
**always** be considered to be high-risk where the AI system performs profiling of natural persons."*

§2a already caught this. What it does not say is what **Art. 6(4)** adds:

> *"A provider who considers that an AI system referred to in Annex III is not high-risk shall
> **document its assessment** before that system is placed on the market or put into service. Such
> provider shall be subject to the **registration obligation set out in Article 49(2)**."*

So there are three positions, not two, and the middle one is not free:

| Position | Consequence |
|---|---|
| **Outside Annex III** — what §2a argues | No AI Act high-risk duties |
| **Inside Annex III, relying on the Art. 6(3) derogation** | Documented assessment **and** Art. 49(2) registration — and **unavailable to us anyway**, because we profile |
| **Inside Annex III** | Full high-risk regime |

**The practical effect: there is no soft landing.** The derogation is closed to us by the profiling
override, so "outside Annex III" is not merely the preferred reading — it is the only non-high-risk
reading available. §2a's *"no partial credit"* is right, and the text makes it starker.

### Art. 5(1)(f) — confirmed, and there is a third escape §2b does not use

Verbatim: *"the use of AI systems to infer emotions of a natural person **in the areas of workplace
and education institutions**, except where the use of the AI system is intended to be put in place or
into the market for **medical or safety reasons**."*

Two escapes were already identified. A third sits in the word **"infer"**:

- **Scope.** The prohibition is bounded to workplaces and education institutions. Clarumen is a
  personal tool a person uses about their own career, not a system deployed in their workplace.
- **Carve-out.** Distress detection exists for safety, which is expressly excepted.
- **🆕 Mood check-ins are not inference at all.** The user *tells* us a 1–5 score. Art. 5(1)(f)
  catches systems that **infer** emotions; a self-report is a statement, not a deduction. Only the
  distress classifier infers anything — and that one has the safety carve-out.

This narrows the exposure to a single feature that is independently excepted, which supports §2b's
78% rather than undercutting it.

### Art. 50 — the obligations, verbatim

> **50(1):** *"Providers shall ensure that AI systems intended to interact directly with natural
> persons are designed and developed in such a way that the natural persons concerned are informed
> that they are interacting with an AI system, unless this is obvious…"*
>
> **50(2):** *"Providers of AI systems … generating synthetic audio, image, video or text content,
> shall ensure that the outputs … are marked in a machine-readable format and detectable as
> artificially generated or manipulated."*

Both match what shipped: disclosure footers on every AI surface, and machine-readable marking in
PDF/DOCX metadata, test-guarded. **Note 50(2) says "text content" without qualification** — worth
confirming the marking covers generated markdown surfaced in-app, not only exported documents.

### What did not change

The confidence figures. Verifying wording does not make a judgement call about scope more certain,
and §2d remains the right question for counsel. What has changed is that the citations underneath
it are now quoted rather than recalled.
