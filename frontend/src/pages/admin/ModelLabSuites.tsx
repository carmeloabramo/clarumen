import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { Check, ChevronDown, ChevronRight, Eye, EyeOff, Play, Plus, RotateCw, Trash2, Trophy, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ModelPicker } from '@/components/admin/ModelPicker'
import { errorText, seconds, usd, type ModelInfo, type Status } from './modelLabShared'
import { formatDateTime } from '@/lib/formatDate'

type SuiteCase = {
  id: string
  kind: string
  title: string
  stress: string
  persona: string | null
  job: string | null
  checks: string[]
}

type SizeClass = 'small' | 'medium' | 'large'
const CLASSES: SizeClass[] = ['small', 'medium', 'large']

type Lane = { label: string; small: string; medium: string; large: string }

type Suite = {
  classes?: Record<string, SizeClass>
  presets?: Lane[]
  max_lanes?: number
  personas: { id: string; label: string; stress: string }[]
  jobs: { id: string; label: string; stress: string }[]
  cases: SuiteCase[]
}

type CheckResult = { label: string; type: string; ok: boolean; detail: string }

type CaseResult = {
  model: string
  output: string | null
  error: string | null
  latency_ms: number | null
  prompt_tokens: number | null
  completion_tokens: number | null
  cost_usd: number | null
  checks: CheckResult[]
  model_id?: string | null
  size_class?: SizeClass | null
  stop_reason?: string | null
}

type ClassStats = { calls: number; cost_usd: number; avg_cost_usd: number | null; avg_latency_ms: number | null }

type ModelSummary = {
  model: string
  cost_usd: number
  avg_latency_ms: number | null
  max_latency_ms: number | null
  checks_passed: number
  checks_total: number
  cases_all_passed: number
  errors: number
  preferred: number
  per_class?: Partial<Record<SizeClass, ClassStats>>
}

type BatchSummary = {
  id: string
  models: string[]
  status: 'running' | 'done' | 'interrupted'
  created_at: string
  finished_at: string | null
  cases_total: number
  cases_done: number
  preferred_total: number
  per_model: ModelSummary[]
  lanes?: Lane[] | null
  class_overrides?: Record<string, SizeClass> | null
}

type BatchCase = {
  run_id: string
  case_id: string
  prompt_kind: string | null
  title: string | null
  stress: string | null
  system_prompt: string
  user_input: string
  results: CaseResult[]
  preferred_model: string | null
}

type BatchDetail = BatchSummary & { cases: BatchCase[] }

const ALL = '__all__'
const POLL_MS = 3000

const XL_COLS: Record<number, string> = {
  1: 'xl:grid-cols-1',
  2: 'xl:grid-cols-2',
  3: 'xl:grid-cols-3',
  4: 'xl:grid-cols-4',
  5: 'xl:grid-cols-5',
}
function gridCols(n: number): string {
  return `grid gap-4 md:grid-cols-2 ${XL_COLS[Math.min(Math.max(n, 1), 5)]}`
}

/** Short display name for an OpenRouter id: `openai/gpt-5-mini` -> `gpt-5-mini`. */
function short(model: string): string {
  return model.split('/').pop() ?? model
}

/** Stable per-case shuffle so blind columns don't always put model 1 first. */
function blindOrder<T>(items: T[], seed: string): T[] {
  let h = 0
  for (const ch of seed) h = (h * 31 + ch.charCodeAt(0)) | 0
  const out = [...items]
  for (let i = out.length - 1; i > 0; i--) {
    h = (h * 1103515245 + 12345) | 0
    const j = Math.abs(h) % (i + 1)
    ;[out[i], out[j]] = [out[j], out[i]]
  }
  return out
}

function passCount(r: CaseResult): [number, number] {
  return [r.checks.filter((c) => c.ok).length, r.checks.length]
}

/**
 * Admin → Model lab → Test suites. Runs the built-in made-up cases
 * (backend/app/model_lab_fixtures) through up to three models as one batch,
 * then shows, per case, the automatic checks and all three answers side by
 * side so the admin can pick the best one. Blind mode hides which model wrote
 * which answer until a pick is made.
 */
