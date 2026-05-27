import { useEffect, useState } from 'react'
import { ShieldAlert, ShieldCheck, ShieldX, ShieldQuestion } from 'lucide-react'
import { toast } from 'sonner'
import { api, ApiError } from '../../api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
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

// Admin-only page (English-only per project convention,
// docs/04-frontend.md:161). Two sections: API write flags (new in Round
// 1 #2, mutable triage) and Agent refusals (read-only viewer that
// closes the unbuilt-viewer gap from Round 3 P0 #14).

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

type StatusFilter = 'unreviewed' | 'all' | 'reviewed' | 'dismissed' | 'escalated'

const STATUS_FILTERS: { key: StatusFilter; label: string }[] = [
  { key: 'unreviewed', label: 'Unreviewed' },
  { key: 'all', label: 'All' },
  { key: 'reviewed', label: 'Reviewed' },
  { key: 'dismissed', label: 'Dismissed' },
  { key: 'escalated', label: 'Escalated' },
]

const STATUS_STYLES: Record<string, string> = {
  reviewed: 'bg-primary/10 text-primary',
  dismissed: 'bg-muted text-muted-foreground',
  escalated: 'bg-destructive/10 text-destructive',
}

function StatusBadge({ status }: { status: string | null }) {
  if (!status) {
    return (
      <span className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium bg-attention/10 text-attention">
        <ShieldQuestion className="h-3 w-3" />
        unreviewed
      </span>
    )
  }
  return (
    <span className={cn('inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium', STATUS_STYLES[status] ?? 'bg-muted')}>
      {status === 'reviewed' && <ShieldCheck className="h-3 w-3" />}
      {status === 'dismissed' && <ShieldX className="h-3 w-3" />}
      {status === 'escalated' && <ShieldAlert className="h-3 w-3" />}
      {status}
    </span>
  )
}

function APIWriteFlagsSection() {
  const [rows, setRows] = useState<APIWriteFlag[] | null>(null)
  const [filter, setFilter] = useState<StatusFilter>('unreviewed')
  const [patchingId, setPatchingId] = useState<string | null>(null)

  const fetchRows = (f: StatusFilter) => {
    const qs = f === 'all' ? '' : `?status=${f}`
    api
      .get<APIWriteFlag[]>(`/admin/moderation/api-writes${qs}`)
      .then(setRows)
      .catch(() => setRows([]))
  }

  useEffect(() => {
    setRows(null)
    fetchRows(filter)
  }, [filter])

  async function patchStatus(id: string, status: 'reviewed' | 'dismissed' | 'escalated') {
    setPatchingId(id)
    try {
      const updated = await api.patch<APIWriteFlag>(`/admin/moderation/api-writes/${id}`, { status })
      setRows(prev => {
        if (!prev) return prev
        // If the current filter would exclude the new state, drop the row;
        // otherwise update in place so the badge reflects the new status.
        if (filter !== 'all' && filter !== status) {
          return prev.filter(r => r.id !== id)
        }
        return prev.map(r => (r.id === id ? updated : r))
      })
      toast.success(`Flag ${status}`)
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : 'Failed to update flag')
    } finally {
      setPatchingId(null)
    }
  }

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <h2 className="text-lg font-semibold text-foreground">API write flags</h2>
        <div className="flex flex-wrap gap-1.5">
          {STATUS_FILTERS.map(f => (
            <Button
              key={f.key}
              variant={filter === f.key ? 'default' : 'outline'}
              size="sm"
              onClick={() => setFilter(f.key)}
            >
              {f.label}
            </Button>
          ))}
        </div>
      </div>

      <p className="text-xs text-muted-foreground">
        Rows where a user-submitted free-text field matched a prompt-injection pattern at write time. The write succeeded
        regardless — these are audit signals, not block events. Triage by Reviewing (benign / false positive), Dismissing
        (noise), or Escalating (worth investigating the account).
      </p>

      {rows === null ? (
        <div className="space-y-2">
          {[1, 2, 3].map(i => <Skeleton key={i} className="h-14 w-full" />)}
        </div>
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No flags matching this filter.</p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-32">When</TableHead>
              <TableHead className="w-48">Account</TableHead>
              <TableHead className="w-40">Endpoint</TableHead>
              <TableHead className="w-32">Field</TableHead>
              <TableHead className="w-40">Pattern</TableHead>
              <TableHead>Raw value (escaped, truncated 4k)</TableHead>
              <TableHead className="w-28">Status</TableHead>
              <TableHead className="w-56 text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map(r => (
              <TableRow key={r.id}>
                <TableCell className="text-xs text-muted-foreground">
                  {new Date(r.created_at).toLocaleString()}
                </TableCell>
                <TableCell className="text-xs">
                  <div className="font-medium text-foreground">{r.account_email ?? 'unknown'}</div>
                  <div className="text-muted-foreground font-mono">{r.account_id.slice(0, 8)}…</div>
                </TableCell>
                <TableCell className="text-xs font-mono">{r.endpoint}</TableCell>
                <TableCell className="text-xs font-mono">{r.field_name}</TableCell>
                <TableCell className="text-xs">
                  <Badge variant="secondary" className="text-[10px] py-0 font-mono">{r.matched_pattern}</Badge>
                </TableCell>
                <TableCell className="text-xs max-w-xl">
                  {/*
                    Always render in a <pre> with white-space: pre-wrap.
                    The backend HTML-escapes raw_value at write time so
                    JSX text rendering displays the literal characters
                    (entities). Never use dangerouslySetInnerHTML.
                  */}
                  <pre className="whitespace-pre-wrap break-words font-mono text-[11px] bg-muted/30 rounded p-2 max-h-32 overflow-auto">
                    {r.raw_value}
                  </pre>
                </TableCell>
                <TableCell><StatusBadge status={r.status} /></TableCell>
                <TableCell className="text-right">
                  <div className="flex justify-end gap-1">
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={patchingId === r.id || r.status === 'reviewed'}
                      onClick={() => patchStatus(r.id, 'reviewed')}
                      title="Mark as reviewed (benign / false positive)"
                    >
                      Review
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={patchingId === r.id || r.status === 'dismissed'}
                      onClick={() => patchStatus(r.id, 'dismissed')}
                      title="Dismiss as noise"
                    >
                      Dismiss
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={patchingId === r.id || r.status === 'escalated'}
                      onClick={() => patchStatus(r.id, 'escalated')}
                      className="text-destructive hover:text-destructive/80"
                      title="Escalate for account review"
                    >
                      Escalate
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  )
}

