import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AlertCircle, Copy, Flag, Info, Loader2, MessageCircle, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { JobDetail, MasterCV } from '../types'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'

type Props = { job: JobDetail; onChange: () => void }

const STRENGTH_KEYS = {
  strong: 'jobs.assessment.strength.strong',
  moderate: 'jobs.assessment.strength.moderate',
  weak: 'jobs.assessment.strength.weak',
} as const satisfies Record<'strong' | 'moderate' | 'weak', string>

const SEVERITY_KEYS = {
  blocker: 'jobs.assessment.severity.blocker',
  soft: 'jobs.assessment.severity.soft',
  nice_to_have: 'jobs.assessment.severity.nice_to_have',
} as const satisfies Record<'blocker' | 'soft' | 'nice_to_have', string>

// Quiet badge classes for matches (strength) and gaps (severity). Softer
// than the prior solid fills — tinted backgrounds, not loud blocks — so the
// per-item severity reads at a glance without competing with the verdict.
// Three levels stay discriminable: tint (top) → grey fill (mid) → bare text
// (low). Blocker keeps an attention tint so a hard stop still stands out.
function strengthBadgeClasses(s: 'strong' | 'moderate' | 'weak'): string {
  if (s === 'strong') return 'bg-primary/10 text-primary'
  if (s === 'moderate') return 'bg-muted text-muted-foreground'
  return 'text-muted-foreground'
}

function severityBadgeClasses(s: 'blocker' | 'soft' | 'nice_to_have'): string {
  if (s === 'blocker') return 'bg-attention/20 text-foreground'
  if (s === 'soft') return 'bg-muted text-muted-foreground'
  return 'text-muted-foreground'
}

