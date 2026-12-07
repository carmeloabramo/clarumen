import { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, RefreshCw, XCircle } from 'lucide-react'
import { api } from '../../api'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { formatDateTime } from '@/lib/formatDate'

type TopModel = { model: string; cents: number }

type Health = {
  // connectivity
  llm_configured: boolean
  llm_provider: string
  llm_region: string | null
  default_model: string
  default_model_resolved: string
  prompt_kinds_loaded: number
  database_ok: boolean
  database_ping_ms: number
  // workers & queue
  queue_pending: number
  queue_running: number
  queue_stuck: number
  queue_oldest_pending_age_s: number | null
  worker_last_active: string | null
  // llm activity (24h)
  llm_calls_24h: number
  llm_ok_24h: number
  llm_p95_latency_ms: number | null
  last_successful_call: string | null
  // spend
  spend_today_cents: number
  account_daily_budget_cents: number
  free_account_daily_budget_cents: number | null
  spend_month_to_date_cents: number
  spend_month_projected_cents: number
  monthly_budget_cents: number
  // Paid/comp 30-day allowance (0283); 0 = off.
  paid_allowance_cents: number
  paid_allowance_running_low: number
  paid_allowance_reached: number
  spend_last_1h_cents: number
  daily_budget_cents: number
  top_model_today: TopModel | null
  // usage pulse
  active_users_24h: number
  active_users_7d: number
  assessments_24h: number
  coach_sessions_24h: number
  // safety & moderation (24h)
  free_at_daily_limit_24h: number
  founder_email_configured: boolean
  last_backup_at: string | null
  last_backup_age_h: number | null
  last_backup_bytes: number | null
  last_backup_error: string | null
  output_flags_24h: number
  agent_refusals_24h: number
  // process-local, reset when the api restarts
  classifier_fail_open_since_start: Record<string, number>
}

// Semantic tones, mapped to the project's design tokens (never raw colors).
const TONE = {
  ok: 'text-primary',
  warn: 'text-attention',
  bad: 'text-destructive',
  muted: 'text-muted-foreground',
} as const

function formatCost(cents: number) {
  return `$${(cents / 100).toFixed(2)}`
}

function formatLatency(ms: number) {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${ms}ms`
}

function formatAge(seconds: number) {
  if (seconds < 60) return `${seconds}s`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`
  return `${Math.floor(seconds / 3600)}h`
}

function ago(iso: string, nowMs: number) {
  return formatAge(Math.max(0, Math.floor((nowMs - new Date(iso).getTime()) / 1000)))
}

function Section({ title, rows }: { title: string; rows: [string, React.ReactNode][] }) {
  return (
    <section>
      <h2 className="text-xs font-medium uppercase tracking-wide text-muted-foreground mb-1">
        {title}
      </h2>
      <div className="space-y-1">
        {rows.map(([label, value]) => (
          <div key={label} className="flex items-center gap-4 border-b border-border py-2.5">
            <span className="text-sm text-muted-foreground w-48 shrink-0">{label}</span>
            <span className="text-sm text-foreground">{value}</span>
          </div>
        ))}
      </div>
    </section>
  )
}

