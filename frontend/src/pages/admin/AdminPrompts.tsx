import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api } from '../../api'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { Badge } from '@/components/ui/badge'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { cn } from '@/lib/utils'

// Sentinel for the "System default" option in the Select. Maps to NULL
// on save. Radix Select disallows empty-string values, hence the sentinel.
const DEFAULT_SENTINEL = '__default__'

// Model options come from GET /admin/prompts/models (backend
// PROMPT_MODEL_LABELS), so the list, the system default and what each name
// actually runs on the active provider can't drift from the backend again.
type ModelOption = { value: string; label: string; runs: string }
type PromptModels = { provider: string; default: ModelOption; options: ModelOption[] }

function modelLabel(o: ModelOption): string {
  return o.runs !== o.value ? `${o.label} (runs ${o.runs})` : o.label
}

const EFFORT_OPTIONS: Array<{ value: string; label: string }> = [
  { value: DEFAULT_SENTINEL, label: 'No thinking' },
  { value: 'low', label: 'Adaptive — low effort' },
  { value: 'medium', label: 'Adaptive — medium effort' },
  { value: 'high', label: 'Adaptive — high effort' },
]

type Prompt = {
  kind: string
  content: string
  version: number
  updated_at: string
  model: string | null
  thinking_effort: string | null
}
type PromptVersion = {
  version: number
  content: string
  created_at: string
  created_by_account_id: string | null
}
type PromptUsage = {
  agent: string
  route: string
  backend: string
  trigger: string
  frontend: string
  description: string
  user_facing: boolean
  calls_30d: number
  avg_latency_ms: number
  shared: boolean
}

type PromptDrift = {
  kind: string
  status: 'matches' | 'differs' | 'no_baseline' | 'unknown'
  baseline_migration: string | null
  live_version: number
  admin_edited: boolean
}