export default function ModelLabSuites({
  status,
  models,
  catalog,
  children,
}: {
  status: Status
  models: string[]
  catalog: ModelInfo[]
  children: React.ReactNode
}) {
  const [suite, setSuite] = useState<Suite | null>(null)
  const [suiteError, setSuiteError] = useState<string | null>(null)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [temperature, setTemperature] = useState('')
  const [starting, setStarting] = useState(false)
  const [batches, setBatches] = useState<BatchSummary[]>([])
  const [batch, setBatch] = useState<BatchDetail | null>(null)
  const [mode, setMode] = useState<'models' | 'makers'>('models')
  const [lanes, setLanes] = useState<Lane[]>([])
  const [overrides, setOverrides] = useState<Record<string, SizeClass>>({})

  useEffect(() => {
    api.get<Suite>('/admin/model-lab/suites')
      .then((s) => {
        setSuite(s)
        setLanes((s.presets ?? []).slice(0, 3).map((p) => ({ ...p })))
        setSelected(new Set(s.cases.map((c) => c.id)))
      })
      .catch((e) => setSuiteError(errorText(e, 'Could not load the test suites')))
    api.get<BatchSummary[]>('/admin/model-lab/batches').then(setBatches).catch(() => setBatches([]))
  }, [])

  const openBatch = useCallback(async (id: string) => {
    try {
      const d = await api.get<BatchDetail>(`/admin/model-lab/batches/${id}`)
      setBatch(d)
      setBatches((prev) => prev.map((b) => (b.id === d.id ? d : b)))
    } catch (e) {
      toast.error(errorText(e, 'Could not load the batch'))
    }
  }, [])

  // Poll the open batch while it runs.
  useEffect(() => {
    if (!batch || batch.status !== 'running') return
    const t = window.setTimeout(() => void openBatch(batch.id), POLL_MS)
    return () => window.clearTimeout(t)
  }, [batch, openBatch])

  const byKind = useMemo(() => {
    const m = new Map<string, SuiteCase[]>()
    for (const c of suite?.cases ?? []) m.set(c.kind, [...(m.get(c.kind) ?? []), c])
    return [...m.entries()]
  }, [suite])

  const toggle = (ids: string[], on: boolean) =>
    setSelected((prev) => {
      const next = new Set(prev)
      for (const id of ids) {
        if (on) next.add(id)
        else next.delete(id)
      }
      return next
    })

  const maxLanes = suite?.max_lanes ?? 5
  const classOf = (kind: string): SizeClass => overrides[kind] ?? suite?.classes?.[kind] ?? 'medium'
  const updateLane = (i: number, patch: Partial<Lane>) =>
    setLanes((prev) => prev.map((l, j) => (j === i ? { ...l, ...patch } : l)))

  const startMakers = async () => {
    if (!lanes.length) {
      toast.error('Add at least one maker')
      return
    }
    const labels = lanes.map((l) => l.label.trim())
    if (labels.some((l) => !l) || new Set(labels).size !== labels.length) {
      toast.error('Every maker needs a distinct label')
      return
    }
    if (lanes.some((l) => !l.small.trim() || !l.medium.trim() || !l.large.trim())) {
      toast.error('Pick a small, medium and large model for every maker')
      return
    }
    if (!selected.size) {
      toast.error('Pick at least one case')
      return
    }
    const classOverrides: Record<string, SizeClass> = {}
    for (const [k, v] of Object.entries(overrides)) {
      if (v !== suite?.classes?.[k]) classOverrides[k] = v
    }
    setStarting(true)
    try {
      const t = parseFloat(temperature)
      const b = await api.post<BatchSummary>('/admin/model-lab/batches', {
        lanes: lanes.map((l, i) => ({
          label: labels[i],
          small: l.small.trim(),
          medium: l.medium.trim(),
          large: l.large.trim(),
        })),
        class_overrides: classOverrides,
        case_ids: [...selected],
        temperature: isNaN(t) ? null : t,
      })
      setBatches((prev) => [b, ...prev])
      setBatch({ ...b, cases: [] })
      toast.success(`Running ${b.cases_total} cases on ${lanes.length} makers`)
    } catch (e) {
      toast.error(errorText(e, 'Could not start the batch'))
    } finally {
      setStarting(false)
    }
  }

  const start = async () => {
    if (mode === 'makers') return startMakers()
    const picked = models.map((m) => m.trim()).filter(Boolean)
    if (!picked.length) {
      toast.error('Pick at least one model')
      return
    }
    if (!selected.size) {
      toast.error('Pick at least one case')
      return
    }
    setStarting(true)
    try {
      const t = parseFloat(temperature)
      const b = await api.post<BatchSummary>('/admin/model-lab/batches', {
        models: picked,
        case_ids: [...selected],
        temperature: isNaN(t) ? null : t,
      })
      setBatches((prev) => [b, ...prev])
      setBatch({ ...b, cases: [] })
      toast.success(`Running ${b.cases_total} cases on ${picked.length} models`)
    } catch (e) {
      toast.error(errorText(e, 'Could not start the batch'))
    } finally {
      setStarting(false)
    }
  }

  const remove = async (id: string) => {
    try {
      await api.delete(`/admin/model-lab/batches/${id}`)
      setBatches((prev) => prev.filter((b) => b.id !== id))
      if (batch?.id === id) setBatch(null)
    } catch (e) {
      toast.error(errorText(e, 'Delete failed'))
    }
  }

  const resume = async (id: string) => {
    try {
      await api.post(`/admin/model-lab/batches/${id}/resume`)
      await openBatch(id)
    } catch (e) {
      toast.error(errorText(e, 'Could not resume'))
    }
  }

  const pick = async (c: BatchCase, model: string | null) => {
    if (!batch) return
    try {
      await api.put(`/admin/model-lab/batches/${batch.id}/cases/${c.run_id}/preferred`, { model })
      await openBatch(batch.id)
    } catch (e) {
      toast.error(errorText(e, 'Could not save the pick'))
    }
  }

  if (suiteError) return <p className="text-sm text-destructive">{suiteError}</p>
  if (!suite) return <Skeleton className="h-64 w-full" />

  return (
    <div className="space-y-6">
      <Tabs value={mode} onValueChange={(v) => setMode(v as 'models' | 'makers')}>
        <TabsList>
          <TabsTrigger value="models">Compare models</TabsTrigger>
          <TabsTrigger value="makers">Compare makers</TabsTrigger>
        </TabsList>
      </Tabs>

      {mode === 'models' ? children : (
        <MakerLanes lanes={lanes} presets={suite.presets ?? []} max={maxLanes} catalog={catalog}
          onUpdate={updateLane}
          onAdd={() => setLanes((prev) => {
            const p = (suite.presets ?? []).find((x) => !prev.some((l) => l.label === x.label))
            return [...prev, p ? { ...p } : { label: `Maker ${prev.length + 1}`, small: '', medium: '', large: '' }]
          })}
          onRemove={(i) => setLanes((prev) => prev.filter((_, j) => j !== i))} />
      )}

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-foreground">
            Cases <span className="font-normal text-muted-foreground">({selected.size} of {suite.cases.length} selected)</span>
          </h2>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={() => toggle(suite.cases.map((c) => c.id), true)}>
              Select all
            </Button>
            <Button variant="outline" size="sm" onClick={() => setSelected(new Set())}>
              Clear
            </Button>
          </div>
        </div>
        <p className="text-xs text-muted-foreground">
          Made-up people and job ads, each case aimed at a known weak spot. Every case is sent the way the app sends it: the prompt from Admin → Prompts as it is now, plus the fake person&apos;s profile. A full run is about 35 calls per model; the real cost shows per case and in the totals.
        </p>
        <div className="grid gap-3 md:grid-cols-2">
          {byKind.map(([kind, cases]) => {
            const ids = cases.map((c) => c.id)
            const on = ids.filter((id) => selected.has(id)).length
            return (
              <div key={kind} className="rounded-md border border-border p-3 space-y-2">
                <label className="flex items-center gap-2 text-sm font-medium text-foreground">
                  <Checkbox
                    checked={on === ids.length ? true : on ? 'indeterminate' : false}
                    onCheckedChange={(v) => toggle(ids, v === true)}
                  />
                  <span className="font-mono text-xs">{kind}</span>
                  <span className="text-xs text-muted-foreground">({ids.length})</span>
                </label>
                {mode === 'makers' && (
                  <div className="flex items-center gap-2 pl-6">
                    <span className="text-xs text-muted-foreground">Class</span>
                    <Select value={classOf(kind)} onValueChange={(v) => setOverrides((prev) => ({ ...prev, [kind]: v as SizeClass }))}>
                      <SelectTrigger className="h-7 w-28 text-xs" aria-label={`Class for ${kind}`}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {CLASSES.map((k) => <SelectItem key={k} value={k}>{k}</SelectItem>)}
                      </SelectContent>
                    </Select>
                    {suite.classes?.[kind] && classOf(kind) !== suite.classes[kind] && (
                      <span className="text-xs text-muted-foreground">(default {suite.classes[kind]})</span>
                    )}
                  </div>
                )}
                <ul className="space-y-1.5 pl-6">
                  {cases.map((c) => (
                    <li key={c.id}>
                      <label className="flex items-start gap-2 text-xs">
                        <Checkbox
                          className="mt-0.5"
                          checked={selected.has(c.id)}
                          onCheckedChange={(v) => toggle([c.id], v === true)}
                        />
                        <span>
                          {mode === 'makers' && (
                            <Badge variant="outline" className="mr-1.5 px-1.5 py-0 text-[10px] font-normal">{classOf(kind)}</Badge>
                          )}
                          <span className="text-foreground">{c.title}</span>
                          <span className="block text-muted-foreground">{c.stress}</span>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
              </div>
            )
          })}
        </div>
      </div>

      <div className="flex flex-wrap items-end gap-4">
        <div className="space-y-1.5">
          <Label htmlFor="suite-temperature" className="text-xs text-muted-foreground">Temperature</Label>
          <Input id="suite-temperature" type="number" min="0" max="2" step="0.1" placeholder="default"
            value={temperature} onChange={(e) => setTemperature(e.target.value)} className="w-28" />
        </div>
        <Button onClick={() => void start()} disabled={starting || !status.configured || !selected.size || (mode === 'makers' && !lanes.length)}>
          <Play className="h-4 w-4 mr-2" />
          {starting ? 'Starting…' : `Run ${selected.size} cases`}
        </Button>
      </div>

      <Separator />

      <div>
        <h2 className="text-sm font-semibold text-foreground mb-3">Batches</h2>
        {batches.length === 0 ? (
          <p className="text-sm text-muted-foreground">No batches yet.</p>
        ) : (
          <ul className="divide-y divide-border rounded-md border border-border">
            {batches.map((b) => (
              <li key={b.id} className={`flex items-center justify-between gap-3 px-3 py-2 ${batch?.id === b.id ? 'bg-muted/40' : ''}`}>
                <button type="button" onClick={() => void openBatch(b.id)} className="min-w-0 text-left">
                  <div className="text-sm text-foreground truncate">
                    {b.models.map(short).join(' · ')}
                  </div>
                  <div className="text-xs text-muted-foreground tabular-nums">
                    {formatDateTime(b.created_at)} · {b.cases_done}/{b.cases_total} cases ·{' '}
                    {b.status === 'done' ? 'done' : b.status === 'running' ? 'running' : 'interrupted'} · total{' '}
                    {usd(b.per_model.reduce((s, m) => s + m.cost_usd, 0))}
                  </div>
                </button>
                <Button variant="ghost" size="sm" aria-label="Delete batch" onClick={() => void remove(b.id)}>
                  <Trash2 className="h-4 w-4" />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {batch && <BatchView batch={batch} onPick={pick} onResume={resume} />}
    </div>
  )
}

function BatchView({
  batch,
  onPick,
  onResume,
}: {
  batch: BatchDetail
  onPick: (c: BatchCase, model: string | null) => Promise<void>
  onResume: (id: string) => Promise<void>
}) {
  const [blind, setBlind] = useState(false)
  const [kind, setKind] = useState(ALL)
  const [onlyFailing, setOnlyFailing] = useState(false)

  const kinds = useMemo(
    () => [...new Set(batch.cases.map((c) => c.prompt_kind ?? 'unknown'))],
    [batch.cases],
  )
  const shown = batch.cases.filter((c) => {
    if (kind !== ALL && c.prompt_kind !== kind) return false
    if (onlyFailing) {
      return c.results.some((r) => r.error || r.checks.some((k) => !k.ok))
    }
    return true
  })
  const unpicked = batch.cases.filter((c) => !c.preferred_model).length

  return (
    <div className="space-y-5">
      <Separator />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-foreground">
            Batch of {formatDateTime(batch.created_at)}
          </h2>
          <p className="text-xs text-muted-foreground tabular-nums">
            {batch.cases_done} of {batch.cases_total} cases done
            {batch.status === 'running' && ' · running, refreshes by itself'}
            {batch.status === 'interrupted' && ' · interrupted (the server restarted mid-run)'}
            {batch.cases_done > 0 && ` · ${batch.preferred_total} of ${batch.cases_done} picked`}
          </p>
        </div>
        <div className="flex items-center gap-4">
          {batch.status === 'interrupted' && (
            <Button size="sm" variant="outline" onClick={() => void onResume(batch.id)}>
              <RotateCw className="h-4 w-4 mr-2" />
              Run the missing cases
            </Button>
          )}
          <label className="flex items-center gap-2 text-sm text-foreground">
            <Switch checked={blind} onCheckedChange={setBlind} />
            {blind ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            Blind
          </label>
        </div>
      </div>

      {batch.status === 'running' && batch.cases_done === 0 && <Skeleton className="h-24 w-full" />}

      {batch.cases_done > 0 && (
        blind && unpicked > 0 ? (
          <p className="text-xs text-muted-foreground">
            Blind mode: model names and the totals are hidden until you have picked the best answer in every case ({unpicked} left).
          </p>
        ) : (
          <Summary batch={batch} />
        )
      )}

      {batch.cases.length > 0 && (
        <div className="flex flex-wrap items-center gap-4">
          <Select value={kind} onValueChange={setKind}>
            <SelectTrigger className="w-64">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>All prompts</SelectItem>
              {kinds.map((k) => (
                <SelectItem key={k} value={k}>{k}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <label className="flex items-center gap-2 text-sm text-foreground">
            <Switch checked={onlyFailing} onCheckedChange={setOnlyFailing} />
            Only cases with a failed check
          </label>
        </div>
      )}

      <div className="space-y-3">
        {shown.map((c) => (
          <CaseRow key={c.run_id} c={c} blind={blind} onPick={onPick} />
        ))}
      </div>
    </div>
  )
}

function PerClassTable({ batch }: { batch: BatchDetail }) {
  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border bg-muted/40">
            <th rowSpan={2} className="px-3 py-2 text-left font-medium text-muted-foreground">Per size class</th>
            {CLASSES.map((k) => (
              <th key={k} colSpan={2} className="px-3 py-1.5 text-left text-xs font-semibold text-foreground">{k}</th>
            ))}
          </tr>
          <tr className="border-b border-border bg-muted/40">
            {CLASSES.map((k) => (
              <Fragment key={k}>
                <th className="px-3 py-1 text-left text-xs font-normal text-muted-foreground">Cost / call</th>
                <th className="px-3 py-1 text-left text-xs font-normal text-muted-foreground">Time / call</th>
              </Fragment>
            ))}
          </tr>
        </thead>
        <tbody>
          {batch.per_model.map((m) => (
            <tr key={m.model} className="border-b border-border last:border-0">
              <td className="px-3 py-1.5 font-mono text-xs font-semibold text-foreground">{m.model}</td>
              {CLASSES.map((k) => {
                const st = m.per_class?.[k]
                return (
                  <Fragment key={k}>
                    <td className="px-3 py-1.5 tabular-nums text-foreground">{st ? usd(st.avg_cost_usd) : '—'}</td>
                    <td className="px-3 py-1.5 tabular-nums text-foreground">{st ? seconds(st.avg_latency_ms) : '—'}</td>
                  </Fragment>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function MakerLanes({
  lanes, presets, max, catalog, onUpdate, onAdd, onRemove,
}: {
  lanes: Lane[]
  presets: Lane[]
  max: number
  catalog: ModelInfo[]
  onUpdate: (i: number, patch: Partial<Lane>) => void
  onAdd: () => void
  onRemove: (i: number) => void
}) {
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-foreground">
          Makers <span className="font-normal text-muted-foreground">({lanes.length} of {max})</span>
        </h2>
        <Button variant="outline" size="sm" onClick={onAdd} disabled={lanes.length >= max}>
          <Plus className="h-4 w-4 mr-1.5" />
          Add maker
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        Each maker answers every case with its small, medium or large model, depending on the case&apos;s class.
      </p>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {lanes.map((l, i) => (
          <div key={i} className="min-w-0 space-y-3 rounded-md border border-border p-3">
            <div className="flex items-end gap-2">
              <div className="min-w-0 flex-1 space-y-1.5">
                <Label htmlFor={`lane-label-${i}`} className="text-xs text-muted-foreground">Label</Label>
                <Input id={`lane-label-${i}`} value={l.label} onChange={(e) => onUpdate(i, { label: e.target.value })} />
              </div>
              <Select value="" onValueChange={(v) => {
                const p = presets.find((x) => x.label === v)
                if (p) onUpdate(i, { ...p })
              }}>
                <SelectTrigger className="w-32" aria-label="Maker preset">
                  <SelectValue placeholder="Preset" />
                </SelectTrigger>
                <SelectContent>
                  {presets.map((p) => <SelectItem key={p.label} value={p.label}>{p.label}</SelectItem>)}
                </SelectContent>
              </Select>
              <Button variant="ghost" size="sm" aria-label="Remove maker" disabled={lanes.length <= 1} onClick={() => onRemove(i)}>
                <Trash2 className="h-4 w-4" />
              </Button>
            </div>
            {CLASSES.map((k) => (
              <div key={k} className="space-y-1.5">
                <Label htmlFor={`lane-${i}-${k}`} className="text-xs capitalize text-muted-foreground">{k}</Label>
                <ModelPicker id={`lane-${i}-${k}`} value={l[k]} onChange={(v) => onUpdate(i, { [k]: v })}
                  catalog={catalog} className="w-full" />
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}

function Summary({ batch }: { batch: BatchDetail }) {
  const rows: [string, (m: ModelSummary) => string][] = [
    ['Checks passed', (m) => `${m.checks_passed}/${m.checks_total}${m.checks_total ? ` (${Math.round((100 * m.checks_passed) / m.checks_total)}%)` : ''}`],
    ['Cases with every check passed', (m) => `${m.cases_all_passed}/${batch.cases_done}`],
    ['Picked as best', (m) => `${m.preferred}/${batch.preferred_total}`],
    ['Total cost', (m) => usd(m.cost_usd)],
    ['Cost per case', (m) => usd(batch.cases_done ? m.cost_usd / batch.cases_done : null)],
    ['Average response time', (m) => seconds(m.avg_latency_ms)],
    ['Slowest response', (m) => seconds(m.max_latency_ms)],
    ['Errors', (m) => String(m.errors)],
  ]
  const best = (f: (m: ModelSummary) => number, higher: boolean) => {
    const vals = batch.per_model.map(f)
    const target = higher ? Math.max(...vals) : Math.min(...vals)
    return new Set(batch.per_model.filter((_, i) => vals[i] === target && batch.per_model.length > 1).map((m) => m.model))
  }
  const leaders: Record<string, Set<string>> = {
    'Checks passed': best((m) => (m.checks_total ? m.checks_passed / m.checks_total : 0), true),
    'Picked as best': batch.preferred_total ? best((m) => m.preferred, true) : new Set(),
    'Total cost': best((m) => m.cost_usd, false),
    'Average response time': best((m) => m.avg_latency_ms ?? Infinity, false),
  }
  const isMakers = !!batch.lanes?.length
  return (
    <div className="space-y-3">
    <div className="overflow-x-auto rounded-md border border-border">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border bg-muted/40">
            <th className="px-3 py-2 text-left font-medium text-muted-foreground" />
            {batch.per_model.map((m) => (
              <th key={m.model} className="px-3 py-2 text-left font-mono text-xs font-semibold text-foreground">{m.model}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, f]) => (
            <tr key={label} className="border-b border-border last:border-0">
              <td className="px-3 py-1.5 text-xs text-muted-foreground">{label}</td>
              {batch.per_model.map((m) => (
                <td key={m.model} className={`px-3 py-1.5 tabular-nums ${leaders[label]?.has(m.model) ? 'font-semibold text-primary' : 'text-foreground'}`}>
                  {f(m)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    {isMakers && <PerClassTable batch={batch} />}
    </div>
  )
}

function CaseRow({
  c,
  blind,
  onPick,
}: {
  c: BatchCase
  blind: boolean
  onPick: (c: BatchCase, model: string | null) => Promise<void>
}) {
  const [open, setOpen] = useState(false)
  // Names stay hidden in blind mode until this case has a pick.
  const hide = blind && !c.preferred_model
  const results = hide ? blindOrder(c.results, c.run_id) : c.results
  const name = (r: CaseResult, i: number) => (hide ? `Answer ${String.fromCharCode(65 + i)}` : r.model_id ? r.model : short(r.model))

  return (
    <Collapsible open={open} onOpenChange={setOpen} className="rounded-md border border-border">
      <CollapsibleTrigger className="flex w-full items-center gap-3 px-3 py-2 text-left">
        {open ? <ChevronDown className="h-4 w-4 shrink-0" /> : <ChevronRight className="h-4 w-4 shrink-0" />}
        <Badge variant="outline" className="font-mono text-[10px] shrink-0">{c.prompt_kind}</Badge>
        <span className="min-w-0 flex-1 truncate text-sm text-foreground">{c.title ?? c.case_id}</span>
        <span className="flex shrink-0 gap-3 text-xs tabular-nums">
          {results.map((r, i) => {
            const [ok, total] = passCount(r)
            const all = !r.error && ok === total
            const picked = c.preferred_model === r.model
            return (
              <span key={r.model} className={`flex items-center gap-1 ${r.error || !all ? 'text-destructive' : 'text-primary'}`}>
                {picked && <Trophy className="h-3 w-3" />}
                <span className="text-muted-foreground">{name(r, i)}</span>
                {r.error ? 'error' : `${ok}/${total}`}
              </span>
            )
          })}
        </span>
      </CollapsibleTrigger>
      <CollapsibleContent className="space-y-3 border-t border-border px-3 py-3">
        {c.stress && <p className="text-xs text-muted-foreground">Stresses: {c.stress}</p>}
        <Collapsible>
          <CollapsibleTrigger className="text-xs underline text-muted-foreground">Show what was sent</CollapsibleTrigger>
          <CollapsibleContent className="mt-2 space-y-2">
            <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded bg-muted/40 p-3 text-xs">{c.system_prompt}</pre>
            <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded bg-muted/40 p-3 text-xs">{c.user_input}</pre>
          </CollapsibleContent>
        </Collapsible>
        <div className={gridCols(results.length)}>
          {results.map((r, i) => {
            const picked = c.preferred_model === r.model
            return (
              <div key={r.model} className={`min-w-0 space-y-3 rounded-lg border p-3 ${picked ? 'border-primary' : 'border-border'}`}>
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <span className="font-mono text-xs font-semibold text-foreground break-all">{name(r, i)}</span>
                    {r.model_id && !hide && (
                      <span className="block font-mono text-[10px] text-muted-foreground break-all">{r.model_id}</span>
                    )}
                    <div className="mt-1 flex flex-wrap gap-1">
                      {r.size_class && <Badge variant="outline" className="px-1.5 py-0 text-[10px] font-normal">{r.size_class}</Badge>}
                      {r.stop_reason === 'max_tokens' && (
                        <Badge variant="destructive" className="px-1.5 py-0 text-[10px] font-normal">cut off</Badge>
                      )}
                    </div>
                  </div>
                  <Button
                    size="sm"
                    variant={picked ? 'default' : 'outline'}
                    onClick={() => void onPick(c, picked ? null : r.model)}
                  >
                    <Trophy className="h-3.5 w-3.5 mr-1.5" />
                    {picked ? 'Best' : 'Pick as best'}
                  </Button>
                </div>
                <dl className="grid grid-cols-3 gap-2 text-xs">
                  <div>
                    <dt className="text-muted-foreground">Time</dt>
                    <dd className="tabular-nums text-foreground">{seconds(r.latency_ms)}</dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Cost</dt>
                    <dd className="tabular-nums text-foreground">{usd(r.cost_usd)}</dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Tokens in/out</dt>
                    <dd className="tabular-nums text-foreground">{r.prompt_tokens ?? '—'} / {r.completion_tokens ?? '—'}</dd>
                  </div>
                </dl>
                {r.checks.length > 0 && (
                  <ul className="space-y-1 text-xs">
                    {r.checks.map((k, j) => (
                      <li key={j} className="flex items-start gap-1.5">
                        {k.ok
                          ? <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
                          : <X className="mt-0.5 h-3.5 w-3.5 shrink-0 text-destructive" />}
                        <span className="text-foreground">
                          {k.label}
                          {k.detail && <span className="text-muted-foreground"> — {k.detail}</span>}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
                {r.error ? (
                  <p className="text-sm text-destructive break-words">{r.error}</p>
                ) : (
                  <pre className="max-h-[32rem] overflow-auto whitespace-pre-wrap break-words rounded bg-muted/40 p-3 text-xs text-foreground">
                    {r.output}
                  </pre>
                )}
              </div>
            )
          })}
        </div>
      </CollapsibleContent>
    </Collapsible>
  )
}
