# 16 — CV golden rules (research-backed rubric)

Single source of truth for *what makes a CV land an interview*. The CV pipeline
prompts (`career_base_extract`, `cv_composer`, `tailoring`) and the Career Base
coach addendum (`coach_career_base_addendum`) all encode subsets of these rules.
When you audit or bump any of those prompts, validate against this rubric and
cite it by path in the migration docstring.

A CV has one job: **earn a call by surfacing the candidate's best, role-relevant
"wow" moments** — for both the ATS parser and the recruiter's 6-second human
scan. Everything below serves that job.

## The hard constraint (overrides every rule here)

**Never fabricate.** The pipeline's dominant design principle is the
anti-fabrication asymmetric-recall bias: over-claiming is *unrecoverable*
(a misrepresentative PDF with the candidate's real name reaches a real
employer), under-claiming is *recoverable* (re-run, re-edit). Every rule below
operates **inside** that constraint. The way to get numbers onto a CV is to
**capture real ones upstream** and **mine ones that already exist** — never to
invent them. If a number is genuinely unavailable, fall back to qualitative
impact (rule 4); do not manufacture precision.

## The ten rules

1. **Accomplishments, not responsibilities.** If the candidate's replacement
   would write the same bullet, it is a duty, not an achievement. Recruiters
   screen for impact: recruiter-survey roundups report ~58% citing measurable
   achievements as the top stand-out factor and ~75% wanting specific
   achievements over duty lists (secondary sources — directional; see the
   sourcing caveat below).
   - CORRECT: "Cut deploy time from 40 min to 6 min by rebuilding the CI pipeline."
   - INCORRECT: "Responsible for the CI/CD pipeline and deployments."

2. **Quantify.** Ask how much / how many / how often / what result. Use %, $,
   time, scale, headcount, volume. Quantified resumes are widely cited as drawing
   ~40% more recruiter attention, ~3.2x longer review, and ~5x more forwards —
   figures from secondary career-advice roundups (see the sourcing caveat below);
   treat as directional, not verified primary data.

3. **STAR / CAR / XYZ bullet shape.** Strong action verb + what you did +
   measurable result. "Accomplished X by doing Y, resulting in Z."
   - CORRECT: "Grew trial-to-paid conversion 18% by redesigning onboarding (A/B tested across 12k users)."
   - INCORRECT: "Worked on onboarding improvements."

4. **Non-numeric fallback (Robert Half).** When a number is genuinely
   unavailable, state *why the work mattered, what it was designed to do, or who
   it served* — a real qualitative outcome. Never a flat duty, never an invented
   figure.
   - CORRECT: "Stood up the first on-call rotation, giving 24/7 coverage the team had never had."
   - INCORRECT: "Improved team processes." (vague, no outcome)

5. **Executive bar: business impact, not activity.** For senior roles, numbers
   must explain the business outcome and show cross-functional scope, not just
   effort. "Improved operating margin 4.2% in 18 months by renegotiating vendor
   contracts ($8.1M annual savings)" beats "Managed vendor relationships."

6. **The 6–7.4 second scan (F-pattern).** Recruiters spend ~80% of the first
   pass on name, current title/company, prior title, dates, and education,
   reading in an F-pattern. So: target job title sits under the name; the top
   third of page 1 carries the highest-relevance content; titles + dates stay
   cleanly scannable so **career progression** reads at a glance.

7. **Strong action-verb openers.** Open every bullet with a strong verb
   (Drove, Built, Cut, Grew, Shipped, Owned, Led, Launched). Ban weak openers:
   "Responsible for", "Worked on", "Helped with", "Duties included",
   "Assisted in".

8. **ATS mechanics.** Mirror the job ad's *exact* noun phrases (not synonyms);
   ~10–15 relevant keywords; each genuine skill appears in both `Skills` and an
   applied `Experience` bullet; single column; standard section names
   (`Summary`, `Experience`, `Skills`, `Education`, `Certifications`); spell out
   acronyms on first use; dates as months + years. **Missing keyword beats
   fabricated keyword, every time.**

