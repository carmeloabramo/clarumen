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
  const dayEntries = Object.entries(summary.by_day).sort((a, b) => a[0].localeCompare(b[0]))
  const maxDayCost = Math.max(...dayEntries.map(([, d]) => d.cost_cents), 1)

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
          <h2 className="text-sm font-medium text-foreground mb-3">Daily cost</h2>
          <div className="flex items-end gap-1 h-24">
            {dayEntries.map(([day, d]) => (
              <div
                key={day}
                className="flex flex-col items-center flex-1 min-w-0"
                title={`${day}: ${formatCost(d.cost_cents)}`}
              >
                <div
                  className="bg-primary rounded-sm w-full"
                  style={{ height: `${Math.max(2, (d.cost_cents / maxDayCost) * 80)}px` }}
                />
              </div>
            ))}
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
