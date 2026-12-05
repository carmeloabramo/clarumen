import { useEffect, useState } from 'react'
import { api } from '../../api'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'

type FunnelRow = {
  event: string
  accounts: number
  pct_of_cohort: number
}

type Summary = {
  period_days: number
  cohort_total: number
  funnel: FunnelRow[]
  by_day: Record<string, Record<string, number>>
}

const EVENT_LABEL: Record<string, string> = {
  signup_completed: 'Sign-up',
  onboarding_completed: 'Onboarding committed (intent set)',
  coach_session_started: 'First coach session opened',
  coach_synthesis_completed: 'First synthesis completed',
  job_tailored: 'First tailored CV',
  quota_exceeded: 'Hit free-tier quota',
  upgrade_clicked: 'Clicked upgrade CTA',
}

function formatPct(p: number) {
  return `${(p * 100).toFixed(1)}%`
}

export default function AdminFunnel() {
  const [summary, setSummary] = useState<Summary | null>(null)
  const [days, setDays] = useState(30)
  const [loading, setLoading] = useState(true)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    setLoading(true)
    setSummary(null)
    api.get<Summary>(`/admin/analytics/funnel?days=${days}`)
      .then(setSummary)
      .catch(() => {/* surfaces via the !summary fallback below */})
      .finally(() => setLoading(false))
  }, [days, reloadKey])

  if (loading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-8 w-48" />
        <div className="grid grid-cols-1 gap-3">
          {[1, 2, 3, 4, 5, 6, 7].map(i => <Skeleton key={i} className="h-12" />)}
        </div>
      </div>
    )
  }
  if (!summary) {
    return (
      <div className="space-y-3">
        <p className="text-destructive text-sm">Failed to load funnel data.</p>
        <Button size="sm" variant="secondary" onClick={() => setReloadKey(k => k + 1)}>
          Retry
        </Button>
      </div>
    )
  }

  const cohortTotal = summary.cohort_total
  const rows = summary.funnel
  const byDayEntries = Object.entries(summary.by_day).sort((a, b) => a[0].localeCompare(b[0]))

  // Drop-off vs previous funnel row — surfaces the "biggest leak" at a glance.
  // Row 0 (signup) has no previous step so the value is null and renders as "—".
  const dropoffs: (number | null)[] = rows.map((row, i) => {
    if (i === 0) return null
    const prev = rows[i - 1].accounts
    if (prev === 0) return null
    return 1 - row.accounts / prev
  })

  // The signup row is always 100% of its own cohort (the cohort IS those who
  // signed up). The bar widths scale to cohort_total so subsequent rows can
  // never overshoot — which means rendering a stale-signup-from-outside-window
  // event would visually clamp to 100%.
  const barMax = Math.max(cohortTotal, 1)

  return (
    <div className="space-y-8">
      <div className="flex items-center gap-3">
        <span className="text-sm text-muted-foreground">Window:</span>
        {[7, 30, 90].map((d) => (
          <Button
            key={d}
            size="sm"
            variant={days === d ? 'default' : 'secondary'}
            onClick={() => setDays(d)}
          >
            {d}d
          </Button>
        ))}
      </div>

      <Card>
        <CardContent className="p-4">
          <p className="text-xs text-muted-foreground uppercase tracking-wide">Signup cohort</p>
          <p className="text-2xl font-semibold mt-1 text-foreground">{cohortTotal}</p>
          <p className="text-xs text-muted-foreground mt-1">
            Accounts with a signup event in the last {days} days. Funnel steps below count any-time
            completion (first occurrence) by these accounts.
          </p>
        </CardContent>
      </Card>

      <div>
        <h2 className="text-sm font-medium text-foreground mb-3">Funnel</h2>
        {cohortTotal === 0 && (
          <p className="text-sm text-muted-foreground rounded-md border border-dashed border-border px-3 py-2 mb-3">
            No signups in this window. Pick a longer period or wait for the first cohort to arrive.
          </p>
        )}
        <div className="space-y-2">
          {rows.map((row, i) => {
            const widthPct = (row.accounts / barMax) * 100
            const drop = dropoffs[i]
            return (
              <div key={row.event} className="flex items-center gap-3">
                <span className="text-xs text-muted-foreground w-72 truncate" title={EVENT_LABEL[row.event] ?? row.event}>
                  {EVENT_LABEL[row.event] ?? row.event}
                </span>
                <div className="flex-1 bg-muted h-7 rounded overflow-hidden relative">
                  <div
                    className="bg-primary h-full"
                    style={{ width: `${widthPct}%` }}
                  />
                  <span className="absolute inset-0 flex items-center justify-end pr-2 text-xs font-mono text-foreground">
                    {row.accounts} · {formatPct(row.pct_of_cohort)}
                  </span>
                </div>
                <span className="text-xs text-muted-foreground w-20 text-right tabular-nums">
                  {drop === null ? '—' : `↓ ${formatPct(drop)}`}
                </span>
              </div>
            )
          })}
        </div>
      </div>

      {byDayEntries.length > 0 && (
        <div>
          <h2 className="text-sm font-medium text-foreground mb-3">First-occurrence events by day</h2>
          <p className="text-xs text-muted-foreground mb-3">
            Counts the day on which each cohort account first hit each event — not cumulative.
          </p>
          <div className="overflow-x-auto">
            <table className="min-w-full text-xs">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left py-1.5 pr-3 font-medium text-muted-foreground">Day</th>
                  {rows.map(r => (
                    <th key={r.event} className="text-right py-1.5 px-2 font-medium text-muted-foreground">
                      {r.event}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {byDayEntries.map(([day, counts]) => (
                  <tr key={day} className="border-b border-border/40">
                    <td className="py-1 pr-3 font-mono text-muted-foreground">{day}</td>
                    {rows.map(r => (
                      <td key={r.event} className="text-right py-1 px-2 tabular-nums">
                        {counts[r.event] || 0}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