9. **Customize per target.** Lack of customization is one of the top recruiter
   complaints (~62%). The tailored CV mirrors the specific JD's seniority signal
   and most-prominent requirements where the candidate genuinely matches.

10. **Honesty in framing.** No fabrication; honest ranges (`$1–2M`, `~30 people`)
    over false precision (`$1,847,293`); own gaps plainly with dates and an
    optional one-line context. An explained gap out-callbacks an unexplained one
    in field experiments; an owned firing/transition out-survives an
    employer-blaming one in reference checks.

## Where each rule is enforced

| Rule | career_base_extract | cv_composer | tailoring | cb coach addendum |
|---|---|---|---|---|
| 1 Accomplishment≠duty | capture as title, don't dress up | doctrine | doctrine | probe "what *you* owned" |
| 2 Quantify | capture every source number | use library metric | use + mine library | "So what? by how much?" |
| 3 STAR/CAR shape | — | doctrine | doctrine | — |
| 4 Non-numeric fallback | — | qualitative impact | qualitative impact | — |
| 5 Executive impact | — | re-emphasis | re-emphasis | scope probes |
| 6 6-sec scan / progression | — | (master = superset) | top-third + progression | — |
| 7 Action verbs | — | doctrine | doctrine | — |
| 8 ATS mechanics | — | ATS rules | ATS + keyword density | — |
| 9 Customize | — | per target audience | per JD | — |
| 10 Honesty | NEVER invent | full anti-inflation | full anti-inflation | owned framing |

## Capture is the bottleneck

Numbers only reach a CV if they exist in the achievement library
(`Achievement.metric`). The library is only as rich as what gets captured at
intake. So the highest-leverage rules are upstream: `career_base_extract` must
pull every number already in the source prose, and the Career Base coach must
proactively probe for the numbers a candidate did not think to write down. The
generation prompts (`cv_composer`, `tailoring`) cannot create impact that was
never captured — they can only re-emphasise and mine what is there.

**Closure (Phase 1.6.r, 2026-05-29).** The capture loop is now wired end to end:
the career-base import persists the extractor's captured metrics into
`Achievement.metric` (previously dropped), and metric-less achievements surface
in the UI via the derived `needs_metric` flag (a "missing a number" nudge,
dismissable per golden-rule 4 via `metric_dismissed_at`) so the candidate is
actually asked to fill the gap the extractor deliberately left null. The
anti-fabrication and capture behaviours are guarded by `tests/evals/
test_cv_honesty.py` (`-m eval`).

## Sources

**Sourcing caveat.** The percentages and multipliers in the rules above
(~40% / ~3.2x / ~5x, and the ~58% / ~75% / ~62% / ~80% recruiter figures) are
summarised from secondary career-advice roundups and vendor blogs, not verified
against the primary studies. Treat them as directional evidence for *where each
rule points*, not as citable primary statistics. The firmer end of this list is
the peer-reviewed field experiments (Bertrand & Mullainathan; gap-callback
studies) and the named eye-tracking studies.

- Ladders / A4CV recruiter eye-tracking studies — 6–7.4s scan, F-pattern,
  progression read via titles + dates.
- Quantification roundups citing Harvard Business Review and 2024–2025
  talent-acquisition write-ups — the ~40% attention / ~3.2x review / ~5x forward
  figures (secondary; the primary studies were not individually verified).
- Korn Ferry, "5 Résumé Resolutions for 2025"; Robert Half, executive-resume
  guidance — business-impact numbers, the non-numeric fallback.
- Columbia Career Education and STAR/CAR/XYZ bullet-writing guides — bullet shape.
- LiveCareer, The Muse, Jobscan — accomplishments vs responsibilities, the
  laundry-list failure mode.
- Bertrand & Mullainathan (2004) and employment-gap callback field experiments —
  honest framing, explained-gap callback effect.
