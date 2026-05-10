import { useEffect, useState } from 'react'
import { api } from '../../api'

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

  if (loading) return <div className="text-neutral-500 text-sm">Loading…</div>
  if (!summary) return <div className="text-red-600 text-sm">Failed to load usage data.</div>

  const agentEntries = Object.entries(summary.by_agent).sort((a, b) => b[1].cost_cents - a[1].cost_cents)
  const dayEntries = Object.entries(summary.by_day).sort((a, b) => a[0].localeCompare(b[0]))
  const maxDayCost = Math.max(...dayEntries.map(([, d]) => d.cost_cents), 1)

  return (
    <div className="space-y-8">
      <div className="flex items-center gap-3">
        <span className="text-sm text-neutral-500">Period:</span>
        {[7, 30, 90].map((d) => (
          <button
            key={d}
            onClick={() => setDays(d)}
            className={`px-3 py-1 rounded text-sm ${days === d ? 'bg-neutral-900 text-white' : 'bg-neutral-100 text-neutral-700'}`}
          >
            {d}d
          </button>
        ))}
      </div>

      <div className="grid grid-cols-4 gap-4">
        {[
          ['Calls', String(summary.totals.calls)],
          ['Input tokens', formatTokens(summary.totals.input_tokens)],
          ['Output tokens', formatTokens(summary.totals.output_tokens)],
          ['Cost', formatCost(summary.totals.cost_cents)],
        ].map(([label, value]) => (
          <div key={label} className="border border-neutral-200 rounded-lg p-4">
            <p className="text-xs text-neutral-500 uppercase tracking-wide">{label}</p>
            <p className="text-2xl font-semibold mt-1">{value}</p>
          </div>
        ))}
      </div>

      {dayEntries.length > 0 && (
        <div>
          <h2 className="text-sm font-medium text-neutral-700 mb-3">Daily cost</h2>
          <div className="flex items-end gap-1 h-24">
            {dayEntries.map(([day, d]) => (
              <div key={day} className="flex flex-col items-center flex-1 min-w-0" title={`${day}: ${formatCost(d.cost_cents)}`}>
                <div
                  className="bg-neutral-800 rounded-sm w-full"
                  style={{ height: `${Math.max(2, (d.cost_cents / maxDayCost) * 80)}px` }}
                />
              </div>
            ))}
          </div>
          <div className="flex justify-between text-xs text-neutral-400 mt-1">
            <span>{dayEntries[0]?.[0]}</span>
            <span>{dayEntries[dayEntries.length - 1]?.[0]}</span>
          </div>
        </div>
      )}

      <div>
        <h2 className="text-sm font-medium text-neutral-700 mb-3">By agent</h2>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-neutral-500 border-b border-neutral-200">
              <th className="pb-2 font-medium">Agent</th>
              <th className="pb-2 font-medium text-right">Calls</th>
              <th className="pb-2 font-medium text-right">Input</th>
              <th className="pb-2 font-medium text-right">Output</th>
              <th className="pb-2 font-medium text-right">Cost</th>
            </tr>
          </thead>
          <tbody>
            {agentEntries.map(([agent, d]) => (
              <tr key={agent} className="border-b border-neutral-100">
                <td className="py-1.5 font-mono text-xs">{agent}</td>
                <td className="py-1.5 text-right text-neutral-600">{d.calls}</td>
                <td className="py-1.5 text-right text-neutral-600">{formatTokens(d.input_tokens)}</td>
                <td className="py-1.5 text-right text-neutral-600">{formatTokens(d.output_tokens)}</td>
                <td className="py-1.5 text-right text-neutral-600">{formatCost(d.cost_cents)}</td>
              </tr>
            ))}
            {agentEntries.length === 0 && (
              <tr><td colSpan={5} className="py-4 text-center text-neutral-400">No usage in this period.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
