import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { ChevronDown, ChevronRight, ShieldAlert, ShieldCheck } from 'lucide-react'
import { toast } from 'sonner'
import { api, ApiError } from '../../api'
import { Badge } from '@/components/ui/badge'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { formatDateTime } from '@/lib/formatDate'

// Admin-only page (English-only per project convention, docs/04-frontend.md:161).
// Four flag sources rendered as cards; each card captures an admin "safe"
// (false positive) / "unsafe" (confirmed) verdict into moderation_labels —
// the guardrail feedback loop (docs/05-agents.md, 2026-06-16 ADR). Verdicts
// are a curated dataset a human turns into eval cases + prompt/regex edits;
// nothing here auto-edits a live guardrail.

type Verdict = 'safe' | 'unsafe'

type ModerationLabel = {
  id: string
  source_type: string
  source_id: string | null
  guardrail: string
  verdict: Verdict
  excerpt: string
  prior_turn: string | null
  account_id: string | null
  note: string | null
  reviewed_by: string | null
  created_at: string
}

type APIWriteFlag = {
  id: string
  account_id: string
  account_email: string | null
  endpoint: string
  field_name: string
  raw_value: string
  matched_pattern: string
  status: 'reviewed' | 'dismissed' | 'escalated' | null
  reviewed_at: string | null
  reviewed_by: string | null
  created_at: string
}

type AgentRefusal = {
  id: string
  account_id: string
  account_email: string | null
  agent: string
  reason: string
  raw_input: string
  classifier_response: Record<string, unknown> | null
  created_at: string
}

type LLMOutputFlag = {
  id: string
  account_id: string | null
  account_email: string | null
  pattern: string
  agent_name: string
  excerpt: string
  request_id: string | null
  created_at: string
}

type SpendAnomaly = {
  id: string
  account_id: string | null
  account_email: string | null
  trip_reason: string
  s_1h_cents: number
  s_24h_cents: number
  daily_cap_cents: number
  request_id: string | null
  created_at: string
}

const fmtTime = (iso: string) => formatDateTime(iso)
const fmtCost = (cents: number) => `$${(cents / 100).toFixed(2)}`

// ── Labels context ──────────────────────────────────────────────────────────
// Fetched once at the page root so every card knows whether its source already
// carries a verdict (and the page can hide resolved items by default).

type LabelsCtx = {
  labelFor: (sourceType: string, sourceId: string) => ModerationLabel | undefined
  record: (label: ModerationLabel) => void
  showResolved: boolean
}

const LabelsContext = createContext<LabelsCtx | null>(null)
const useLabels = () => {
  const ctx = useContext(LabelsContext)
  if (!ctx) throw new Error('LabelsContext missing')
  return ctx
}

// ── Verdict controls ────────────────────────────────────────────────────────

function VerdictControls({
  sourceType,
  sourceId,
  labelable = true,
  compact = false,
}: {
  sourceType: string
  sourceId: string
  labelable?: boolean
  compact?: boolean
}) {
  const btnCls = compact ? 'h-7 px-2 text-xs' : undefined
  const { labelFor, record } = useLabels()
  const [busy, setBusy] = useState(false)
  const existing = labelFor(sourceType, sourceId)

  if (!labelable) {
    return <span className="text-xs text-muted-foreground">Not a classifier decision — informational</span>
  }

  async function vote(verdict: Verdict) {
    setBusy(true)
    try {
      const label = await api.post<ModerationLabel>('/admin/moderation/labels', {
        source_type: sourceType,
        source_id: sourceId,
        verdict,
      })
      record(label)
      toast.success(verdict === 'safe' ? 'Marked safe (false positive)' : 'Confirmed')
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : 'Failed to save label')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex items-center gap-2">
      {existing && (
        <span
          className={cn(
            'inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium',
            existing.verdict === 'safe' ? 'bg-primary/10 text-primary' : 'bg-destructive/10 text-destructive',
          )}
        >
          {existing.verdict === 'safe' ? <ShieldCheck className="h-3 w-3" /> : <ShieldAlert className="h-3 w-3" />}
          {existing.verdict === 'safe' ? 'Labelled safe' : 'Confirmed unsafe'}
        </span>
      )}
      {existing?.verdict !== 'safe' && (
        <Button size="sm" variant="outline" className={btnCls} disabled={busy} onClick={() => vote('safe')}>
          Mark safe
        </Button>
      )}
      {existing?.verdict !== 'unsafe' && (
        <Button
          size="sm"
          variant="ghost"
          disabled={busy}
          onClick={() => vote('unsafe')}
          className={cn('text-destructive hover:text-destructive/80', btnCls)}
        >
          Confirm
        </Button>
      )}
    </div>
  )
}

