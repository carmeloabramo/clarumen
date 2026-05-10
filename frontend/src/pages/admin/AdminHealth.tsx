import { useEffect, useState } from 'react'
import { api } from '../../api'

type Health = {
  api_key_configured: boolean
  default_model: string
  prompt_kinds_loaded: number
  last_successful_call: string | null
}

export default function AdminHealth() {
  const [health, setHealth] = useState<Health | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.get<Health>('/admin/health').then(setHealth).finally(() => setLoading(false))
  }, [])

  if (loading) return <div className="text-neutral-500 text-sm">Loading…</div>
  if (!health) return <div className="text-red-600 text-sm">Failed to load health data.</div>

  const rows: [string, React.ReactNode][] = [
    ['API key', health.api_key_configured
      ? <span className="text-green-700 font-medium">Configured</span>
      : <span className="text-red-600 font-medium">NOT SET — LLM calls will fail</span>
    ],
    ['Default model', <span className="font-mono text-sm">{health.default_model}</span>],
    ['Prompt kinds loaded', String(health.prompt_kinds_loaded)],
    ['Last successful call', health.last_successful_call
      ? new Date(health.last_successful_call).toLocaleString()
      : <span className="text-neutral-400">None yet</span>
    ],
  ]

  return (
    <div className="space-y-3">
      {rows.map(([label, value]) => (
        <div key={label} className="flex items-center gap-4 border-b border-neutral-100 py-2">
          <span className="text-sm text-neutral-500 w-48 shrink-0">{label}</span>
          <span className="text-sm">{value}</span>
        </div>
      ))}
    </div>
  )
}