function fmtLatency(ms: number): string {
  if (!ms) return '—'
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${ms}ms`
}

function diffLines(a: string, b: string): { kind: 'eq' | 'add' | 'del'; text: string }[] {
  const av = a.split('\n')
  const bv = b.split('\n')
  const out: { kind: 'eq' | 'add' | 'del'; text: string }[] = []
  let i = 0
  let j = 0
  while (i < av.length || j < bv.length) {
    if (i < av.length && j < bv.length && av[i] === bv[j]) {
      out.push({ kind: 'eq', text: av[i] })
      i++
      j++
    } else if (j < bv.length && !av.includes(bv[j], i)) {
      out.push({ kind: 'add', text: bv[j] })
      j++
    } else if (i < av.length && !bv.includes(av[i], j)) {
      out.push({ kind: 'del', text: av[i] })
      i++
    } else if (j < bv.length) {
      out.push({ kind: 'add', text: bv[j] })
      j++
    } else if (i < av.length) {
      out.push({ kind: 'del', text: av[i] })
      i++
    }
  }
  return out
}

function UsageRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center gap-3 text-sm">
      <span className="inline-block w-24 shrink-0 rounded bg-muted px-2 py-1 text-center text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </span>
      <span className="font-mono text-xs text-foreground break-all">{value}</span>
    </div>
  )
}

export default function AdminPrompts() {
  const [prompts, setPrompts] = useState<Prompt[]>([])
  const [usage, setUsage] = useState<Record<string, PromptUsage>>({})
  const [drift, setDrift] = useState<Record<string, PromptDrift>>({})
  const [models, setModels] = useState<PromptModels | null>(null)
  const [active, setActive] = useState<string>('')
  const [draft, setDraft] = useState('')
  const [modelDraft, setModelDraft] = useState<string>(DEFAULT_SENTINEL)
  const [effortDraft, setEffortDraft] = useState<string>(DEFAULT_SENTINEL)
  const [saving, setSaving] = useState(false)
  const [versions, setVersions] = useState<PromptVersion[]>([])
  const [selectedVersion, setSelectedVersion] = useState<number | null>(null)
  const [reverting, setReverting] = useState(false)

  useEffect(() => {
    api.get<Prompt[]>('/admin/prompts').then((rows) => {
      setPrompts(rows)
      if (rows.length > 0 && !active) {
        const first = rows[0]
        setActive(first.kind)
        setDraft(first.content)
        setModelDraft(first.model ?? DEFAULT_SENTINEL)
        setEffortDraft(first.thinking_effort ?? DEFAULT_SENTINEL)
      }
    })
    api
      .get<Record<string, PromptUsage>>('/admin/prompts/usage')
      .then(setUsage)
      .catch(() => setUsage({}))
    api
      .get<PromptModels>('/admin/prompts/models')
      .then(setModels)
      .catch(() => setModels(null))
    api
      .get<PromptDrift[]>('/admin/prompts/drift')
      .then((rows) => setDrift(Object.fromEntries(rows.map((r) => [r.kind, r]))))
      .catch(() => setDrift({}))
    // Load once on mount; the !active guard seeds the first selection.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (!active) return
    api
      .get<PromptVersion[]>(`/admin/prompts/${active}/versions`)
      .then(setVersions)
      .catch(() => setVersions([]))
    setSelectedVersion(null)
  }, [active])

  const selectPrompt = (kind: string) => {
    const p = prompts.find((x) => x.kind === kind)
    if (p) {
      setActive(kind)
      setDraft(p.content)
      setModelDraft(p.model ?? DEFAULT_SENTINEL)
      setEffortDraft(p.thinking_effort ?? DEFAULT_SENTINEL)
    }
  }

  const save = async () => {
    setSaving(true)
    try {
      const body = {
        content: draft,
        model: modelDraft === DEFAULT_SENTINEL ? null : modelDraft,
        thinking_effort: effortDraft === DEFAULT_SENTINEL ? null : effortDraft,
      }
      const updated = await api.put<Prompt>(`/admin/prompts/${active}`, body)
      setPrompts((prev) => prev.map((p) => (p.kind === active ? updated : p)))
      const fresh = await api.get<PromptVersion[]>(`/admin/prompts/${active}/versions`)
      setVersions(fresh)
      toast.success(`Saved as v${updated.version}`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  const revert = async (version: number) => {
    if (!confirm(`Revert ${active} to v${version}? The current version will be archived.`)) return
    setReverting(true)
    try {
      const updated = await api.post<Prompt>(`/admin/prompts/${active}/revert/${version}`, {})
      setPrompts((prev) => prev.map((p) => (p.kind === active ? updated : p)))
      setDraft(updated.content)
      setModelDraft(updated.model ?? DEFAULT_SENTINEL)
      setEffortDraft(updated.thinking_effort ?? DEFAULT_SENTINEL)
      const fresh = await api.get<PromptVersion[]>(`/admin/prompts/${active}/versions`)
      setVersions(fresh)
      setSelectedVersion(null)
      toast.success(`Reverted to v${version} (now live as v${updated.version})`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Revert failed')
    } finally {
      setReverting(false)
    }
  }

  const activePrompt = prompts.find((p) => p.kind === active)
  const u = usage[active]
  // Header label: the model this prompt actually calls. NULL rows use the
  // system default; when the provider maps the name (Bedrock serves Opus 4.6
  // for claude-opus-4-8 while 4.8 is gated), say what really runs.
  const effectiveOption = activePrompt
    ? activePrompt.model
      ? models?.options.find((o) => o.value === activePrompt.model)
      : models?.default
    : undefined
  const effectiveName = activePrompt?.model ?? models?.default.value ?? 'system default'
  const resolvedModel = activePrompt
    ? `${effectiveName}${activePrompt.model ? '' : ' (default)'}${
        effectiveOption && effectiveOption.runs !== effectiveOption.value
          ? ` → runs ${effectiveOption.runs}`
          : ''
      }`
    : ''
  const modelOptions: Array<{ value: string; label: string }> = [
    {
      value: DEFAULT_SENTINEL,
      label: models ? `System default: ${modelLabel(models.default)}` : 'System default',
    },
    ...(models?.options ?? []).map((o) => ({ value: o.value, label: modelLabel(o) })),
  ]
  // A row pinned to a name outside the list must still show its value, not
  // an empty selector.
  if (modelDraft !== DEFAULT_SENTINEL && !modelOptions.some((o) => o.value === modelDraft)) {
    modelOptions.push({ value: modelDraft, label: `${modelDraft} (not in list)` })
  }
  const compareVersion = selectedVersion != null ? versions.find((v) => v.version === selectedVersion) : null
  const diff = compareVersion ? diffLines(compareVersion.content, draft) : null

  return (
    <div className="grid grid-cols-1 lg:grid-cols-[260px_1fr] gap-6">
      {/* Left rail — prompt kinds */}
      <nav className="space-y-1 lg:max-h-[calc(100vh-8rem)] lg:overflow-auto lg:pr-1">
        {prompts.map((p) => (
          <button
            key={p.kind}
            type="button"
            onClick={() => selectPrompt(p.kind)}
            className={cn(
              'flex w-full items-center justify-between gap-2 rounded-md border-l-2 px-3 py-2 text-left font-mono text-sm',
              active === p.kind
                ? 'border-primary bg-muted font-medium text-foreground'
                : 'border-transparent text-muted-foreground hover:bg-muted/50',
            )}
          >
            <span className="truncate">{p.kind}</span>
            <span className="flex shrink-0 items-center gap-1">
              {drift[p.kind]?.status === 'differs' && (
                <Badge
                  variant="outline"
                  className="border-attention/60 text-[10px]"
                  title="Live text differs from its migration baseline"
                >
                  edited
                </Badge>
              )}
              <Badge variant="outline" className="font-mono text-[10px]">
                v{p.version}
              </Badge>
            </span>
          </button>
        ))}
      </nav>

      {/* Right detail */}
      {active && activePrompt ? (
        <div className="space-y-4 min-w-0">
          <div className="flex items-start justify-between gap-3 flex-wrap">
            <div>
              <h2 className="font-mono text-lg font-semibold text-foreground">{active}</h2>
              <p className="text-xs text-muted-foreground">
                Last edited {new Date(activePrompt.updated_at).toLocaleString()} · v{activePrompt.version}
              </p>
            </div>
            <Button onClick={save} disabled={saving || reverting}>
              {saving ? 'Saving…' : 'Save changes'}
            </Button>
          </div>

          {drift[active]?.status === 'differs' && (
            <div className="rounded-lg border border-attention/40 bg-attention/10 p-3 text-sm text-foreground">
              This prompt no longer matches its migration baseline
              {drift[active].baseline_migration && (
                <>
                  {' '}
                  (<span className="font-mono text-xs">{drift[active].baseline_migration}</span>)
                </>
              )}
              {drift[active].admin_edited ? ', most likely because it was edited here' : ''}. The next
              prompt migration for this kind will refuse to run and block the deploy until the edit is
              folded into that migration or reverted.
            </div>
          )}

          {/* Where this prompt is used */}
          {u && (
            <div className="rounded-lg border border-border p-4 space-y-3">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                  Where this prompt is used
                </span>
                <span className="text-xs text-muted-foreground">
                  {u.calls_30d.toLocaleString()} calls / 30d · {fmtLatency(u.avg_latency_ms)} avg ·{' '}
                  <span className="font-mono">{resolvedModel}</span>
                  {u.shared && ' · covers all coach prompts'}
                </span>
              </div>
              <div className="space-y-1.5">
                <UsageRow label="Route" value={u.route} />
                <UsageRow label="Backend" value={u.backend} />
                <UsageRow label="Trigger" value={u.trigger} />
                <UsageRow label="Frontend" value={u.frontend} />
              </div>
              <p className="text-sm text-muted-foreground">{u.description}</p>
            </div>
          )}

          {/* Model + thinking effort */}
          <div className="flex gap-3 flex-wrap items-end">
            <div className="space-y-1 min-w-[260px]">
              <label className="text-xs font-medium text-muted-foreground">Model</label>
              <Select value={modelDraft} onValueChange={setModelDraft}>
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {modelOptions.map((opt) => (
                    <SelectItem key={opt.value} value={opt.value}>
                      {opt.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1 min-w-[260px]">
              <label className="text-xs font-medium text-muted-foreground">Thinking effort</label>
              <Select value={effortDraft} onValueChange={setEffortDraft}>
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {EFFORT_OPTIONS.map((opt) => (
                    <SelectItem key={opt.value} value={opt.value}>
                      {opt.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <p className="text-xs text-muted-foreground italic max-w-md">
              System default ={' '}
              {models ? modelLabel(models.default) : 'the LLM_MODEL setting'} with no thinking.
              Effort enables adaptive thinking and hints depth; the model decides on its own.
            </p>
          </div>

          {/* Editor / diff */}
          {diff ? (
            <div className="font-mono text-xs border border-border rounded-md p-3 bg-muted/30 max-h-[480px] overflow-auto">
              <div className="text-muted-foreground mb-2">
                Diff: v{compareVersion!.version} (left) → current draft (right)
              </div>
              {diff.map((line, idx) => (
                <div
                  key={idx}
                  className={
                    line.kind === 'add'
                      ? 'bg-accent/60 text-accent-foreground'
                      : line.kind === 'del'
                      ? 'bg-destructive/10 text-destructive'
                      : 'text-foreground/80'
                  }
                >
                  <span className="select-none mr-1">
                    {line.kind === 'add' ? '+' : line.kind === 'del' ? '-' : ' '}
                  </span>
                  {line.text || ' '}
                </div>
              ))}
            </div>
          ) : (
            <Textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              rows={20}
              className="font-mono resize-y"
            />
          )}
          {diff && (
            <div className="flex justify-end">
              <Button variant="secondary" size="sm" onClick={() => setSelectedVersion(null)}>
                Close diff
              </Button>
            </div>
          )}

          {/* Version history */}
          <div className="border border-border rounded-md p-3">
            <div className="text-sm font-semibold mb-2">Version history</div>
            {versions.length === 0 ? (
              <p className="text-xs text-muted-foreground">No prior versions.</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {versions.map((v) => (
                  <div
                    key={v.version}
                    className={cn(
                      'flex items-center gap-2 rounded border border-border p-2 text-xs',
                      selectedVersion === v.version ? 'bg-muted' : 'hover:bg-muted/50',
                    )}
                  >
                    <div>
                      <div className="font-mono">v{v.version}</div>
                      <div className="text-muted-foreground">
                        {new Date(v.created_at).toLocaleString()}
                      </div>
                    </div>
                    <div className="flex flex-col gap-1">
                      <Button variant="outline" size="sm" onClick={() => setSelectedVersion(v.version)}>
                        Diff
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => revert(v.version)}
                        disabled={reverting || saving}
                      >
                        Revert
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="text-sm text-muted-foreground">Select a prompt.</div>
      )}
    </div>
  )
}
