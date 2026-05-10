import { Fragment, useEffect, useState } from 'react'
import { api } from '../../api'
import { useToast } from '../../components/Toast'

type AdminProfile = {
  id: string
  name: string
  avatar: string
  is_admin: boolean
  subscription_status: string
  created_at: string
  llm_calls_30d: number
  llm_cost_cents_30d: number
  jobs_total: number
  last_active_at: string | null
}

type AgentRow = { agent: string; calls: number; cost_cents: number }

type ProfileMetrics = {
  llm: {
    total_calls: number
    total_input_tokens: number
    total_output_tokens: number
    total_cost_cents: number
    success_rate: number
    calls_30d: number
    cost_cents_30d: number
    by_agent: AgentRow[]
    last_call_at: string | null
  }
  jobs: {
    total: number
    applied: number
    rejected: number
    last_event_at: string | null
  }
  documents: {
    career_base_updated_at: string | null
    achievements_updated_at: string | null
    positioning_updated_at: string | null
    linkedin_updated_at: string | null
    master_cv_count: number
    master_cv_last_updated_at: string | null
  }
  personality: { kind: string; taken_at: string }[]
}

function relativeTime(iso: string | null): string {
  if (!iso) return 'Never'
  const diff = Date.now() - new Date(iso).getTime()
  const d = Math.floor(diff / 86400000)
  if (d === 0) return 'Today'
  if (d === 1) return 'Yesterday'
  if (d < 30) return `${d}d ago`
  const m = Math.floor(d / 30)
  return `${m}mo ago`
}

function fmtCost(cents: number): string {
  return cents === 0 ? '$0' : `$${(cents / 100).toFixed(2)}`
}

function DocRow({ label, iso }: { label: string; iso: string | null }) {
  return (
    <div className="flex justify-between text-xs py-0.5">
      <span className="text-neutral-500">{label}</span>
      <span className={iso ? 'text-neutral-700' : 'text-neutral-300'}>
        {iso ? new Date(iso).toLocaleDateString() : 'never'}
      </span>
    </div>
  )
}

