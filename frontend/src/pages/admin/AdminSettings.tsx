import { useEffect, useState } from 'react'
import { api } from '../../api'
import { useToast } from '../../components/Toast'

type Config = {
  global_daily_budget_cents: number
  profile_daily_budget_cents: number
  updated_at: string
}

function centsToDisplay(cents: number): string {
  return cents === 0 ? '' : (cents / 100).toFixed(2)
}

function displayToCents(val: string): number {
  const n = parseFloat(val)
  return isNaN(n) || n < 0 ? 0 : Math.round(n * 100)
}

export default function AdminSettings() {
  const [config, setConfig] = useState<Config | null>(null)
  const [globalVal, setGlobalVal] = useState('')
  const [profileVal, setProfileVal] = useState('')
  const [saving, setSaving] = useState(false)
  const { showToast } = useToast()

  useEffect(() => {
    api.get<Config>('/admin/settings').then((c) => {
      setConfig(c)
      setGlobalVal(centsToDisplay(c.global_daily_budget_cents))
      setProfileVal(centsToDisplay(c.profile_daily_budget_cents))
    }).catch(() => showToast('Failed to load settings'))
  }, [])

  const save = async () => {
    setSaving(true)
    try {
      const updated = await api.put<Config>('/admin/settings', {
        global_daily_budget_cents: displayToCents(globalVal),
        profile_daily_budget_cents: displayToCents(profileVal),
      })
      setConfig(updated)
      showToast('Settings saved')
    } catch (e) {
      showToast(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  if (!config) return <div className="text-neutral-500 text-sm">Loading…</div>

  return (
    <div className="max-w-sm space-y-6">
      <div>
        <h2 className="text-sm font-semibold text-neutral-700 mb-4">LLM Budget</h2>
        <div className="space-y-4">
          <div>
            <label className="block text-xs text-neutral-500 mb-1">
              Global daily limit (all users combined)
            </label>
            <div className="flex items-center gap-2">
              <span className="text-sm text-neutral-400">$</span>
              <input
                type="number"
                min="0"
                step="0.50"
                placeholder="0 = unlimited"
                value={globalVal}
                onChange={(e) => setGlobalVal(e.target.value)}
                className="border border-neutral-300 rounded px-3 py-1.5 text-sm w-36 focus:outline-none focus:ring-1 focus:ring-brand-500"
              />
              <span className="text-xs text-neutral-400">per day</span>
            </div>
          </div>

          <div>
            <label className="block text-xs text-neutral-500 mb-1">
              Per-profile daily limit
            </label>
            <div className="flex items-center gap-2">
              <span className="text-sm text-neutral-400">$</span>
              <input
                type="number"
                min="0"
                step="0.50"
                placeholder="0 = unlimited"
                value={profileVal}
                onChange={(e) => setProfileVal(e.target.value)}
                className="border border-neutral-300 rounded px-3 py-1.5 text-sm w-36 focus:outline-none focus:ring-1 focus:ring-brand-500"
              />
              <span className="text-xs text-neutral-400">per day</span>
            </div>
          </div>

          <p className="text-xs text-neutral-400">
            0 means no limit. Changes take effect within 60 seconds.
          </p>
        </div>
      </div>

      <div className="flex items-center justify-between">
        <button
          onClick={save}
          disabled={saving}
          className="px-4 py-1.5 bg-brand-700 text-white text-sm rounded hover:bg-brand-800 disabled:opacity-50 transition-colors"
        >
          {saving ? 'Saving…' : 'Save'}
        </button>
        {config.updated_at && (
          <span className="text-xs text-neutral-400">
            Last saved {new Date(config.updated_at).toLocaleString()}
          </span>
        )}
      </div>
    </div>
  )
}
