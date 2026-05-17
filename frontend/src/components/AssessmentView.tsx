import { useState } from 'react'
import { AlertCircle, Copy, Loader2, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { JobDetail } from '../types'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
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

// Empty-state card shared between the `idle` branch and the
// `succeeded`-but-missing-assessment_json edge case. Both render the
// same Card + Run button + error line. Extracted to avoid drift if the
// empty-state UI changes.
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
    <Card>
      <CardContent className="p-6 text-center">
        <p className="text-muted-foreground mb-4">
          {t('jobs.assessment.noneYet')}
        </p>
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
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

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

  // Auto-fire lifecycle (migration 0060 + 0061): the assessment runs
  // as a background task on job creation and on manual refresh. The
  // five states map to distinct UI:
  //   idle      — never been assessed; no auto-fire queued. UI shows Run.
  //               Backfilled state for jobs created before commit 4da0225.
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
      <Card>
        <CardContent className="p-6 text-center">
          <Loader2 className="h-5 w-5 mx-auto mb-3 animate-spin text-primary" />
          <p className="text-sm text-foreground font-medium">
            {status === 'pending'
              ? t('jobs.assessment.pendingQueued')
              : t('jobs.assessment.runningAuto')}
          </p>
          <p className="text-xs text-muted-foreground mt-1">
            {t('jobs.assessment.runningHint')}
          </p>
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

  // Status is 'succeeded' but assessment_json is missing — narrow edge
  // case (e.g. backfilled rows from migration 0060 without assessment_json).
  // Treat as if no assessment exists; offer the manual Refresh entrypoint.
  if (!a) {
    return <NoAssessmentYet onRun={run} busy={busy} error={error} />
  }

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

  const strengthBadge = (s: 'strong' | 'moderate' | 'weak') => {
    const styles = {
      strong: 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300',
      moderate: 'bg-blue-100 text-blue-900 dark:bg-blue-950/50 dark:text-blue-300',
      weak: 'bg-muted text-muted-foreground',
    }
    return <span className={cn('text-xs rounded px-2 py-0.5 font-medium', styles[s])}>{t(STRENGTH_KEYS[s])}</span>
  }

  const severityBadge = (s: 'blocker' | 'soft' | 'nice_to_have') => {
    const styles = {
      blocker: 'bg-red-100 text-red-900 dark:bg-red-950/50 dark:text-red-300',
      soft: 'bg-amber-100 text-amber-900 dark:bg-amber-950/50 dark:text-amber-300',
      nice_to_have: 'bg-muted text-muted-foreground',
    }
    return <span className={cn('text-xs rounded px-2 py-0.5 font-medium', styles[s])}>{t(SEVERITY_KEYS[s])}</span>
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="p-4 flex flex-col md:flex-row md:items-start md:justify-between gap-4">
          <div>
            <div className="text-3xl font-semibold text-foreground">{a.overall.fit_score} / 10</div>
            <div className="text-sm text-foreground mt-1">
              {t('jobs.assessment.tierLine', {
                tier: a.overall.tier,
                recommendation: a.overall.apply_recommendation.toUpperCase(),
                slot: a.overall.recommended_cv_slot,
              })}
            </div>
            <p className="text-sm text-muted-foreground mt-2 max-w-xl">{a.overall.rationale}</p>
            {a.hidden_signals.length > 0 && (
              <p className="text-xs text-muted-foreground/70 mt-2">
                {t('jobs.assessment.hiddenSignals')} {a.hidden_signals.join(' · ')}
              </p>
            )}
          </div>
          <div className="flex gap-2 shrink-0">
            <Button variant="outline" size="sm" onClick={copyTalkingPoints}>
              <Copy className="h-3.5 w-3.5" />
              {t('jobs.assessment.copyTalkingPoints')}
            </Button>
            <Button size="sm" onClick={run} disabled={busy}>
              {busy ? t('jobs.assessment.rerunning') : t('jobs.assessment.rerun')}
            </Button>
          </div>
        </CardContent>
      </Card>

      <Tabs defaultValue="matches">
        <TabsList>
          <TabsTrigger value="matches">{t('jobs.assessment.matchesTab', { count: a.matches.length })}</TabsTrigger>
          <TabsTrigger value="gaps">{t('jobs.assessment.gapsTab', { count: a.gaps.length })}</TabsTrigger>
        </TabsList>

        <TabsContent value="matches" className="mt-4 space-y-2">
          {(['strong', 'moderate', 'weak'] as const).flatMap((s) =>
            a.matches.filter((m) => m.strength === s).map((m, i) => (
              <Card key={`${s}-${i}`}>
                <CardContent className="p-3">
                  <details>
                    <summary className="cursor-pointer flex items-center justify-between">
                      <span className="text-sm font-medium text-foreground">{m.requirement}</span>
                      {strengthBadge(s)}
                    </summary>
                    <div className="mt-3 space-y-2 text-sm">
                      {m.evidence.map((e, j) => (
                        <div key={j} className="border-l-2 border-border pl-3">
                          <div className="text-foreground">{e.talking_point}</div>
                          {e.quote && <div className="text-xs text-muted-foreground mt-1 italic">"{e.quote}"</div>}
                          <div className="text-xs text-muted-foreground/70">— {e.source}</div>
                        </div>
                      ))}
                    </div>
                  </details>
                </CardContent>
              </Card>
            ))
          )}
        </TabsContent>

        <TabsContent value="gaps" className="mt-4 space-y-2">
          {(['blocker', 'soft', 'nice_to_have'] as const).flatMap((s) =>
            a.gaps.filter((g) => g.severity === s).map((g, i) => (
              <Card key={`${s}-${i}`}>
                <CardContent className="p-3">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-medium text-foreground">{g.requirement}</span>
                    {severityBadge(s)}
                  </div>
                  <div className="text-sm text-foreground mt-2">
                    <strong>{t('jobs.assessment.missing')}</strong> <span className="text-muted-foreground">{g.what_is_missing}</span>
                  </div>
                  <div className="text-sm text-foreground mt-1">
                    <strong>{t('jobs.assessment.mitigation')}</strong> <span className="text-muted-foreground">{g.mitigation}</span>
                  </div>
                </CardContent>
              </Card>
            ))
          )}
        </TabsContent>
      </Tabs>

    </div>
  )
}