// The assessor's `rationale` is one free-text string. v4 emits blank-line
// paragraph breaks, but every pre-v4 assessment is a single run-on block —
// so we restructure client-side to keep "What this actually means" readable.
// Cascade: respect explicit blank lines → single newlines → fall back to
// grouping sentences into ~45-word paragraphs for a true run-on block.
function splitRationale(text: string): string[] {
  const trimmed = text.trim()
  if (!trimmed) return []

  const byBlank = trimmed.split(/\n{2,}/).map((s) => s.trim()).filter(Boolean)
  if (byBlank.length > 1) return byBlank

  const byLine = trimmed.split(/\n+/).map((s) => s.trim()).filter(Boolean)
  if (byLine.length > 1) return byLine

  // Run-on block: split into sentences (terminator followed by a capital /
  // opening paren), then regroup by word count. The regroup also masks the
  // occasional false split on a lowercase abbreviation like "e.g.".
  const sentences = trimmed.split(/(?<=[.!?])\s+(?=[A-Z(])/).map((s) => s.trim()).filter(Boolean)
  if (sentences.length <= 2) return [trimmed]

  const paras: string[] = []
  let buf: string[] = []
  let words = 0
  for (const sentence of sentences) {
    buf.push(sentence)
    words += sentence.split(/\s+/).length
    if (words >= 45) {
      paras.push(buf.join(' '))
      buf = []
      words = 0
    }
  }
  if (buf.length) {
    const tail = buf.join(' ')
    // Fold a short trailing orphan into the previous paragraph.
    if (paras.length && tail.split(/\s+/).length < 12) {
      paras[paras.length - 1] += ' ' + tail
    } else {
      paras.push(tail)
    }
  }
  return paras.length ? paras : [trimmed]
}

// Empty-state card shared between the `idle` branch and the
// `succeeded`-but-missing-assessment_json edge case.
function NoAssessmentYet({
  onRun,
  busy,
  error,
}: {
  onRun: () => void
  busy: boolean
  error: string | null
}) {
  const { t } = useTranslation()
  return (
    <Card className="border-hairline shadow-xs">
      <CardContent className="p-8 text-center">
        <p className="text-muted-foreground mb-5">{t('jobs.assessment.noneYet')}</p>
        <Button onClick={onRun} disabled={busy}>
          {busy ? t('jobs.assessment.running') : t('jobs.assessment.run')}
        </Button>
        {error && <p className="text-destructive text-sm mt-3">{error}</p>}
      </CardContent>
    </Card>
  )
}

export default function AssessmentView({ job, onChange }: Props) {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [busy, setBusy] = useState(false)
  const [discussBusy, setDiscussBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Master CVs resolve the recommended slot key to its user-given title
  // (same slot→title pattern as the Overview tab). Fetched only once the
  // assessment is ready, since the slot is only shown in the succeeded UI.
  // Declared up here, before the status early-returns, to satisfy the
  // Rules of Hooks. Silent fail: the label falls back to the slot key.
  const [cvs, setCvs] = useState<MasterCV[]>([])
  useEffect(() => {
    if (job.assessment_status !== 'succeeded') return
    api.get<MasterCV[]>('/strategy/master-cvs').then(setCvs).catch(() => {})
  }, [job.assessment_status])

  const run = async () => {
    setBusy(true); setError(null)
    try {
      await api.post(`/jobs/${job.id}/assess`)
      onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const discussWithCoach = async () => {
    const a = job.assessment_json
    if (!a) return
    setDiscussBusy(true)
    try {
      // Build a concise seed from the assessment so the coach opens
      // with context rather than a blank slate.
      const topGaps = a.gaps
        .filter((g) => g.severity === 'blocker' || g.severity === 'soft')
        .slice(0, 3)
        .map((g) => `- ${g.requirement} (${g.severity}): ${g.what_is_missing}`)
        .join('\n')
      const roleLabel = [job.title, job.company].filter(Boolean).join(' at ')
      const focusNotes = [
        `Role: ${roleLabel}`,
        `Assessment: ${a.overall.apply_recommendation.toUpperCase()} · Tier ${a.overall.tier} · Fit score ${a.overall.fit_score}/10`,
        topGaps ? `Top gaps:\n${topGaps}` : null,
        `Energy alignment: ${(a.energy_alignment ?? '').slice(0, 200)}`,
        `Help me think through whether I should actually pursue this role.`,
      ]
        .filter(Boolean)
        .join('\n')

      type CreatedSession = { id: string }
      const session = await api.post<CreatedSession>('/coach/sessions', {
        context: 'role_fit',
        focus_notes: focusNotes,
      })
      nav('/role-fit', {
        state: {
          sessionId: session.id,
          jobId: job.id,
          roleLabel,
          recommendation: a.overall.apply_recommendation,
        },
      })
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setDiscussBusy(false)
    }
  }

  // Auto-fire lifecycle (migration 0060 + 0061): the assessment runs
  // as a background task on job creation and on manual refresh. The
  // five states map to distinct UI:
  //   idle      — never been assessed; no auto-fire queued.
  //   pending   — auto-fire queued; will start within seconds.
  //   running   — Opus call in flight (~60-120s).
  //   failed    — assessment_error carries the user-facing reason; Retry.
  //   succeeded — render the existing assessment UI.
  const status = job.assessment_status

  if (status === 'idle') {
    return <NoAssessmentYet onRun={run} busy={busy} error={error} />
  }

  if (status === 'pending' || status === 'running') {
    return (
      <Card className="border-hairline shadow-xs">
        <CardContent className="p-8 text-center">
          <Loader2 className="h-5 w-5 mx-auto mb-3 animate-spin text-primary" />
          <p className="text-sm text-foreground font-medium">
            {status === 'pending'
              ? t('jobs.assessment.pendingQueued')
              : t('jobs.assessment.runningAuto')}
          </p>
          <p className="text-xs text-muted-foreground mt-1">
            {t('jobs.assessment.runningHint')}
          </p>
          {/* Queue position — only meaningful while parked at pending;
              a running job has no pending queue row (backend sends null). */}
          {status === 'pending' && job.queue_position != null && (
            <p className="text-xs text-muted-foreground mt-1">
              {t('jobs.assessment.queuePosition', {
                position: job.queue_position,
              })}
            </p>
          )}
          {/* Escape hatch for parked `pending` rows (2026-06-06 stuck-
              assessment incident: the concurrency cap parks rows at
              pending; before the chain-drain fix nothing re-fired them,
              and this state had no button at all). `running` gets no
              button — the backend 409s a re-queue mid-run. */}
          {status === 'pending' && (
            <Button
              variant="ghost"
              size="sm"
              onClick={run}
              disabled={busy}
              className="mt-3 text-muted-foreground"
            >
              {busy ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <RefreshCw className="h-3.5 w-3.5" />
              )}
              {t('jobs.assessment.requeue')}
            </Button>
          )}
          {error && <p className="text-destructive text-xs mt-2">{error}</p>}
        </CardContent>
      </Card>
    )
  }

  if (status === 'failed') {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertDescription className="flex items-start justify-between gap-3">
          <div className="space-y-1">
            <p className="font-medium">{t('jobs.assessment.failedTitle')}</p>
            <p className="text-sm">{job.assessment_error || t('jobs.assessment.failedFallback')}</p>
          </div>
          <Button size="sm" onClick={run} disabled={busy}>
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            {t('jobs.assessment.retry')}
          </Button>
        </AlertDescription>
      </Alert>
    )
  }

  const a = job.assessment_json
  if (!a) return <NoAssessmentYet onRun={run} busy={busy} error={error} />

  // Resolve the recommended slot to its master-CV title (falls back to a
  // humanised slot key if the CV record isn't loaded / no longer exists).
  // recommended_cv_slot is null for accounts with zero composed CVs at
  // assessment time — no slot to recommend, so show a plain "none" message.
  const cvTitle = a.overall.recommended_cv_slot
    ? cvs.find((c) => c.variant === a.overall.recommended_cv_slot)?.title?.trim() ||
      a.overall.recommended_cv_slot.replace('_', ' ')
    : t('jobs.assessment.noCvSelected')

  const copyTalkingPoints = () => {
    const lines: string[] = [`# ${t('jobs.assessment.talkingPointsHeader')}`]
    a.matches
      .filter((m) => m.strength === 'strong')
      .forEach((m) => {
        lines.push(`\n## ${m.requirement}`)
        m.evidence.forEach((e) => {
          lines.push(`- ${e.talking_point}`)
          if (e.quote) lines.push(`  > "${e.quote}" *(${e.source})*`)
        })
      })
    navigator.clipboard.writeText(lines.join('\n'))
    toast.success(t('jobs.assessment.talkingPointsCopied'))
  }

  return (
    <div className="space-y-4">
      {/* Score card — big quiet 52px tabular sage number anchors the page.
          The voice line (tier + recommendation + cv slot) sits to its right.
          Slightly inset surface (--surface-1) so the score card reads as the
          page-level anchor, distinct from the bg-card siblings below it. */}
      <div className="rounded-lg border border-hairline bg-surface-1 p-6 flex flex-col md:flex-row md:items-start md:justify-between gap-5">
        <div className="flex items-baseline gap-4">
          <div className="text-[52px] font-medium leading-none tracking-tight tabular-nums text-primary">
            {a.overall.fit_score}
            <span className="text-[22px] text-muted-foreground font-normal ml-1">/ 10</span>
            <TooltipProvider delayDuration={150}>
              <Tooltip>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    aria-label={t('jobs.assessment.scoreInfoLabel')}
                    className="ml-1.5 inline-flex align-middle rounded-sm text-faint transition-colors hover:text-primary focus-visible:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                  >
                    <Info className="h-4 w-4" />
                  </button>
                </TooltipTrigger>
                <TooltipContent side="bottom" align="start" className="max-w-xs text-xs font-normal leading-relaxed">
                  {t('jobs.assessment.scoreTooltip')}
                </TooltipContent>
              </Tooltip>
            </TooltipProvider>
          </div>
          <div className="flex flex-col gap-1 max-w-prose">
            <span className="text-[11px] uppercase tracking-[0.08em] font-medium text-primary">
              {t('jobs.assessment.tierLine', {
                tier: a.overall.tier,
                recommendation: a.overall.apply_recommendation.toUpperCase(),
              })}
            </span>
            {a.overall.headline && (
              <p className="text-[15px] leading-snug text-foreground">{a.overall.headline}</p>
            )}
            <p className="text-xs text-muted-foreground">
              {t('jobs.detail.overview.recommendedCv')}:{' '}
              <Link to="/strategy?tab=cvs" className="underline underline-offset-2 hover:text-primary">
                {cvTitle}
              </Link>
            </p>
          </div>
        </div>
        <div className="flex gap-2 shrink-0 flex-wrap">
          <Button variant="outline" size="sm" onClick={copyTalkingPoints}>
            <Copy className="h-3.5 w-3.5" />
            {t('jobs.assessment.copyTalkingPoints')}
          </Button>
          <Button variant="outline" size="sm" onClick={discussWithCoach} disabled={discussBusy}>
            <MessageCircle className="h-3.5 w-3.5" />
            {discussBusy ? t('common.generating') : t('jobs.assessment.discussWithCoach')}
          </Button>
          <Button size="sm" onClick={run} disabled={busy}>
            {busy ? t('jobs.assessment.rerunning') : t('jobs.assessment.rerun')}
          </Button>
        </div>
      </div>

      {/* Side-by-side strengths + gaps. Replaces the prior Tabs(Matches/Gaps)
          split — both visible simultaneously now, no tab-switching to compare.
          Per-item details/summary preserves the evidence + quote disclosure. */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="rounded-lg border border-hairline bg-card p-5">
          <h3 className="t-section text-foreground flex items-center gap-2 mb-3">
            <span className="inline-block h-1.5 w-1.5 rounded-full bg-primary" aria-hidden />
            {t('jobs.assessment.matchesHeading')}
          </h3>
          <ul className="space-y-3">
            {(['strong', 'moderate', 'weak'] as const).flatMap((s) =>
              a.matches.filter((m) => m.strength === s).map((m, i) => (
                <li key={`${s}-${i}`}>
                  <details>
                    <summary className="cursor-pointer flex items-start justify-between gap-3 list-none">
                      <span className="text-sm text-foreground leading-snug">{m.requirement}</span>
                      <span className={cn('shrink-0 inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium', strengthBadgeClasses(s))}>
                        {t(STRENGTH_KEYS[s])}
                      </span>
                    </summary>
                    <div className="mt-3 ml-3 space-y-2 text-sm border-l border-hairline pl-3">
                      {m.evidence.map((e, j) => (
                        <div key={j}>
                          <div className="text-foreground">{e.talking_point}</div>
                          {e.quote && (
                            <div className="text-xs text-muted-foreground mt-1 italic">"{e.quote}"</div>
                          )}
                          <div className="text-xs text-faint mt-0.5">— {e.source}</div>
                        </div>
                      ))}
                    </div>
                  </details>
                </li>
              ))
            )}
          </ul>
        </section>

        <section className="rounded-lg border border-hairline bg-card p-5">
          <h3 className="t-section text-foreground flex items-center gap-2 mb-3">
            <span className="inline-block h-1.5 w-1.5 rounded-full bg-attention" aria-hidden />
            {t('jobs.assessment.gapsHeading')}
          </h3>
          <ul className="space-y-3">
            {(['blocker', 'soft', 'nice_to_have'] as const).flatMap((s) =>
              a.gaps.filter((g) => g.severity === s).map((g, i) => (
                <li key={`${s}-${i}`} className="space-y-1">
                  <div className="flex items-start justify-between gap-3">
                    <span className="text-sm text-foreground leading-snug">{g.requirement}</span>
                    <span className={cn('shrink-0 inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium', severityBadgeClasses(s))}>
                      {t(SEVERITY_KEYS[s])}
                    </span>
                  </div>
                  <div className="text-sm text-muted-foreground">
                    <strong className="text-foreground font-medium">{t('jobs.assessment.missing')}</strong>{' '}
                    {g.what_is_missing}
                  </div>
                  <div className="text-sm text-muted-foreground">
                    <strong className="text-foreground font-medium">{t('jobs.assessment.mitigation')}</strong>{' '}
                    {g.mitigation}
                  </div>
                </li>
              ))
            )}
          </ul>
        </section>
      </div>

      {/* Signals to probe — a distinct callout so this secondary, lower-
          confidence read isn't lost at the foot of the narrative (NN/G +
          GOV.UK callout guidance). Only rendered when the JD surfaced any. */}
      {a.hidden_signals.length > 0 && (
        <div className="rounded-lg border border-attention/40 bg-attention/10 p-5">
          <h3 className="t-section text-foreground flex items-center gap-2 mb-3">
            <Flag className="h-3.5 w-3.5 text-attention" aria-hidden />
            {t('jobs.assessment.hiddenSignalsHeading')}
          </h3>
          <ul className="space-y-1.5">
            {a.hidden_signals.map((s, i) => (
              <li key={i} className="flex gap-2 text-sm text-foreground">
                <span className="text-attention select-none" aria-hidden>–</span>
                <span>{s}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* "What this actually means" — the brutal-honest read, now a visible
          titled section. The rationale is split on blank lines (assessor v4
          emits paragraph breaks); a single block falls through unchanged. */}
      <div className="rounded-lg border border-hairline bg-card p-6">
        <h3 className="t-section text-foreground mb-3">
          {t('jobs.assessment.meaningHeading')}
        </h3>
        <div className="space-y-3">
          {splitRationale(a.overall.rationale).map((para, i) => (
            <p key={i} className="text-sm text-foreground leading-relaxed">
              {para}
            </p>
          ))}
        </div>
      </div>
    </div>
  )
}