export default function AdminHealth() {
  const [health, setHealth] = useState<Health | null>(null)
  const [loading, setLoading] = useState(true)
  const [updatedAt, setUpdatedAt] = useState<number | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [now, setNow] = useState(() => Date.now())

  const load = useCallback(() => {
    setRefreshing(true)
    return api
      .get<Health>('/admin/health')
      .then((h) => {
        setHealth(h)
        setUpdatedAt(Date.now())
      })
      .catch(() => {
        /* keep the last good snapshot on a transient poll failure */
      })
      .finally(() => setRefreshing(false))
  }, [])

  // Initial load + 15s background poll. Background polls never toggle the
  // skeleton — only the very first load does.
  useEffect(() => {
    load().finally(() => setLoading(false))
    const poll = setInterval(load, 15000)
    return () => clearInterval(poll)
  }, [load])

  // 1s tick so the "updated Xs ago" line and worker/age readouts stay live.
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [])

  if (loading) {
    return (
      <div className="space-y-2">
        {[1, 2, 3, 4, 5, 6, 7, 8].map((i) => (
          <Skeleton key={i} className="h-9 w-full" />
        ))}
      </div>
    )
  }
  if (!health) return <p className="text-destructive text-sm">Failed to load health data.</p>

  // ── Derived display values ───────────────────────────────────────────
  const okRate = health.llm_calls_24h > 0 ? (health.llm_ok_24h / health.llm_calls_24h) * 100 : null
  const rateTone =
    okRate === null ? TONE.muted : okRate >= 99 ? TONE.ok : okRate >= 95 ? TONE.warn : TONE.bad

  const oldest = health.queue_oldest_pending_age_s
  const stalled = oldest != null && oldest > 120

  // Worker last job >24h ago: the queue may be empty (fine) or the worker dead.
  const workerStale =
    health.worker_last_active != null &&
    now - new Date(health.worker_last_active).getTime() > 24 * 3600 * 1000

  const limit = health.daily_budget_cents
  const accountLimit = health.account_daily_budget_cents
  const freeLimit = health.free_account_daily_budget_cents ?? null
  const monthLine = health.monthly_budget_cents ?? 0
  const paidAllowance = health.paid_allowance_cents ?? 0
  const monthTone = monthLine <= 0
    ? undefined
    : health.spend_month_projected_cents >= monthLine ? `font-medium ${TONE.bad}`
    : health.spend_month_projected_cents >= monthLine * 0.8 ? `font-medium ${TONE.warn}` : TONE.ok
  const spent = health.spend_today_cents
  const pct = limit > 0 ? Math.min(100, (spent / limit) * 100) : 0
  const budgetTone = limit <= 0 ? TONE.muted : pct >= 90 ? TONE.bad : pct >= 70 ? TONE.warn : TONE.ok
  const budgetFill =
    limit <= 0 ? 'bg-muted-foreground' : pct >= 90 ? 'bg-destructive' : pct >= 70 ? 'bg-attention' : 'bg-primary'

  const countTone = (n: number) => (n > 0 ? TONE.warn : TONE.muted)

  // Daily cron, so >48h means at least one run was missed or failed. >26h is
  // early warning — a single late run, not yet a gap.
  const bAge = health.last_backup_age_h
  const backupRow = bAge === null
    ? <span className={`inline-flex items-center gap-1.5 font-medium ${TONE.bad}`}>
        <XCircle className="h-4 w-4" /> Never — only Render PITR (3 days, same vendor)
      </span>
    : (
      <div className="flex items-center gap-3">
        <span className={`font-medium ${bAge > 48 ? TONE.bad : bAge > 26 ? TONE.warn : TONE.ok}`}>
          {bAge > 48 ? <XCircle className="h-4 w-4 inline mr-1.5" /> : <CheckCircle2 className="h-4 w-4 inline mr-1.5" />}
          {bAge < 1 ? 'just now' : `${bAge}h ago`}
        </span>
        {health.last_backup_bytes != null && (
          <span className="text-muted-foreground text-xs tabular-nums">
            {(health.last_backup_bytes / 1024).toFixed(0)} KB
          </span>
        )}
        {health.last_backup_error && (
          <span className={`text-xs ${TONE.bad}`}>last attempt failed</span>
        )}
      </div>
    )

  const connectivity: [string, React.ReactNode][] = [
    // Labelled by provider. Saying "API key" was accurate until the Bedrock
    // cutover and misleading after it — under bedrock there is no API key, and
    // the row read NOT SET on a perfectly healthy system.
    ['LLM credentials', health.llm_configured
      ? <span className={`inline-flex items-center gap-1.5 font-medium ${TONE.ok}`}><CheckCircle2 className="h-4 w-4" /> {health.llm_provider}{health.llm_region ? ` · ${health.llm_region}` : ''}</span>
      : <span className={`inline-flex items-center gap-1.5 font-medium ${TONE.bad}`}><XCircle className="h-4 w-4" /> NOT SET — LLM calls will fail</span>,
    ],
    // Both names. They differ in production and only this row would show it.
    ['Default model', health.default_model_resolved !== health.default_model
      ? <span className="font-mono text-sm">{health.default_model} <span className={TONE.muted}>&rarr;</span> {health.default_model_resolved}</span>
      : <span className="font-mono text-sm">{health.default_model}</span>,
    ],
    ['Prompt kinds loaded', String(health.prompt_kinds_loaded)],
    ['Database', health.database_ok
      ? <span className={`inline-flex items-center gap-1.5 font-medium ${health.database_ping_ms > 100 ? TONE.warn : TONE.ok}`}><CheckCircle2 className="h-4 w-4" /> postgres · {health.database_ping_ms}ms ping</span>
      : <span className={`inline-flex items-center gap-1.5 font-medium ${TONE.bad}`}><XCircle className="h-4 w-4" /> unreachable</span>,
    ],
  ]

  const workers: [string, React.ReactNode][] = [
    ['Queue depth',
      <span className="font-mono text-sm">
        {health.queue_pending} pending · {health.queue_running} running ·{' '}
        <span className={health.queue_stuck > 0 ? TONE.bad : undefined}>{health.queue_stuck} stuck</span>
      </span>,
    ],
    ['Worker',
      stalled
        ? <span className={`font-medium ${oldest! > 600 ? TONE.bad : TONE.warn}`}>behind · oldest pending {formatAge(oldest!)}</span>
        : health.worker_last_active
          ? <span className={workerStale ? `font-medium ${TONE.warn}` : TONE.ok}>
              {workerStale ? 'stale' : 'active'} · last job {ago(health.worker_last_active, now)} ago
            </span>
          : <span className={TONE.muted}>idle · no jobs yet</span>,
    ],
  ]

  const llm: [string, React.ReactNode][] = [
    ['Calls (24h)',
      okRate === null
        ? <span className={TONE.muted}>no calls in 24h</span>
        : <span><span className="tabular-nums">{health.llm_calls_24h.toLocaleString()}</span> · <span className={`font-medium ${rateTone}`}>{okRate.toFixed(1)}% ok</span></span>,
    ],
    ['p95 latency (24h)',
      health.llm_p95_latency_ms === null
        ? <span className={TONE.muted}>—</span>
        : <span className={health.llm_p95_latency_ms > 60000 ? `font-medium ${TONE.warn}` : health.llm_p95_latency_ms > 8000 ? TONE.warn : undefined}>{formatLatency(health.llm_p95_latency_ms)}</span>,
    ],
    ['Last successful call',
      health.last_successful_call
        ? formatDateTime(health.last_successful_call)
        : <span className={TONE.muted}>None yet</span>,
    ],
    ['Daily budget (global)',
      <div className="flex items-center gap-3">
        <span className={`tabular-nums font-medium ${budgetTone}`}>
          {formatCost(spent)}{limit > 0 ? ` / ${formatCost(limit)}` : ''}
        </span>
        <span className="text-muted-foreground text-xs">{limit > 0 ? 'used · last 24h' : 'spent last 24h · no limit'}</span>
        {limit > 0 && (
          <div className="h-2 w-40 bg-muted rounded overflow-hidden">
            <div className={`h-full ${budgetFill}`} style={{ width: `${pct}%` }} />
          </div>
        )}
      </div>,
    ],
    // The per-account cap is enforced independently of the global one, and is
    // far more likely to be the limit a user actually hits. Showing only the
    // global figure made the page look like there was one budget.
    // Paid/comp: the 30-day allowance bounds cost (0283); the daily limit is
    // optional once it is on, and only a problem when both are off.
    ['Monthly allowance (paid / comp)', paidAllowance > 0
      ? <span className="tabular-nums">
          <span className="font-medium">{formatCost(paidAllowance)}</span> per 30 days ·{' '}
          <span className={health.paid_allowance_running_low > 0 ? TONE.warn : TONE.muted}>
            {health.paid_allowance_running_low} at 80%+
          </span>{' · '}
          <span className={health.paid_allowance_reached > 0 ? TONE.bad : TONE.muted}>
            {health.paid_allowance_reached} reached
          </span>
        </span>
      : <span className={TONE.muted}>off</span>,
    ],
    ['Daily budget (paid / comp)', accountLimit > 0
      ? <span className="tabular-nums font-medium">{formatCost(accountLimit)}</span>
      : paidAllowance > 0
        ? <span className={TONE.muted}>none (the monthly allowance bounds cost)</span>
        : <span className={`inline-flex items-center gap-1.5 font-medium ${TONE.bad}`}>
            <XCircle className="h-4 w-4" /> No limit and no allowance
          </span>,
    ],
    // NULL only before 0283 set it: followed the paid limit.
    ['Daily budget (free)', freeLimit === null
      ? <span className={TONE.muted}>same as paid</span>
      : freeLimit > 0
        ? <span className="tabular-nums font-medium">{formatCost(freeLimit)}</span>
        : <span className={`font-medium ${TONE.warn}`}>No limit</span>,
    ],
  ]

  const spend: [string, React.ReactNode][] = [
    // Calendar month, UTC. A view: the daily caps enforce, this shows the trend.
    ['This month',
      <span className="tabular-nums">
        {formatCost(health.spend_month_to_date_cents)} so far ·{' '}
        <span className={monthTone}>on track for {formatCost(health.spend_month_projected_cents)}</span>
        {monthLine > 0 && <span className={TONE.muted}> of {formatCost(monthLine)} line</span>}
      </span>,
    ],
    ['Spend last 1h', <span className="tabular-nums">{formatCost(health.spend_last_1h_cents)}</span>],
    ['Top model (24h)',
      health.top_model_today
        ? <span className="font-mono text-sm">{health.top_model_today.model} · {formatCost(health.top_model_today.cents)}</span>
        : <span className={TONE.muted}>—</span>,
    ],
  ]

  const usage: [string, React.ReactNode][] = [
    // Counted from Home page visits only (accounts.last_home_at, debounced), so
    // someone who deep-links to the coach or a job without opening Home is missed.
    ['Active users (Home visits)', <span className="tabular-nums">{health.active_users_24h} (24h) · {health.active_users_7d} (7d)</span>],
    ['Assessments (24h)', <span className="tabular-nums">{health.assessments_24h}</span>],
    // Every session created, including ones abandoned before a first message.
    ['Coach sessions started (24h)', <span className="tabular-nums">{health.coach_sessions_24h}</span>],
  ]

  // A non-zero count means a safety layer let messages through unchecked
  // because the classifier call itself failed. The backend returned these
  // counters all along; the page never showed them.
  const failOpen = health.classifier_fail_open_since_start ?? {}
  const failOpenTotal = Object.values(failOpen).reduce((a, b) => a + b, 0)
  const classifierLabel: Record<string, string> = { safety_distress: 'distress', topic_classifier: 'off-topic' }

  const safety: [string, React.ReactNode][] = [
    ['Classifier fail-open (since restart)', failOpenTotal === 0
      ? <span className={`inline-flex items-center gap-1.5 font-medium ${TONE.ok}`}><CheckCircle2 className="h-4 w-4" /> none</span>
      : <span className={`inline-flex items-center gap-1.5 font-medium ${TONE.bad}`}>
          <XCircle className="h-4 w-4" />
          {Object.entries(failOpen).filter(([, n]) => n > 0).map(([k, n]) => `${classifierLabel[k] ?? k} ${n}`).join(' · ')}
          {' '}— messages passed unchecked
        </span>,
    ],
    ['Output flags (24h)', <span className={`tabular-nums font-medium ${countTone(health.output_flags_24h)}`}>{health.output_flags_24h}</span>],
    // Free accounts at the daily AI limit: real use can't get there, so any
    // count here points to a script. Replaced the spend-anomaly detector.
    ['Free accounts at daily limit (24h)', <span className={`tabular-nums font-medium ${countTone(health.free_at_daily_limit_24h)}`}>{health.free_at_daily_limit_24h}</span>],
    // The nightly digest needs a destination and a sender.
    ['Founder email', health.founder_email_configured
      ? <span className={`inline-flex items-center gap-1.5 font-medium ${TONE.ok}`}><CheckCircle2 className="h-4 w-4" /> Configured</span>
      : <span className={`inline-flex items-center gap-1.5 font-medium ${TONE.bad}`}><XCircle className="h-4 w-4" /> NOT SET: the nightly digest is not delivered</span>,
    ],
    // Outcome, not configuration. The credentials live on clarumen-cron alone,
    // so this process cannot see them — but it can see what the cron recorded.
    // Toned on AGE because a backup that silently stopped is the failure that
    // matters, and it looks identical to a working one from every other angle.
    ['Off-platform backup', backupRow],
    ['Agent refusals (24h)', <span className="tabular-nums">{health.agent_refusals_24h}</span>],
  ]

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <p className="text-xs text-muted-foreground">
          {updatedAt ? `Updated ${ago(new Date(updatedAt).toISOString(), now)} ago` : 'Updating…'}
        </p>
        <Button size="sm" variant="secondary" onClick={() => load()} disabled={refreshing}>
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
          Refresh
        </Button>
      </div>

      <Section title="Connectivity" rows={connectivity} />
      <Section title="Workers & queue" rows={workers} />
      <Section title="LLM activity (24h)" rows={llm} />
      <Section title="Spend" rows={spend} />
      <Section title="Usage pulse" rows={usage} />
      <Section title="Safety & moderation (24h)" rows={safety} />
    </div>
  )
}
