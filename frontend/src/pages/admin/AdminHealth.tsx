import { useEffect, useState } from 'react'
import { CheckCircle2, XCircle } from 'lucide-react'
import { api } from '../../api'
import { Skeleton } from '@/components/ui/skeleton'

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

  if (loading) {
    return (
      <div className="space-y-2">
        {[1, 2, 3, 4].map(i => <Skeleton key={i} className="h-9 w-full" />)}
      </div>
    )
  }
  if (!health) return <p className="text-destructive text-sm">Failed to load health data.</p>

  const rows: [string, React.ReactNode][] = [
    ['API key', health.api_key_configured
      ? <span className="inline-flex items-center gap-1.5 text-emerald-600 dark:text-emerald-400 font-medium"><CheckCircle2 className="h-4 w-4" /> Configured</span>
      : <span className="inline-flex items-center gap-1.5 text-destructive font-medium"><XCircle className="h-4 w-4" /> NOT SET — LLM calls will fail</span>
    ],
    ['Default model', <span className="font-mono text-sm">{health.default_model}</span>],
    ['Prompt kinds loaded', String(health.prompt_kinds_loaded)],
    ['Last successful call', health.last_successful_call
      ? new Date(health.last_successful_call).toLocaleString()
      : <span className="text-muted-foreground">None yet</span>
    ],
  ]

  return (
    <div className="space-y-1">
      {rows.map(([label, value]) => (
        <div key={label} className="flex items-center gap-4 border-b border-border py-2.5">
          <span className="text-sm text-muted-foreground w-48 shrink-0">{label}</span>
          <span className="text-sm text-foreground">{value}</span>
        </div>
      ))}
    </div>
  )
}