function AgentRefusalsSection() {
  const [rows, setRows] = useState<AgentRefusal[] | null>(null)
  const [expanded, setExpanded] = useState<boolean>(false)

  useEffect(() => {
    api.get<AgentRefusal[]>('/admin/moderation/refusals').then(setRows).catch(() => setRows([]))
  }, [])

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <h2 className="text-lg font-semibold text-foreground">
          Agent refusals
          {rows && <span className="text-sm font-normal text-muted-foreground ml-2">({rows.length})</span>}
        </h2>
        <Button variant="outline" size="sm" onClick={() => setExpanded(e => !e)}>
          {expanded ? 'Collapse' : 'Expand'}
        </Button>
      </div>

      <p className="text-xs text-muted-foreground">
        Read-only view onto rows where an LLM agent (coach, safety classifier, topic guard) refused to act on user input.
        Pre-2026-05-16 rows hold raw input; later rows are HTML-escaped at write time. Always rendered in a
        <code className="font-mono"> &lt;pre&gt;</code> block — safe regardless.
      </p>

      {!expanded ? null : rows === null ? (
        <div className="space-y-2">
          {[1, 2, 3].map(i => <Skeleton key={i} className="h-14 w-full" />)}
        </div>
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No refusals logged.</p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-32">When</TableHead>
              <TableHead className="w-48">Account</TableHead>
              <TableHead className="w-32">Agent</TableHead>
              <TableHead className="w-32">Reason</TableHead>
              <TableHead>Raw input</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map(r => (
              <TableRow key={r.id}>
                <TableCell className="text-xs text-muted-foreground">
                  {new Date(r.created_at).toLocaleString()}
                </TableCell>
                <TableCell className="text-xs">
                  <div className="font-medium text-foreground">{r.account_email ?? 'unknown'}</div>
                  <div className="text-muted-foreground font-mono">{r.account_id.slice(0, 8)}…</div>
                </TableCell>
                <TableCell className="text-xs font-mono">{r.agent}</TableCell>
                <TableCell className="text-xs">
                  <Badge variant="secondary" className="text-[10px] py-0 font-mono">{r.reason}</Badge>
                </TableCell>
                <TableCell className="text-xs max-w-xl">
                  <pre className="whitespace-pre-wrap break-words font-mono text-[11px] bg-muted/30 rounded p-2 max-h-32 overflow-auto">
                    {r.raw_input}
                  </pre>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  )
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

function LLMOutputFlagsSection() {
  const [rows, setRows] = useState<LLMOutputFlag[] | null>(null)
  const [expanded, setExpanded] = useState<boolean>(false)

  useEffect(() => {
    api.get<LLMOutputFlag[]>('/admin/moderation/output-flags').then(setRows).catch(() => setRows([]))
  }, [])

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <h2 className="text-lg font-semibold text-foreground">
          LLM output flags
          {rows && <span className="text-sm font-normal text-muted-foreground ml-2">({rows.length})</span>}
        </h2>
        <Button variant="outline" size="sm" onClick={() => setExpanded(e => !e)}>
          {expanded ? 'Collapse' : 'Expand'}
        </Button>
      </div>

      <p className="text-xs text-muted-foreground">
        Read-only view onto LLM responses that matched a post-validation pattern from <code className="font-mono">services/output_filter.py</code>
        {' '}— envelope-tag echo, system-prompt echo, jailbreak-payload echo. Flag-don't-block; the response already went to the
        user. Use these as after-the-fact signals of attempted bypass (or false positives worth tuning).
        Each excerpt is HTML-escaped at write time and rendered in a <code className="font-mono">&lt;pre&gt;</code> block.
      </p>

      {!expanded ? null : rows === null ? (
        <div className="space-y-2">
          {[1, 2, 3].map(i => <Skeleton key={i} className="h-14 w-full" />)}
        </div>
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No output flags logged.</p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-32">When</TableHead>
              <TableHead className="w-48">Account</TableHead>
              <TableHead className="w-40">Agent</TableHead>
              <TableHead className="w-40">Pattern</TableHead>
              <TableHead>Excerpt</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map(r => (
              <TableRow key={r.id}>
                <TableCell className="text-xs text-muted-foreground">
                  {new Date(r.created_at).toLocaleString()}
                  {r.request_id && (
                    <div className="font-mono text-[10px] mt-0.5">req {r.request_id}</div>
                  )}
                </TableCell>
                <TableCell className="text-xs">
                  <div className="font-medium text-foreground">{r.account_email ?? 'unknown'}</div>
                  {r.account_id && (
                    <div className="text-muted-foreground font-mono">{r.account_id.slice(0, 8)}…</div>
                  )}
                </TableCell>
                <TableCell className="text-xs font-mono">{r.agent_name}</TableCell>
                <TableCell className="text-xs">
                  <Badge variant="secondary" className="text-[10px] py-0 font-mono">{r.pattern}</Badge>
                </TableCell>
                <TableCell className="text-xs max-w-xl">
                  <pre className="whitespace-pre-wrap break-words font-mono text-[11px] bg-muted/30 rounded p-2 max-h-32 overflow-auto">
                    {r.excerpt}
                  </pre>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  )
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

function SpendAnomaliesSection() {
  const [rows, setRows] = useState<SpendAnomaly[] | null>(null)
  const [expanded, setExpanded] = useState<boolean>(false)

  useEffect(() => {
    api.get<SpendAnomaly[]>('/admin/moderation/spend-anomalies').then(setRows).catch(() => setRows([]))
  }, [])

  const fmt = (cents: number): string => `$${(cents / 100).toFixed(2)}`

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <h2 className="text-lg font-semibold text-foreground">
          Spend anomalies
          {rows && <span className="text-sm font-normal text-muted-foreground ml-2">({rows.length})</span>}
        </h2>
        <Button variant="outline" size="sm" onClick={() => setExpanded(e => !e)}>
          {expanded ? 'Collapse' : 'Expand'}
        </Button>
      </div>

      <p className="text-xs text-muted-foreground">
        Per-account LLM spend trips: ratio-burst (1h spend &gt; 3× prior-23h average) or slow-burn
        (24h spend &gt; 50% of daily cap). Source: <code className="font-mono">services/spend_anomaly.py</code>.
        Alerts only — no ack action. Investigation lever is to inspect the account and revoke
        sessions via <code className="font-mono">/auth/sessions</code> if a compromised cookie is suspected.
      </p>

      {!expanded ? null : rows === null ? (
        <div className="space-y-2">
          {[1, 2, 3].map(i => <Skeleton key={i} className="h-14 w-full" />)}
        </div>
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No spend anomalies logged.</p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-32">When</TableHead>
              <TableHead className="w-48">Account</TableHead>
              <TableHead className="w-32">Trip</TableHead>
              <TableHead className="w-24 text-right">1h spend</TableHead>
              <TableHead className="w-24 text-right">24h spend</TableHead>
              <TableHead className="w-24 text-right">Daily cap</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map(r => (
              <TableRow key={r.id}>
                <TableCell className="text-xs text-muted-foreground">
                  {new Date(r.created_at).toLocaleString()}
                  {r.request_id && (
                    <div className="font-mono text-[10px] mt-0.5">req {r.request_id}</div>
                  )}
                </TableCell>
                <TableCell className="text-xs">
                  <div className="font-medium text-foreground">{r.account_email ?? 'unknown'}</div>
                  {r.account_id && (
                    <div className="text-muted-foreground font-mono">{r.account_id.slice(0, 8)}…</div>
                  )}
                </TableCell>
                <TableCell className="text-xs">
                  <Badge variant="secondary" className="text-[10px] py-0 font-mono">{r.trip_reason}</Badge>
                </TableCell>
                <TableCell className="text-xs text-right font-mono">{fmt(r.s_1h_cents)}</TableCell>
                <TableCell className="text-xs text-right font-mono">{fmt(r.s_24h_cents)}</TableCell>
                <TableCell className="text-xs text-right font-mono text-muted-foreground">
                  {r.daily_cap_cents > 0 ? fmt(r.daily_cap_cents) : '—'}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  )
}

export default function AdminModeration() {
  return (
    <div className="space-y-8">
      <APIWriteFlagsSection />
      <LLMOutputFlagsSection />
      <SpendAnomaliesSection />
      <AgentRefusalsSection />
    </div>
  )
}
