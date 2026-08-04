import { useEffect, useState } from 'react'
import { api } from '../../api'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { cn } from '@/lib/utils'

// Admin-only — kept English-only by project convention (see docs/04-frontend.md).

type FunnelRow = {
  cohort_week: string  // ISO date (Monday of the week)
  cohort_size: number
  job_created: number
  job_assessed: number
  coach_message_sent: number
  return_visit: number
}

type TopEvent = { event: string; count: number }

type RecentEvent = {
  id: string
  created_at: string
  event: string
  account_id: string | null
  properties: Record<string, unknown>
}

type SurfaceView = {
  surface: string
  tab: string | null
  views: number
  accounts: number
}

type AnalyticsResponse = {
  funnel: FunnelRow[]
  top_events: TopEvent[]
  recent_events: RecentEvent[]
  surface_usage: SurfaceView[]
}

// Display order for the funnel — left-to-right, narrowing. The key type
// excludes `cohort_week` (the only non-numeric FunnelRow field) so `r[m.key]`
// resolves to `number` without a runtime cast.
type MilestoneKey = Exclude<keyof FunnelRow, 'cohort_week'>

const MILESTONES: { key: MilestoneKey; label: string }[] = [
  { key: 'cohort_size', label: 'Signups' },
  { key: 'job_created', label: 'Job' },
  { key: 'job_assessed', label: 'Assessment' },
  { key: 'coach_message_sent', label: 'Coach' },
  { key: 'return_visit', label: 'Return' },
]

function pct(part: number, whole: number): string {
  if (whole === 0) return '—'
  return `${Math.round((part / whole) * 100)}%`
}

function FunnelTable({ rows }: { rows: FunnelRow[] }) {
  if (rows.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No signups in the last 30 days yet. Once accounts sign up and use the product,
        weekly cohorts will appear here with conversion rates at each milestone.
      </p>
    )
  }
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Cohort (week of)</TableHead>
          {MILESTONES.map((m) => (
            <TableHead key={m.key} className="text-right">{m.label}</TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((r) => (
          <TableRow key={r.cohort_week}>
            <TableCell className="font-medium tabular-nums">{r.cohort_week}</TableCell>
            {MILESTONES.map((m) => {
              const val = r[m.key]
              const isCohortSize = m.key === 'cohort_size'
              const display = isCohortSize ? val : `${val} (${pct(val, r.cohort_size)})`
              return (
                <TableCell key={m.key} className="text-right tabular-nums">
                  {display}
                </TableCell>
              )
            })}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

function TopEventsBars({ rows }: { rows: TopEvent[] }) {
  if (rows.length === 0) {
    return <p className="text-sm text-muted-foreground">No events in the last 30 days.</p>
  }
  const max = Math.max(...rows.map((r) => r.count))
  return (
    <div className="space-y-1.5">
      {rows.map((r) => (
        <div key={r.event} className="flex items-center gap-3">
          <div className="w-48 text-sm text-foreground truncate" title={r.event}>
            {r.event}
          </div>
          <div className="flex-1 h-5 bg-muted rounded overflow-hidden">
            <div
              className="h-full bg-primary"
              style={{ width: `${(r.count / max) * 100}%` }}
            />
          </div>
          <div className="w-16 text-right text-sm tabular-nums text-muted-foreground">
            {r.count}
          </div>
        </div>
      ))}
    </div>
  )
}

// P4 "measure before cutting" — per-surface/tab views + distinct accounts.
// Same bar treatment as TopEventsBars, with the accounts column added
// (views alone can be one power user; accounts says how many people a
// surface actually serves — the number IA decisions should read).
function SurfaceUsageBars({ rows }: { rows: SurfaceView[] }) {
  if (rows.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No surface views yet. The frontend reports them from this release on —
        give it a few days of real usage before reading anything into it.
      </p>
    )
  }
  const max = Math.max(...rows.map((r) => r.views))
  return (
    <div className="space-y-1.5">
      {rows.map((r) => {
        const label = r.tab ? `${r.surface} · ${r.tab}` : r.surface
        return (
          <div key={label} className="flex items-center gap-3">
            <div className="w-48 text-sm text-foreground truncate" title={label}>
              {label}
            </div>
            <div className="flex-1 h-5 bg-muted rounded overflow-hidden">
              <div
                className="h-full bg-primary"
                style={{ width: `${(r.views / max) * 100}%` }}
              />
            </div>
            <div className="w-16 text-right text-sm tabular-nums text-muted-foreground">
              {r.views}
            </div>
            <div
              className="w-20 text-right text-xs tabular-nums text-muted-foreground/70"
              title="Distinct accounts"
            >
              {r.accounts} acct{r.accounts === 1 ? '' : 's'}
            </div>
          </div>
        )
      })}
    </div>
  )
}

function RecentFeed({ rows }: { rows: RecentEvent[] }) {
  if (rows.length === 0) {
    return <p className="text-sm text-muted-foreground">No events recorded yet.</p>
  }
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead className="w-44">When</TableHead>
          <TableHead className="w-56">Event</TableHead>
          <TableHead className="w-32">Account</TableHead>
          <TableHead>Properties</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((e) => (
          <TableRow key={e.id}>
            <TableCell className="tabular-nums text-xs text-muted-foreground">
              {/* Explicit locale: admin is English-only by convention, so the
                  format shouldn't shift between IT and EN browser locales. */}
              {new Date(e.created_at).toLocaleString('en-GB', {
                dateStyle: 'short',
                timeStyle: 'medium',
              })}
            </TableCell>
            <TableCell className="font-medium text-sm">{e.event}</TableCell>
            <TableCell className="text-xs text-muted-foreground font-mono">
              {e.account_id ? e.account_id.slice(0, 8) : '—'}
            </TableCell>
            <TableCell className={cn('text-xs font-mono break-all')}>
              {Object.keys(e.properties).length === 0
                ? '—'
                : JSON.stringify(e.properties)}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export default function AdminAnalytics() {
  const [data, setData] = useState<AnalyticsResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .get<AnalyticsResponse>('/admin/analytics')
      .then(setData)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'Failed to load'))
  }, [])

  if (error) return <p className="text-sm text-destructive">Failed to load analytics: {error}</p>
  if (!data) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    )
  }

  return (
    <div className="space-y-10">
      <section>
        <h2 className="text-sm font-semibold text-foreground mb-3">
          Funnel — weekly cohorts (last 30 days)
        </h2>
        <p className="text-xs text-muted-foreground mb-3">
          Each row is the cohort of accounts that signed up in that ISO week. Columns show
          how many of those accounts reached each milestone (with conversion % off the cohort
          size). Return = at least one <code>login_completed</code> event after signup.
        </p>
        <FunnelTable rows={data.funnel} />
      </section>

      <section>
        <h2 className="text-sm font-semibold text-foreground mb-3">
          Top events (last 30 days)
        </h2>
        <TopEventsBars rows={data.top_events} />
      </section>

      <section>
        <h2 className="text-sm font-semibold text-foreground mb-3">
          Surface usage (last 30 days)
        </h2>
        <p className="text-xs text-muted-foreground mb-3">
          Views per page/tab with distinct accounts — the measure-before-cutting
          signal for IA decisions (which Strategy Library and job tabs are
          actually used, whether Programs gets deliberate visits). Aggregate
          only; no per-user timeline exists.
        </p>
        <SurfaceUsageBars rows={data.surface_usage} />
      </section>

      <section>
        <h2 className="text-sm font-semibold text-foreground mb-3">
          Recent feed (last 100)
        </h2>
        <RecentFeed rows={data.recent_events} />
      </section>
    </div>
  )
}
