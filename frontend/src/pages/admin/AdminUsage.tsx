import { useEffect, useState } from 'react'
import { api } from '../../api'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'

type Summary = {
  period_days: number
  totals: { calls: number; input_tokens: number; output_tokens: number; cost_cents: number }
  by_agent: Record<string, { calls: number; input_tokens: number; output_tokens: number; cost_cents: number }>
  by_day: Record<string, { calls: number; cost_cents: number }>
}

function formatCost(cents: number) {
  return `$${(cents / 100).toFixed(2)}`
}

function formatTokens(n: number) {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000) return `${(n / 1_000).toFixed(0)}k`
  return String(n)
}

type DayStat = { calls: number; cost_cents: number }

function fillDays(byDay: Record<string, DayStat>, periodDays: number): [string, DayStat][] {
  const out: [string, DayStat][] = []
  const today = new Date()
  const base = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate())
  for (let i = periodDays - 1; i >= 0; i--) {
    const key = new Date(base - i * 86_400_000).toISOString().slice(0, 10)
    out.push([key, byDay[key] ?? { calls: 0, cost_cents: 0 }])
  }
  // Keep any out-of-range keys the API returned rather than dropping spend.
  for (const [k, v] of Object.entries(byDay)) {
    if (!out.some(([d]) => d === k)) out.push([k, v])
  }
  return out.sort((a, b) => a[0].localeCompare(b[0]))
}

export default function AdminUsage() {
  const [summary, setSummary] = useState<Summary | null>(null)
  const [days, setDays] = useState(30)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    api.get<Summary>(`/admin/usage/summary?days=${days}`)
      .then(setSummary)
      .finally(() => setLoading(false))
  }, [days])

  if (loading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-8 w-48" />
        <div className="grid grid-cols-4 gap-4">
          {[1, 2, 3, 4].map(i => <Skeleton key={i} className="h-20" />)}
        </div>
        <Skeleton className="h-32 w-full" />
      </div>
    )
  }
  if (!summary) return <p className="text-destructive text-sm">Failed to load usage data.</p>

  const agentEntries = Object.entries(summary.by_agent).sort((a, b) => b[1].cost_cents - a[1].cost_cents)
  // Fill every day of the period (zero where no spend) so bars are evenly
  // spaced and the x-axis is truthful. Keys are ISO dates (UTC).
  const dayEntries = fillDays(summary.by_day, summary.period_days)
  const maxDayCost = Math.max(...dayEntries.map(([, d]) => d.cost_cents), 0)

  return (
    <div className="space-y-8">
      <div className="flex items-center gap-3">
        <span className="text-sm text-muted-foreground">Period:</span>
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

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {[
          ['Calls', String(summary.totals.calls)],
          ['Input tokens', formatTokens(summary.totals.input_tokens)],
          ['Output tokens', formatTokens(summary.totals.output_tokens)],
          ['Cost', formatCost(summary.totals.cost_cents)],
        ].map(([label, value]) => (
          <Card key={label}>
            <CardContent className="p-4">
              <p className="text-xs text-muted-foreground uppercase tracking-wide">{label}</p>
              <p className="text-2xl font-semibold mt-1 text-foreground">{value}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      {dayEntries.length > 0 && (
        <div>
          <div className="flex items-baseline justify-between mb-3">
            <h2 className="text-sm font-medium text-foreground">Daily cost</h2>
            <span className="text-xs text-muted-foreground tabular-nums">
              Peak {formatCost(maxDayCost)}
            </span>
          </div>
          <div className="relative h-28 border-b border-border">
            <span className="absolute left-0 top-0 text-[10px] text-muted-foreground tabular-nums leading-none">
              {formatCost(maxDayCost)}
            </span>
            <div className="absolute inset-x-0 top-0 border-t border-dashed border-border/60" />
            <div className="flex items-end gap-px h-full" role="img" aria-label="Daily cost bar chart">
              {dayEntries.map(([day, d]) => (
                <div
                  key={day}
                  className="group flex-1 min-w-0 h-full flex items-end"
                  title={`${day}: ${formatCost(d.cost_cents)} (${d.calls} calls)`}
                >
                  <div
                    className={
                      d.cost_cents > 0
                        ? 'w-full rounded-t-sm bg-primary group-hover:bg-primary/70'
                        : 'w-full bg-muted-foreground/20'
                    }
                    style={{
                      height:
                        d.cost_cents > 0
                          ? `${Math.max(2, (d.cost_cents / maxDayCost) * 100)}%`
                          : '1px',
                    }}
                  />
                </div>
              ))}
            </div>
          </div>
          <div className="flex justify-between text-xs text-muted-foreground mt-1">
            <span>{dayEntries[0]?.[0]}</span>
            <span>{dayEntries[dayEntries.length - 1]?.[0]}</span>
          </div>
        </div>
      )}

      <div>
        <h2 className="text-sm font-medium text-foreground mb-3">By agent</h2>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Agent</TableHead>
              <TableHead className="text-right">Calls</TableHead>
              <TableHead className="text-right">Input</TableHead>
              <TableHead className="text-right">Output</TableHead>
              <TableHead className="text-right">Cost</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {agentEntries.map(([agent, d]) => (
              <TableRow key={agent}>
                <TableCell className="font-mono text-xs">{agent}</TableCell>
                <TableCell className="text-right text-muted-foreground">{d.calls}</TableCell>
                <TableCell className="text-right text-muted-foreground">{formatTokens(d.input_tokens)}</TableCell>
                <TableCell className="text-right text-muted-foreground">{formatTokens(d.output_tokens)}</TableCell>
                <TableCell className="text-right text-muted-foreground">{formatCost(d.cost_cents)}</TableCell>
              </TableRow>
            ))}
            {agentEntries.length === 0 && (
              <TableRow>
                <TableCell colSpan={5} className="text-center text-muted-foreground py-4">
                  No usage in this period.
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </div>
    </div>
  )
}