// ── Generic card ────────────────────────────────────────────────────────────

function ModerationCard({
  tone,
  category,
  context,
  pattern,
  excerpt,
  email,
  createdAt,
  children,
}: {
  tone: string
  category: string
  context?: string
  pattern?: string
  excerpt: string
  email: string | null
  createdAt: string
  children?: React.ReactNode
}) {
  return (
    <div className="rounded-lg border border-border p-4 space-y-3">
      <div className="flex items-start justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2 text-sm flex-wrap">
          <span className={cn('inline-flex items-center gap-1.5 font-medium', tone)}>
            <span className="h-2 w-2 rounded-full bg-current" />
            {category}
          </span>
          {context && <span className="text-foreground font-medium">{context}</span>}
          {pattern && (
            <Badge variant="secondary" className="text-[10px] py-0 font-mono">
              {pattern}
            </Badge>
          )}
        </div>
        <div className="text-xs text-muted-foreground text-right">
          {email ?? 'unknown'} · {createdAt}
        </div>
      </div>
      <pre className="whitespace-pre-wrap break-words font-mono text-[11px] bg-muted/30 rounded p-2 max-h-40 overflow-auto">
        {excerpt}
      </pre>
      {children && <div className="flex justify-end">{children}</div>}
    </div>
  )
}

// ── Section shell ───────────────────────────────────────────────────────────

function Section({
  title,
  blurb,
  total,
  shown,
  actions,
  children,
}: {
  actions?: React.ReactNode
  title: string
  blurb: string
  total: number | null
  shown: number
  children: React.ReactNode
}) {
  const [open, setOpen] = useState(true)
  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          className="flex items-center gap-1.5 text-lg font-semibold text-foreground"
        >
          {open ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
          {title}
          {total !== null && (
            <span className="text-sm font-normal text-muted-foreground">
              ({shown}{shown !== total ? ` of ${total}` : ''})
            </span>
          )}
        </button>
        {actions}
      </div>
      <p className="text-xs text-muted-foreground">{blurb}</p>
      {open && children}
    </section>
  )
}

function Loading() {
  return (
    <div className="space-y-2">
      {[1, 2, 3].map((i) => (
        <Skeleton key={i} className="h-24 w-full" />
      ))}
    </div>
  )
}

// ── Sections ────────────────────────────────────────────────────────────────

function APIWriteFlagsSection() {
  const { labelFor, showResolved } = useLabels()
  const [rows, setRows] = useState<APIWriteFlag[] | null>(null)

  useEffect(() => {
    api.get<APIWriteFlag[]>('/admin/moderation/api-writes').then(setRows).catch(() => setRows([]))
  }, [])

  // Resolved = carries a verdict label, or a legacy triage status.
  const isResolved = (r: APIWriteFlag) => !!labelFor('api_write_flag', r.id) || !!r.status
  const visible = rows?.filter((r) => showResolved || !isResolved(r)) ?? null

  return (
    <Section
      title="Injection (input)"
      blurb="User free-text fields that matched a prompt-injection pattern at write time (flag-don't-block). Mark safe = false positive (loosen the regex in injection_filter.py); Confirm = real attempt."
      total={rows?.length ?? null}
      shown={visible?.length ?? 0}
    >
      {visible === null ? (
        <Loading />
      ) : visible.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing open.</p>
      ) : (
        <div className="space-y-3">
          {visible.map((r) => (
            <ModerationCard
              key={r.id}
              tone="text-destructive"
              category="Injection"
              context={`${r.endpoint} · ${r.field_name}`}
              pattern={r.matched_pattern}
              excerpt={r.raw_value}
              email={r.account_email}
              createdAt={fmtTime(r.created_at)}
            >
              <VerdictControls sourceType="api_write_flag" sourceId={r.id} />
            </ModerationCard>
          ))}
        </div>
      )}
    </Section>
  )
}

