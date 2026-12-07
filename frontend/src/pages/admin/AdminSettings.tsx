import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api } from '../../api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { formatDateTime } from '@/lib/formatDate'

type Config = {
  global_daily_budget_cents: number
  account_daily_budget_cents: number
  free_account_daily_budget_cents: number | null
  global_monthly_budget_cents: number
  coach_max_chars_per_message: number
  coach_max_turns_per_session: number
  coach_auto_synthesis: boolean
  free_limits: Record<string, number>
  free_limit_defaults: Record<string, number>
  updated_at: string
}

// Order + labels for the free-tier allowances (backend quotas.QuotaKind).
const FREE_LIMIT_FIELDS: Array<{ key: string; label: string }> = [
  { key: 'jobs', label: 'Jobs added' },
  { key: 'apps', label: 'Tailored applications (CV + cover letter)' },
  { key: 'coach_sessions', label: 'Coach sessions with synthesis' },
  { key: 'cv_uploads', label: 'CV imports' },
  { key: 'coach_turns', label: 'Coach messages' },
  { key: 'mock_interviews', label: 'Mock interviews' },
]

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
  const [accountVal, setAccountVal] = useState('')
  // Blank = free accounts follow the per-account limit (null on the wire).
  const [freeVal, setFreeVal] = useState('')
  const [monthlyVal, setMonthlyVal] = useState('')
  const [maxChars, setMaxChars] = useState('4000')
  const [maxTurns, setMaxTurns] = useState('50')
  const [autoSynthesis, setAutoSynthesis] = useState(false)
  const [limits, setLimits] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api.get<Config>('/admin/settings').then((c) => {
      setConfig(c)
      setGlobalVal(centsToDisplay(c.global_daily_budget_cents))
      setAccountVal(centsToDisplay(c.account_daily_budget_cents))
      setFreeVal(c.free_account_daily_budget_cents == null ? '' : (c.free_account_daily_budget_cents / 100).toFixed(2))
      setMonthlyVal(centsToDisplay(c.global_monthly_budget_cents))
      setMaxChars(String(c.coach_max_chars_per_message))
      setMaxTurns(String(c.coach_max_turns_per_session))
      setAutoSynthesis(c.coach_auto_synthesis === true)
      setLimits(Object.fromEntries(Object.entries(c.free_limits).map(([k, v]) => [k, String(v)])))
    }).catch(() => toast.error('Failed to load settings'))
  }, [])

  const save = async () => {
    setSaving(true)
    try {
      const updated = await api.put<Config>('/admin/settings', {
        global_daily_budget_cents: displayToCents(globalVal),
        account_daily_budget_cents: displayToCents(accountVal),
        free_account_daily_budget_cents: freeVal.trim() === '' ? null : displayToCents(freeVal),
        global_monthly_budget_cents: displayToCents(monthlyVal),
        coach_max_chars_per_message: parseInt0(maxChars, 4000),
        coach_max_turns_per_session: parseInt0(maxTurns, 50),
        coach_auto_synthesis: autoSynthesis,
        free_limits: Object.fromEntries(
          FREE_LIMIT_FIELDS.map(({ key }) => [
            key,
            parseInt0(limits[key] ?? '', config?.free_limit_defaults[key] ?? 0),
          ]),
        ),
      })
      setConfig(updated)
      setLimits(Object.fromEntries(Object.entries(updated.free_limits).map(([k, v]) => [k, String(v)])))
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
            <Label htmlFor="account-budget" className="text-xs text-muted-foreground">
              Per-account daily limit (paid and comp accounts)
            </Label>
            <div className="flex items-center gap-2">
              <span className="text-sm text-muted-foreground">$</span>
              <Input
                id="account-budget"
                type="number"
                min="0"
                step="0.50"
                placeholder="0 = unlimited"
                value={accountVal}
                onChange={(e) => setAccountVal(e.target.value)}
                className="w-36"
              />
              <span className="text-xs text-muted-foreground">per day</span>
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="free-budget" className="text-xs text-muted-foreground">
              Free-account daily limit
            </Label>
            <div className="flex items-center gap-2">
              <span className="text-sm text-muted-foreground">$</span>
              <Input
                id="free-budget"
                type="number"
                min="0"
                step="0.50"
                placeholder="same as per-account"
                value={freeVal}
                onChange={(e) => setFreeVal(e.target.value)}
                className="w-36"
              />
              <span className="text-xs text-muted-foreground">per day</span>
            </div>
            <p className="text-xs text-muted-foreground">
              Blank: free accounts use the per-account limit. 0: no limit for free accounts.
            </p>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="monthly-budget" className="text-xs text-muted-foreground">
              Monthly spend line (alert only, not enforced)
            </Label>
            <div className="flex items-center gap-2">
              <span className="text-sm text-muted-foreground">$</span>
              <Input
                id="monthly-budget"
                type="number"
                min="0"
                step="10"
                placeholder="0 = none"
                value={monthlyVal}
                onChange={(e) => setMonthlyVal(e.target.value)}
                className="w-36"
              />
              <span className="text-xs text-muted-foreground">per month</span>
            </div>
            <p className="text-xs text-muted-foreground">
              Health and the nightly digest warn when the month is on track to pass it.
            </p>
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

          <div className="flex items-start justify-between gap-4">
            <div className="space-y-1">
              <Label htmlFor="auto-synthesis" className="text-xs text-foreground">
                Career coach reflects back directions on its own
              </Label>
              <p className="text-xs text-muted-foreground">
                The coach decides when it has enough and shows the directions in the
                chat, with no button. Off = the offer card and Synthesise button.
                Free users get the directions on their last coach message at the latest.
              </p>
            </div>
            <Switch
              id="auto-synthesis"
              checked={autoSynthesis}
              onCheckedChange={setAutoSynthesis}
            />
          </div>
        </div>
      </div>

      <Separator />

      <div>
        <h2 className="text-sm font-semibold text-foreground mb-1">Free-tier allowances</h2>
        <p className="text-xs text-muted-foreground mb-4">
          What each free account gets in total (not per month). Accounts marked full access aren&apos;t limited.
        </p>
        <div className="space-y-3">
          {FREE_LIMIT_FIELDS.map(({ key, label }) => (
            <div key={key} className="flex items-center justify-between gap-3">
              <Label htmlFor={`limit-${key}`} className="text-xs text-muted-foreground">
                {label}
                <span className="ml-1 text-muted-foreground/70">
                  (default {config.free_limit_defaults[key]})
                </span>
              </Label>
              <Input
                id={`limit-${key}`}
                type="number"
                min="0"
                step="1"
                value={limits[key] ?? ''}
                onChange={(e) => setLimits((prev) => ({ ...prev, [key]: e.target.value }))}
                className="w-24"
              />
            </div>
          ))}
          <p className="text-xs text-muted-foreground">
            Raising a limit applies to people who already hit it. When someone runs out during the beta, they&apos;re asked whether they&apos;d pay to keep going (answers in Feedback).
          </p>
        </div>
      </div>

      <div className="flex items-center justify-between">
        <Button onClick={save} disabled={saving}>
          {saving ? 'Saving…' : 'Save'}
        </Button>
        {config.updated_at && (
          <span className="text-xs text-muted-foreground">
            Last saved {formatDateTime(config.updated_at)}
          </span>
        )}
      </div>
    </div>
  )
}
