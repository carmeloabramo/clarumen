import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api } from '../../api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { formatDateTime } from '@/lib/formatDate'

type Config = {
  global_daily_budget_cents: number
  account_daily_budget_cents: number
  free_account_daily_budget_cents: number | null
  global_monthly_budget_cents: number
  paid_monthly_allowance_cents: number
  memory_review_weekly_cents: number
  coach_max_chars_per_message: number
  coach_max_turns_per_session: number
  coach_auto_synthesis: boolean
  mcp_enabled?: boolean
  mcp_daily_job_cap?: number
  free_limits: Record<string, number>
  free_limit_defaults: Record<string, number>
  updated_at: string
}

// Order + labels for the free-tier allowances (backend quotas.QuotaKind).
const FREE_LIMIT_FIELDS: Array<{ key: string; label: string }> = [
  { key: 'jobs', label: 'Jobs added' },
  { key: 'apps', label: 'Tailored applications' },
  { key: 'coach_sessions', label: 'Coach sessions with synthesis' },
  { key: 'coach_turns', label: 'Coach messages' },
  { key: 'cv_uploads', label: 'CV imports' },
  { key: 'mock_interviews', label: 'Mock interviews' },
]

/** Everything the page edits, as the strings the inputs hold. */
type Form = {
  global: string
  account: string
  free: string
  monthly: string
  allowance: string
  memoryReview: string
  maxChars: string
  maxTurns: string
  autoSynthesis: boolean
  mcpEnabled: boolean
  mcpDailyJobCap: string
  limits: Record<string, string>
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

function formFrom(c: Config): Form {
  return {
    global: centsToDisplay(c.global_daily_budget_cents),
    account: centsToDisplay(c.account_daily_budget_cents),
    // A NULL free cap (pre-0283 "follow the paid limit") shows as blank; saving
    // sends a number, so it no longer follows a cleared paid limit to "none".
    free: centsToDisplay(c.free_account_daily_budget_cents ?? 0),
    monthly: centsToDisplay(c.global_monthly_budget_cents),
    allowance: centsToDisplay(c.paid_monthly_allowance_cents ?? 0),
    memoryReview: centsToDisplay(c.memory_review_weekly_cents ?? 0),
    maxChars: String(c.coach_max_chars_per_message),
    maxTurns: String(c.coach_max_turns_per_session),
    autoSynthesis: c.coach_auto_synthesis === true,
    mcpEnabled: c.mcp_enabled === true,
    mcpDailyJobCap: String(c.mcp_daily_job_cap ?? 15),
    limits: Object.fromEntries(Object.entries(c.free_limits).map(([k, v]) => [k, String(v)])),
  }
}

/**
 * One settings group: on desktop the name and what it controls sit in a left
 * column and the fields fill the right; on small screens they stack.
 */
function Section({ title, description, children }: { title: string; description: ReactNode; children: ReactNode }) {
  return (
    <section className="grid gap-6 border-t border-border py-8 first:border-t-0 first:pt-0 lg:grid-cols-[minmax(14rem,20rem)_minmax(0,1fr)] lg:gap-16">
      <div className="space-y-1.5">
        <h2 className="text-base font-semibold text-foreground">{title}</h2>
        <p className="text-sm text-muted-foreground max-w-[42ch]">{description}</p>
      </div>
      <div className="space-y-6">{children}</div>
    </section>
  )
}

/** A money input with its unit, label and an optional note underneath. */
function MoneyField({
  id, label, unit, value, onChange, placeholder, step = '0.50', note,
}: {
  id: string
  label: string
  unit: string
  value: string
  onChange: (v: string) => void
  placeholder: string
  step?: string
  note?: ReactNode
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id} className="text-sm text-foreground">{label}</Label>
      <div className="flex items-center gap-2">
        <span className="text-sm text-muted-foreground" aria-hidden>$</span>
        <Input
          id={id}
          type="number"
          min="0"
          step={step}
          inputMode="decimal"
          placeholder={placeholder}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="w-40 tabular-nums"
        />
        <span className="text-sm text-muted-foreground">{unit}</span>
      </div>
      {note && <p className="text-xs text-muted-foreground">{note}</p>}
    </div>
  )
}