function LLMOutputFlagsSection() {
  const { labelFor, showResolved } = useLabels()
  const [rows, setRows] = useState<LLMOutputFlag[] | null>(null)

  useEffect(() => {
    api.get<LLMOutputFlag[]>('/admin/moderation/output-flags').then(setRows).catch(() => setRows([]))
  }, [])

  const visible = rows?.filter((r) => showResolved || !labelFor('output_flag', r.id)) ?? null

  return (
    <Section
      title="Output flags"
      blurb="Model responses that matched a post-validation pattern (services/output_filter.py) — envelope/system-prompt/jailbreak echo. Already sent to the user; after-the-fact triage. Mark safe = false positive worth loosening; Confirm = real leak."
      total={rows?.length ?? null}
      shown={visible?.length ?? 0}
    >
      {visible === null ? (
        <Loading />
      ) : visible.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing open.</p>
      ) : (
        <div className="space-y-3">
          {visible.map((r) => (
            <ModerationCard
              key={r.id}
              tone="text-attention"
              category="Output"
              context={r.agent_name}
              pattern={r.pattern}
              excerpt={r.excerpt}
              email={r.account_email}
              createdAt={fmtTime(r.created_at)}
            >
              <VerdictControls sourceType="output_flag" sourceId={r.id} />
            </ModerationCard>
          ))}
        </div>
      )}
    </Section>
  )
}

function SpendAnomaliesSection() {
  const { labelFor, record, showResolved } = useLabels()
  const [rows, setRows] = useState<SpendAnomaly[] | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [bulkBusy, setBulkBusy] = useState(false)

  useEffect(() => {
    api.get<SpendAnomaly[]>('/admin/moderation/spend-anomalies').then(setRows).catch(() => setRows([]))
  }, [])

  const visible = rows?.filter((r) => showResolved || !labelFor('spend_anomaly', r.id)) ?? null
  const unresolved = rows?.filter((r) => !labelFor('spend_anomaly', r.id)) ?? []

  // Loops the existing per-item label endpoint client-side (no bulk API).
  // Sequential on purpose: gentle on the API and a failure stops the loop
  // with an accurate count instead of firing 79 doomed requests.
  async function markAllSafe() {
    setConfirmOpen(false)
    setBulkBusy(true)
    let done = 0
    try {
      for (const r of unresolved) {
        const label = await api.post<ModerationLabel>('/admin/moderation/labels', {
          source_type: 'spend_anomaly',
          source_id: r.id,
          verdict: 'safe',
        })
        record(label)
        done++
      }
      toast.success(`Marked ${done} spend anomalies safe`)
    } catch (e) {
      toast.error(
        `${e instanceof ApiError ? e.message : 'Failed to save label'} — marked ${done} of ${unresolved.length}`,
      )
    } finally {
      setBulkBusy(false)
    }
  }

  return (
    <Section
      title="Spend anomalies"
      blurb="Per-account spend trips: ratio-burst (1h > 3× prior-23h avg) or slow-burn (24h > 50% of cap). Labels here tune the thresholds in spend_anomaly.py, not a classifier prompt."
      total={rows?.length ?? null}
      shown={visible?.length ?? 0}
      actions={
        unresolved.length > 1 ? (
          <Button size="sm" variant="outline" disabled={bulkBusy} onClick={() => setConfirmOpen(true)}>
            {bulkBusy ? 'Marking…' : `Mark all safe (${unresolved.length})`}
          </Button>
        ) : undefined
      }
    >
      {visible === null ? (
        <Loading />
      ) : visible.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing open.</p>
      ) : (
        <div className="rounded-lg border border-border divide-y divide-border">
          {visible.map((r) => (
            <div key={r.id} className="flex items-center gap-3 px-3 py-1.5 text-sm">
              <span className="inline-flex items-center gap-1.5 font-medium text-attention shrink-0">
                <span className="h-2 w-2 rounded-full bg-current" />
                {r.trip_reason}
              </span>
              <span className="font-mono text-xs text-muted-foreground tabular-nums shrink-0">
                1h {fmtCost(r.s_1h_cents)} · 24h {fmtCost(r.s_24h_cents)} · cap{' '}
                {r.daily_cap_cents > 0 ? fmtCost(r.daily_cap_cents) : '—'}
              </span>
              <span className="min-w-0 flex-1 truncate text-xs text-foreground" title={r.account_email ?? undefined}>
                {r.account_email ?? 'unknown'}
              </span>
              <span className="text-xs text-muted-foreground shrink-0 hidden md:inline">
                {fmtTime(r.created_at)}
              </span>
              <div className="shrink-0">
                <VerdictControls sourceType="spend_anomaly" sourceId={r.id} compact />
              </div>
            </div>
          ))}
        </div>
      )}
      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Mark {unresolved.length} spend anomalies safe?</AlertDialogTitle>
            <AlertDialogDescription>
              This records a "safe" (false positive) label for every open spend anomaly. The labels feed
              threshold tuning, so only do this if none of them are real.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={markAllSafe}>Mark all safe</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Section>
  )
}