function MetricsPanel({ profileId }: { profileId: string }) {
  const [data, setData] = useState<ProfileMetrics | null>(null)
  const [loading, setLoading] = useState(true)
  const { showToast } = useToast()

  useEffect(() => {
    api.get<ProfileMetrics>(`/admin/profiles/${profileId}/metrics`)
      .then(setData)
      .catch(() => showToast('Failed to load metrics'))
      .finally(() => setLoading(false))
  }, [profileId])

  if (loading) return <div className="text-xs text-neutral-400 py-3 px-4">Loading…</div>
  if (!data) return null

  return (
    <div className="bg-neutral-50 border-b border-neutral-100 px-4 py-4 grid grid-cols-2 gap-6 text-sm">
      {/* LLM */}
      <div>
        <div className="text-xs font-semibold text-neutral-400 uppercase tracking-wide mb-2">LLM Usage</div>
        <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs mb-3">
          <span className="text-neutral-500">All-time calls</span><span>{data.llm.total_calls}</span>
          <span className="text-neutral-500">All-time cost</span><span>{fmtCost(data.llm.total_cost_cents)}</span>
          <span className="text-neutral-500">Last 30d calls</span><span>{data.llm.calls_30d}</span>
          <span className="text-neutral-500">Last 30d cost</span><span>{fmtCost(data.llm.cost_cents_30d)}</span>
          <span className="text-neutral-500">Input tokens</span><span>{data.llm.total_input_tokens.toLocaleString()}</span>
          <span className="text-neutral-500">Output tokens</span><span>{data.llm.total_output_tokens.toLocaleString()}</span>
          <span className="text-neutral-500">Success rate</span><span>{(data.llm.success_rate * 100).toFixed(0)}%</span>
          <span className="text-neutral-500">Last call</span><span>{relativeTime(data.llm.last_call_at)}</span>
        </div>
        {data.llm.by_agent.length > 0 && (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-neutral-400">
                <th className="text-left font-normal pb-1">Agent</th>
                <th className="text-right font-normal pb-1">Calls</th>
                <th className="text-right font-normal pb-1">Cost</th>
              </tr>
            </thead>
            <tbody>
              {data.llm.by_agent.map((a) => (
                <tr key={a.agent}>
                  <td className="font-mono py-0.5">{a.agent}</td>
                  <td className="text-right py-0.5">{a.calls}</td>
                  <td className="text-right py-0.5">{fmtCost(a.cost_cents)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Right column */}
      <div className="space-y-4">
        {/* Jobs */}
        <div>
          <div className="text-xs font-semibold text-neutral-400 uppercase tracking-wide mb-2">Jobs</div>
          <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
            <span className="text-neutral-500">Total</span><span>{data.jobs.total}</span>
            <span className="text-neutral-500">Applied</span><span>{data.jobs.applied}</span>
            <span className="text-neutral-500">Rejected</span><span>{data.jobs.rejected}</span>
            <span className="text-neutral-500">Last activity</span><span>{relativeTime(data.jobs.last_event_at)}</span>
          </div>
        </div>

        {/* Documents */}
        <div>
          <div className="text-xs font-semibold text-neutral-400 uppercase tracking-wide mb-1">Documents</div>
          <DocRow label="Career base" iso={data.documents.career_base_updated_at} />
          <DocRow label="Achievements" iso={data.documents.achievements_updated_at} />
          <DocRow label="Positioning" iso={data.documents.positioning_updated_at} />
          <DocRow label="LinkedIn" iso={data.documents.linkedin_updated_at} />
          <DocRow label={`CV variants (${data.documents.master_cv_count})`} iso={data.documents.master_cv_last_updated_at} />
        </div>

        {/* Personality */}
        <div>
          <div className="text-xs font-semibold text-neutral-400 uppercase tracking-wide mb-1">Personality tests</div>
          {data.personality.length === 0
            ? <div className="text-xs text-neutral-300">None completed</div>
            : data.personality.map((t) => (
              <div key={t.kind} className="flex justify-between text-xs py-0.5">
                <span className="text-neutral-500">{t.kind}</span>
                <span>{new Date(t.taken_at).toLocaleDateString()}</span>
              </div>
            ))
          }
        </div>
      </div>
    </div>
  )
}

export default function AdminProfiles() {
  const [profiles, setProfiles] = useState<AdminProfile[]>([])
  const [loading, setLoading] = useState(true)
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const { showToast } = useToast()

  useEffect(() => {
    api.get<AdminProfile[]>('/admin/profiles').then(setProfiles).finally(() => setLoading(false))
  }, [])

  const patch = async (id: string, body: Partial<{ is_admin: boolean; subscription_status: string }>) => {
    try {
      const updated = await api.patch<AdminProfile>(`/admin/profiles/${id}`, body)
      setProfiles((prev) => prev.map((p) => (p.id === id ? { ...p, ...updated } : p)))
      showToast('Updated')
    } catch (e) {
      showToast(e instanceof Error ? e.message : 'Update failed')
    }
  }

  const toggle = (id: string) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      next.has(id) ? next.delete(id) : next.add(id)
      return next
    })
  }

  if (loading) return <div className="text-neutral-500 text-sm">Loading…</div>

  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="text-left text-xs text-neutral-500 border-b border-neutral-200">
          <th className="pb-2 font-medium w-4"></th>
          <th className="pb-2 font-medium">Profile</th>
          <th className="pb-2 font-medium">Created</th>
          <th className="pb-2 font-medium">Calls (30d)</th>
          <th className="pb-2 font-medium">Cost (30d)</th>
          <th className="pb-2 font-medium">Jobs</th>
          <th className="pb-2 font-medium">Last active</th>
          <th className="pb-2 font-medium">Subscription</th>
          <th className="pb-2 font-medium">Admin</th>
        </tr>
      </thead>
      <tbody>
        {profiles.map((p) => (
          <Fragment key={p.id}>
            <tr
              className="border-b border-neutral-100 cursor-pointer hover:bg-neutral-50"
              onClick={() => toggle(p.id)}
            >
              <td className="py-2 pr-2 text-neutral-400 text-xs">
                {expanded.has(p.id) ? '▾' : '▸'}
              </td>
              <td className="py-2">
                <span className="mr-2">{p.avatar || '👤'}</span>
                <span className="font-medium">{p.name}</span>
              </td>
              <td className="py-2 text-neutral-500">{new Date(p.created_at).toLocaleDateString()}</td>
              <td className="py-2">{p.llm_calls_30d}</td>
              <td className="py-2">{fmtCost(p.llm_cost_cents_30d)}</td>
              <td className="py-2">{p.jobs_total}</td>
              <td className="py-2 text-neutral-500">{relativeTime(p.last_active_at)}</td>
              <td className="py-2" onClick={(e) => e.stopPropagation()}>
                <select
                  value={p.subscription_status}
                  onChange={(e) => patch(p.id, { subscription_status: e.target.value })}
                  className="border border-neutral-300 rounded px-2 py-0.5 text-xs bg-white"
                >
                  <option value="active">active</option>
                  <option value="inactive">inactive</option>
                </select>
              </td>
              <td className="py-2" onClick={(e) => e.stopPropagation()}>
                <input
                  type="checkbox"
                  checked={p.is_admin}
                  onChange={(e) => patch(p.id, { is_admin: e.target.checked })}
                  className="cursor-pointer"
                />
              </td>
            </tr>
            {expanded.has(p.id) && (
              <tr>
                <td colSpan={9} className="p-0">
                  <MetricsPanel profileId={p.id} />
                </td>
              </tr>
            )}
          </Fragment>
        ))}
      </tbody>
    </table>
  )
}