export default function AdminSettings() {
  const [config, setConfig] = useState<Config | null>(null)
  const [form, setForm] = useState<Form | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api.get<Config>('/admin/settings').then((c) => {
      setConfig(c)
      setForm(formFrom(c))
    }).catch(() => toast.error('Settings could not be loaded. Reload the page to try again.'))
  }, [])

  const saved = useMemo(() => (config ? formFrom(config) : null), [config])
  const dirty = !!form && !!saved && JSON.stringify(form) !== JSON.stringify(saved)
  const set = <K extends keyof Form>(key: K, value: Form[K]) =>
    setForm((f) => (f ? { ...f, [key]: value } : f))

  const save = async () => {
    if (!form || !config) return
    setSaving(true)
    try {
      const updated = await api.put<Config>('/admin/settings', {
        global_daily_budget_cents: displayToCents(form.global),
        account_daily_budget_cents: displayToCents(form.account),
        free_account_daily_budget_cents: displayToCents(form.free),
        global_monthly_budget_cents: displayToCents(form.monthly),
        paid_monthly_allowance_cents: displayToCents(form.allowance),
        memory_review_weekly_cents: displayToCents(form.memoryReview),
        coach_max_chars_per_message: parseInt0(form.maxChars, 4000),
        coach_max_turns_per_session: parseInt0(form.maxTurns, 50),
        coach_auto_synthesis: form.autoSynthesis,
        mcp_enabled: form.mcpEnabled,
        mcp_daily_job_cap: parseInt0(form.mcpDailyJobCap, 15),
        free_limits: Object.fromEntries(
          FREE_LIMIT_FIELDS.map(({ key }) => [
            key,
            parseInt0(form.limits[key] ?? '', config.free_limit_defaults[key] ?? 0),
          ]),
        ),
      })
      setConfig(updated)
      setForm(formFrom(updated))
      toast.success('Settings saved')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Settings were not saved. Try again.')
    } finally {
      setSaving(false)
    }
  }

  if (!config || !form) {
    return (
      <div className="space-y-8">
        {[0, 1, 2].map((i) => (
          <div key={i} className="grid gap-6 lg:grid-cols-[minmax(14rem,20rem)_minmax(0,1fr)] lg:gap-16">
            <Skeleton className="h-12 w-48" />
            <Skeleton className="h-32 w-full" />
          </div>
        ))}
      </div>
    )
  }

  return (
    <div>
      <Section
        title="Free accounts"
        description="What each free account gets in total, not per month, plus a daily cap on its AI spend. Raising an allowance also helps people who already reached it."
      >
        <MoneyField
          id="free-budget"
          label="Daily AI limit"
          unit="per account per day"
          value={form.free}
          onChange={(v) => set('free', v)}
          placeholder="No limit"
          note="An abuse guard: the allowances above already bound what a free account costs, but a few small AI calls are not counted by them. Suggested $1. Blank or 0 means no limit."
        />
        <div className="grid gap-x-10 gap-y-4 sm:grid-cols-2 2xl:grid-cols-3">
          {FREE_LIMIT_FIELDS.map(({ key, label }) => {
            const def = config.free_limit_defaults[key]
            const changed = form.limits[key] !== undefined && Number(form.limits[key]) !== def
            return (
              <div key={key} className="flex items-center justify-between gap-4 border-b border-border/60 pb-3">
                <div>
                  <Label htmlFor={`limit-${key}`} className="text-sm text-foreground">{label}</Label>
                  <p className={`text-xs ${changed ? 'text-attention' : 'text-muted-foreground'}`}>
                    {changed ? `Changed from the default of ${def}` : `Default ${def}`}
                  </p>
                </div>
                <Input
                  id={`limit-${key}`}
                  type="number"
                  min="0"
                  step="1"
                  value={form.limits[key] ?? ''}
                  onChange={(e) => set('limits', { ...form.limits, [key]: e.target.value })}
                  className="w-24 text-right tabular-nums"
                />
              </div>
            )
          })}
        </div>
        <p className="text-xs text-muted-foreground">
          When someone runs out during the beta, they&apos;re asked whether they&apos;d pay to keep going.
          Their answers are in Feedback.
        </p>
      </Section>

      <Section
        title="Paid and comp accounts"
        description="Pro subscribers and comp accounts have no actions to count down. What bounds their cost is a monthly AI allowance, counted in 30-day periods from when the subscription started (comp accounts: from account creation)."
      >
        <div className="grid gap-x-10 gap-y-6 sm:grid-cols-2">
          <MoneyField
            id="paid-allowance"
            label="Monthly AI allowance"
            unit="per account per 30 days"
            step="1"
            value={form.allowance}
            onChange={(v) => set('allowance', v)}
            placeholder="Off"
            note="Suggested $15. From 80% the person sees a notice on Today with the renewal date; at 100% AI features pause until it renews. Blank or 0 turns it off."
          />
          <MoneyField
            id="account-budget"
            label="Daily AI limit (optional)"
            unit="per account per day"
            value={form.account}
            onChange={(v) => set('account', v)}
            placeholder="None"
            note="Not needed once the allowance is on: it would stop someone using a big part of their month in one day. Blank or 0 means none."
          />
        </div>
      </Section>

      <Section
        title="Safety net"
        description="Limits on everyone's spend combined, whatever each account's own limit is. They catch a bug or a flood of signups, not one heavy user."
      >
        <div className="grid gap-x-10 gap-y-6 sm:grid-cols-2">
          <MoneyField
            id="global-budget"
            label="All accounts together"
            unit="per day"
            value={form.global}
            onChange={(v) => set('global', v)}
            placeholder="No limit"
            note="At this total, AI features pause for everyone until total spend over the last 24 hours drops below it."
          />
          <MoneyField
            id="monthly-budget"
            label="Monthly spend line"
            unit="per month"
            step="10"
            value={form.monthly}
            onChange={(v) => set('monthly', v)}
            placeholder="None"
            note="Not enforced. Health and the nightly digest warn when the month is on track to pass it."
          />
        </div>
        <p className="text-xs text-muted-foreground">Limit changes apply within a minute.</p>
      </Section>

      <Section
        title="Coach"
        description="Guardrails for every coach conversation, and whether the coach reflects back directions without a click."
      >
        <div className="grid gap-x-10 gap-y-6 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="max-chars" className="text-sm text-foreground">Longest message a person can send</Label>
            <div className="flex items-center gap-2">
              <Input
                id="max-chars"
                type="number"
                min="200"
                max="20000"
                step="100"
                value={form.maxChars}
                onChange={(e) => set('maxChars', e.target.value)}
                className="w-32 tabular-nums"
              />
              <span className="text-sm text-muted-foreground">characters</span>
            </div>
            <p className="text-xs text-muted-foreground">Default 4000.</p>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="max-turns" className="text-sm text-foreground">Longest conversation</Label>
            <div className="flex items-center gap-2">
              <Input
                id="max-turns"
                type="number"
                min="5"
                max="500"
                step="5"
                value={form.maxTurns}
                onChange={(e) => set('maxTurns', e.target.value)}
                className="w-32 tabular-nums"
              />
              <span className="text-sm text-muted-foreground">turns</span>
            </div>
            <p className="text-xs text-muted-foreground">Default 50. A turn is one message and its reply.</p>
          </div>
        </div>

        <div className="flex items-start justify-between gap-6 rounded-md border border-border p-4">
          <div className="space-y-1">
            <Label htmlFor="auto-synthesis" className="text-sm text-foreground">
              Coach reflects back directions on its own
            </Label>
            <p className="text-sm text-muted-foreground max-w-[60ch]">
              The coach decides when it has heard enough and shows the directions in the chat.
              Off keeps the offer card and the Synthesise button. Free accounts get the
              directions on their last message at the latest.
            </p>
          </div>
          <Switch
            id="auto-synthesis"
            checked={form.autoSynthesis}
            onCheckedChange={(v) => set('autoSynthesis', v)}
          />
        </div>

        <div className="grid gap-x-10 gap-y-6 sm:grid-cols-2">
          <MoneyField
            id="memory-review"
            label="Weekly memory review"
            unit="per week, all accounts"
            step="1"
            value={form.memoryReview}
            onChange={(v) => set('memoryReview', v)}
            placeholder="Off"
            note="Once a week per active account, the coach removes or corrects notes that are out of date, contradict each other or repeat. It never adds notes or changes pinned ones. Suggested $10. Blank or 0 turns it off."
          />
        </div>
      </Section>

      <Section
        title="Connected AI (MCP)"
        description="Lets chosen accounts connect Claude, ChatGPT or their own agents to their Clarumen data. Who gets it is the MCP checkbox in Users."
      >
        <div className="flex items-start justify-between gap-6 rounded-md border border-border p-4">
          <div className="space-y-1">
            <Label htmlFor="mcp-enabled" className="text-sm text-foreground">
              MCP connections on
            </Label>
            <p className="text-sm text-muted-foreground max-w-[60ch]">
              Off stops every MCP connection at once, for every account, whatever their
              checkbox says. Use it as the emergency stop.
            </p>
          </div>
          <Switch
            id="mcp-enabled"
            checked={form.mcpEnabled}
            onCheckedChange={(v) => set('mcpEnabled', v)}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="mcp-daily-job-cap" className="text-sm text-foreground">
            Jobs an outside AI may add per day
          </Label>
          <div className="flex items-center gap-2">
            <Input
              id="mcp-daily-job-cap"
              type="number"
              min="0"
              max="500"
              step="1"
              inputMode="numeric"
              value={form.mcpDailyJobCap}
              onChange={(e) => set('mcpDailyJobCap', e.target.value)}
              className="w-40 tabular-nums"
            />
            <span className="text-sm text-muted-foreground">per user, per day (UTC)</span>
          </div>
          <p className="text-xs text-muted-foreground">
            Stops a runaway routine from using up someone&apos;s job allowance in one go. Jobs added
            in the app itself are not counted. 0 stops adding jobs over MCP.
          </p>
        </div>
      </Section>

      {/* Sticky save bar: always reachable on a long page, and says when there
          is something to save instead of leaving that to memory. */}
      <div className="sticky bottom-0 mt-2 border-t border-border bg-background/95 py-4 backdrop-blur supports-[backdrop-filter]:bg-background/80">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm" aria-live="polite">
            {dirty
              ? <span className="font-medium text-foreground">Unsaved changes</span>
              : <span className="text-muted-foreground">Last saved {formatDateTime(config.updated_at)}</span>}
          </p>
          <div className="flex gap-2">
            <Button variant="ghost" disabled={!dirty || saving} onClick={() => setForm(formFrom(config))}>
              Discard
            </Button>
            <Button onClick={save} disabled={!dirty || saving}>
              {saving ? 'Saving changes' : 'Save changes'}
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}
