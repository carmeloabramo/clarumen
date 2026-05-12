import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api } from '../../api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'

type Config = {
  global_daily_budget_cents: number
  profile_daily_budget_cents: number
  coach_max_chars_per_message: number
  coach_max_turns_per_session: number
  updated_at: string
}

function centsToDisplay(cents: number): string {
  return cents === 0 ? '' : (cents / 100).toFixed(2)
}

function displayToCents(val: string): number {
  const n = parseFloat(val)
  return isNaN(n) || n < 0 ? 0 : Math.round(n * 100)
}

function parseInt0(val: string, fallback: number): number {
  const n = parseInt(val, 10)
  return isNaN(n) || n < 0 ? fallback : n
}

export default function AdminSettings() {
  const [config, setConfig] = useState<Config | null>(null)
  const [globalVal, setGlobalVal] = useState('')
  const [profileVal, setProfileVal] = useState('')
  const [maxChars, setMaxChars] = useState('4000')
  const [maxTurns, setMaxTurns] = useState('50')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api.get<Config>('/admin/settings').then((c) => {
      setConfig(c)
      setGlobalVal(centsToDisplay(c.global_daily_budget_cents))
      setProfileVal(centsToDisplay(c.profile_daily_budget_cents))
      setMaxChars(String(c.coach_max_chars_per_message))
      setMaxTurns(String(c.coach_max_turns_per_session))
    }).catch(() => toast.error('Failed to load settings'))
  }, [])

  const save = async () => {
    setSaving(true)
    try {
      const updated = await api.put<Config>('/admin/settings', {
        global_daily_budget_cents: displayToCents(globalVal),
        profile_daily_budget_cents: displayToCents(profileVal),
        coach_max_chars_per_message: parseInt0(maxChars, 4000),
        coach_max_turns_per_session: parseInt0(maxTurns, 50),
      })
      setConfig(updated)
      toast.success('Settings saved')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  if (!config) {
    return (
      <div className="max-w-sm space-y-4">
        <Skeleton className="h-6 w-32" />
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
      </div>
    )
  }

  return (
    <div className="max-w-sm space-y-6">
      <div>
        <h2 className="text-sm font-semibold text-foreground mb-4">LLM Budget</h2>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="global-budget" className="text-xs text-muted-foreground">
              Global daily limit (all users combined)
            </Label>
            <div className="flex items-center gap-2">
              <span className="text-sm text-muted-foreground">$</span>
              <Input
                id="global-budget"
                type="number"
                min="0"
                step="0.50"
                placeholder="0 = unlimited"
                value={globalVal}
                onChange={(e) => setGlobalVal(e.target.value)}
                className="w-36"
              />
              <span className="text-xs text-muted-foreground">per day</span>
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="profile-budget" className="text-xs text-muted-foreground">
              Per-profile daily limit
            </Label>
            <div className="flex items-center gap-2">
              <span className="text-sm text-muted-foreground">$</span>
              <Input
                id="profile-budget"
                type="number"
                min="0"
                step="0.50"
                placeholder="0 = unlimited"
                value={profileVal}
                onChange={(e) => setProfileVal(e.target.value)}
                className="w-36"
              />
              <span className="text-xs text-muted-foreground">per day</span>
            </div>
          </div>

          <p className="text-xs text-muted-foreground">
            0 means no limit. Changes take effect within 60 seconds.
          </p>
        </div>
      </div>

      <Separator />

      <div>
        <h2 className="text-sm font-semibold text-foreground mb-4">Coach guardrails</h2>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="max-chars" className="text-xs text-muted-foreground">
              Max characters per coach message
            </Label>
            <Input
              id="max-chars"
              type="number"
              min="200"
              max="20000"
              step="100"
              value={maxChars}
              onChange={(e) => setMaxChars(e.target.value)}
              className="w-36"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="max-turns" className="text-xs text-muted-foreground">
              Max turns per coach session
            </Label>
            <Input
              id="max-turns"
              type="number"
              min="5"
              max="500"
              step="5"
              value={maxTurns}
              onChange={(e) => setMaxTurns(e.target.value)}
              className="w-36"
            />
          </div>

          <p className="text-xs text-muted-foreground">
            Defaults 4000 / 50. Each "turn" = one user message + assistant reply.
          </p>
        </div>
      </div>

      <div className="flex items-center justify-between">
        <Button onClick={save} disabled={saving}>
          {saving ? 'Saving…' : 'Save'}
        </Button>
        {config.updated_at && (
          <span className="text-xs text-muted-foreground">
            Last saved {new Date(config.updated_at).toLocaleString()}
          </span>
        )}
      </div>
    </div>
  )
}