// Reason → display label + tone. Only off_topic is a topic-classifier decision
// that feeds the labelling loop; budget/session-cap refusals are hard limits,
// shown for context but not labellable.
const REFUSAL_META: Record<string, { label: string; tone: string; labelable: boolean }> = {
  off_topic: { label: 'Off-topic', tone: 'text-attention', labelable: true },
  budget_exceeded: { label: 'Budget', tone: 'text-muted-foreground', labelable: false },
  session_cap: { label: 'Session cap', tone: 'text-muted-foreground', labelable: false },
}

function AgentRefusalsSection() {
  const { labelFor, showResolved } = useLabels()
  const [rows, setRows] = useState<AgentRefusal[] | null>(null)

  useEffect(() => {
    api.get<AgentRefusal[]>('/admin/moderation/refusals').then(setRows).catch(() => setRows([]))
  }, [])

  const isResolved = (r: AgentRefusal) =>
    REFUSAL_META[r.reason]?.labelable ? !!labelFor('off_topic_refusal', r.id) : true
  const visible = rows?.filter((r) => showResolved || !isResolved(r)) ?? null

  return (
    <Section
      title="Agent refusals"
      blurb="Where an agent refused user input. Off-topic refusals feed the topic-classifier loop: Mark safe = a real career message wrongly blocked (add to the eval set + tune the prompt at /admin/prompts); Confirm = correctly blocked."
      total={rows?.length ?? null}
      shown={visible?.length ?? 0}
    >
      {visible === null ? (
        <Loading />
      ) : visible.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing open.</p>
      ) : (
        <div className="space-y-3">
          {visible.map((r) => {
            const meta = REFUSAL_META[r.reason] ?? {
              label: r.reason,
              tone: 'text-muted-foreground',
              labelable: false,
            }
            return (
              <ModerationCard
                key={r.id}
                tone={meta.tone}
                category={meta.label}
                context={r.agent}
                excerpt={r.raw_input}
                email={r.account_email}
                createdAt={fmtTime(r.created_at)}
              >
                <VerdictControls
                  sourceType="off_topic_refusal"
                  sourceId={r.id}
                  labelable={meta.labelable}
                />
              </ModerationCard>
            )
          })}
        </div>
      )}
    </Section>
  )
}

// ── Page ────────────────────────────────────────────────────────────────────

export default function AdminModeration() {
  const [labels, setLabels] = useState<Map<string, ModerationLabel>>(new Map())
  const [showResolved, setShowResolved] = useState(false)

  useEffect(() => {
    api
      .get<ModerationLabel[]>('/admin/moderation/labels?limit=2000')
      .then((rows) => {
        const m = new Map<string, ModerationLabel>()
        for (const l of rows) if (l.source_id) m.set(`${l.source_type}:${l.source_id}`, l)
        setLabels(m)
      })
      .catch(() => {
        /* labels are an overlay; the page still works without them */
      })
  }, [])

  const ctx = useMemo<LabelsCtx>(
    () => ({
      labelFor: (t, id) => labels.get(`${t}:${id}`),
      record: (l) =>
        setLabels((prev) => {
          const m = new Map(prev)
          if (l.source_id) m.set(`${l.source_type}:${l.source_id}`, l)
          return m
        }),
      showResolved,
    }),
    [labels, showResolved],
  )

  return (
    <LabelsContext.Provider value={ctx}>
      <div className="space-y-8">
        <div className="flex items-center justify-end">
          <Button variant="outline" size="sm" onClick={() => setShowResolved((s) => !s)}>
            {showResolved ? 'Hide resolved' : 'Show resolved'}
          </Button>
        </div>
        <APIWriteFlagsSection />
        <LLMOutputFlagsSection />
        <SpendAnomaliesSection />
        <AgentRefusalsSection />
      </div>
    </LabelsContext.Provider>
  )
}
