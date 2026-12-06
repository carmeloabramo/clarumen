import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, Play, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../api'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import ModelLabSuites from './ModelLabSuites'
import { errorText, seconds, usd, type ModelInfo, type Status } from './modelLabShared'
import { formatDateTime } from '@/lib/formatDate'

type Result = {
  model: string
  output: string | null
  error: string | null
  latency_ms: number | null
  prompt_tokens: number | null
  completion_tokens: number | null
  cached_tokens: number | null
  cost_usd: number | null
  applies_as: string | null
}

type Run = {
  id: string
  prompt_kind: string | null
  system_prompt: string
  user_input: string
  results: Result[]
  created_at: string
}

const CUSTOM = '__custom__'
const DEFAULT_MODELS = ['anthropic/claude-sonnet-4.6', 'openai/gpt-5-mini', 'google/gemini-3.5-flash-lite']

/**
 * Admin → Model lab. Runs one prompt + test input through up to three models
 * via OpenRouter and shows output, latency, tokens and the billed cost side by
 * side, or runs a whole built-in test suite (ModelLabSuites). Runs on
 * OpenRouter's EU endpoint with the clarumen-lab key, whose guardrail allows
 * Safety Retention (providers may keep prompts for abuse monitoring), so test
 * data only. Picking the model a prompt uses in production stays in Admin →
 * Prompts (any vendor once LLM_PROVIDER=openrouter, Claude only before).
 */
export default function AdminModelLab() {
  const [status, setStatus] = useState<Status | null>(null)
  const [catalog, setCatalog] = useState<ModelInfo[]>([])
  const [models, setModels] = useState<string[]>(DEFAULT_MODELS)
  const [promptKind, setPromptKind] = useState<string>(CUSTOM)
  const [systemPrompt, setSystemPrompt] = useState('')
  const [userInput, setUserInput] = useState('')
  const [maxTokens, setMaxTokens] = useState('2000')
  const [temperature, setTemperature] = useState('')
  const [running, setRunning] = useState(false)
  const [current, setCurrent] = useState<Run | null>(null)
  const [history, setHistory] = useState<Run[]>([])

  useEffect(() => {
    api.get<Status>('/admin/model-lab/status').then((s) => {
      setStatus(s)
      if (s.prompt_kinds.length) setPromptKind(s.prompt_kinds[0])
      if (s.configured) {
        api.get<ModelInfo[]>('/admin/model-lab/models')
          .then(setCatalog)
          .catch(() => toast.error('Could not load the OpenRouter model list'))
      }
    }).catch(() => toast.error('Failed to load the model lab'))
    api.get<Run[]>('/admin/model-lab/runs').then(setHistory).catch(() => setHistory([]))
  }, [])

  const run = async (ev: React.FormEvent) => {
    ev.preventDefault()
    const picked = models.map((m) => m.trim()).filter(Boolean)
    if (!picked.length) {
      toast.error('Pick at least one model')
      return
    }
    setRunning(true)
    try {
      const t = parseFloat(temperature)
      const res = await api.post<Run>('/admin/model-lab/runs', {
        models: picked,
        prompt_kind: promptKind === CUSTOM ? null : promptKind,
        system_prompt: promptKind === CUSTOM ? systemPrompt : null,
        user_input: userInput,
        max_tokens: parseInt(maxTokens, 10) || 2000,
        temperature: isNaN(t) ? null : t,
      })
      setCurrent(res)
      setHistory((prev) => [res, ...prev])
    } catch (e) {
      toast.error(errorText(e, 'Run failed'))
    } finally {
      setRunning(false)
    }
  }

  const remove = async (id: string) => {
    try {
      await api.delete(`/admin/model-lab/runs/${id}`)
      setHistory((prev) => prev.filter((r) => r.id !== id))
      if (current?.id === id) setCurrent(null)
    } catch (e) {
      toast.error(errorText(e, 'Delete failed'))
    }
  }

  const load = (r: Run) => {
    setCurrent(r)
    setModels([...r.results.map((x) => x.model), '', '', ''].slice(0, status?.max_models ?? 3))
    setUserInput(r.user_input)
    if (r.prompt_kind && status?.prompt_kinds.includes(r.prompt_kind)) {
      setPromptKind(r.prompt_kind)
    } else {
      setPromptKind(CUSTOM)
      setSystemPrompt(r.system_prompt)
    }
  }

  if (!status) {
    return (
      <div className="max-w-5xl space-y-4">
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-48 w-full" />
      </div>
    )
  }

  return (
    <div className="max-w-6xl space-y-6">
      <Alert className="bg-attention/20 border-attention/40 text-foreground">
        <AlertTriangle className="h-4 w-4" />
        <AlertDescription>
          Test data only. The lab runs in the EU, but some providers it can reach keep prompts for abuse monitoring, so never paste a real user&apos;s CV, job or coach conversation here.
        </AlertDescription>
      </Alert>

      {!status.configured && (
        <Alert>
          <AlertDescription>
            The lab is off because <code className="font-mono text-xs">OPENROUTER_API_KEY</code> is not set. Add it to the <code className="font-mono text-xs">clarumen-api</code> service in Render (Environment), redeploy, and reload this page.
          </AlertDescription>
        </Alert>
      )}

      <Tabs defaultValue="suites">
        <TabsList>
          <TabsTrigger value="suites">Test suites</TabsTrigger>
          <TabsTrigger value="single">Single prompt</TabsTrigger>
        </TabsList>

        <TabsContent value="suites" className="pt-4">
          <ModelLabSuites status={status} models={models}>
            <ModelPickers max={status.max_models} catalog={catalog} models={models} setModels={setModels} />
          </ModelLabSuites>
        </TabsContent>

        <TabsContent value="single" className="space-y-6 pt-4">
      <form onSubmit={run} className="space-y-5">
        <ModelPickers max={status.max_models} catalog={catalog} models={models} setModels={setModels} />

        <div className="space-y-1.5">
          <Label className="text-xs text-muted-foreground">Prompt</Label>
          <Select value={promptKind} onValueChange={setPromptKind}>
            <SelectTrigger className="w-72">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {status.prompt_kinds.map((k) => (
                <SelectItem key={k} value={k}>{k}</SelectItem>
              ))}
              <SelectItem value={CUSTOM}>Custom system prompt…</SelectItem>
            </SelectContent>
          </Select>
          <p className="text-xs text-muted-foreground">
            A saved prompt runs with its current text from Admin → Prompts. Per-user context (Career Base, CVs) is not added, so paste what the prompt needs into the test input.
          </p>
        </div>

        {promptKind === CUSTOM && (
          <div className="space-y-1.5">
            <Label htmlFor="system-prompt" className="text-xs text-muted-foreground">
              System prompt
            </Label>
            <Textarea
              id="system-prompt"
              rows={6}
              value={systemPrompt}
              onChange={(e) => setSystemPrompt(e.target.value)}
              className="font-mono text-xs"
            />
          </div>
        )}

        <div className="space-y-1.5">
          <Label htmlFor="user-input" className="text-xs text-muted-foreground">
            Test input (made-up data only)
          </Label>
          <Textarea
            id="user-input"
            rows={8}
            required
            value={userInput}
            onChange={(e) => setUserInput(e.target.value)}
            className="font-mono text-xs"
          />
        </div>

        <div className="flex flex-wrap items-end gap-4">
          <div className="space-y-1.5">
            <Label htmlFor="max-tokens" className="text-xs text-muted-foreground">Max output tokens</Label>
            <Input id="max-tokens" type="number" min="16" max="16000" value={maxTokens}
              onChange={(e) => setMaxTokens(e.target.value)} className="w-28" />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="temperature" className="text-xs text-muted-foreground">Temperature</Label>
            <Input id="temperature" type="number" min="0" max="2" step="0.1" placeholder="default"
              value={temperature} onChange={(e) => setTemperature(e.target.value)} className="w-28" />
          </div>
          <Button type="submit" disabled={running || !status.configured}>
            <Play className="h-4 w-4 mr-2" />
            {running ? 'Running…' : 'Run comparison'}
          </Button>
        </div>
      </form>

      {running && (
        <div className="grid gap-4 md:grid-cols-3">
          {models.filter((m) => m.trim()).map((m) => <Skeleton key={m} className="h-64 w-full" />)}
        </div>
      )}

      {current && !running && (
        <div className="grid gap-4 md:grid-cols-3">
          {current.results.map((r) => (
            <div key={r.model} className="rounded-lg border border-border p-4 space-y-3 min-w-0">
              <div className="font-mono text-xs font-semibold text-foreground break-all">{r.model}</div>
              <dl className="grid grid-cols-3 gap-2 text-xs">
                <div>
                  <dt className="text-muted-foreground">Latency</dt>
                  <dd className="tabular-nums text-foreground">{seconds(r.latency_ms)}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Cost</dt>
                  <dd className="tabular-nums text-foreground">{usd(r.cost_usd)}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Tokens in/out</dt>
                  <dd className="tabular-nums text-foreground">
                    {r.prompt_tokens ?? '—'} / {r.completion_tokens ?? '—'}
                  </dd>
                </div>
              </dl>
              {r.error ? (
                <p className="text-sm text-destructive break-words">{r.error}</p>
              ) : (
                <pre className="max-h-[32rem] overflow-auto whitespace-pre-wrap break-words rounded bg-muted/40 p-3 text-xs text-foreground">
                  {r.output}
                </pre>
              )}
              <p className="text-xs text-muted-foreground">
                {r.applies_as && current.prompt_kind ? (
                  <>
                    Can be used in production: set <span className="font-mono">{r.applies_as}</span> for{' '}
                    <span className="font-mono">{current.prompt_kind}</span> in{' '}
                    <Link to="/admin/prompts" className="underline">Prompts</Link>.
                  </>
                ) : r.applies_as ? (
                  <>Available in production as <span className="font-mono">{r.applies_as}</span>.</>
                ) : (
                  'Comparison only: production has no route for this model yet.'
                )}
              </p>
            </div>
          ))}
        </div>
      )}

      <Separator />

      <div>
        <h2 className="text-sm font-semibold text-foreground mb-3">Recent runs</h2>
        {history.length === 0 ? (
          <p className="text-sm text-muted-foreground">No runs yet.</p>
        ) : (
          <ul className="divide-y divide-border rounded-md border border-border">
            {history.map((r) => (
              <li key={r.id} className="flex items-center justify-between gap-3 px-3 py-2">
                <button type="button" onClick={() => load(r)} className="min-w-0 text-left">
                  <div className="text-sm text-foreground truncate">
                    {r.prompt_kind ?? 'Custom prompt'} · {r.results.map((x) => x.model).join(', ')}
                  </div>
                  <div className="text-xs text-muted-foreground tabular-nums">
                    {formatDateTime(r.created_at)} · total{' '}
                    {usd(r.results.reduce((s, x) => s + (x.cost_usd ?? 0), 0))}
                  </div>
                </button>
                <Button variant="ghost" size="sm" aria-label="Delete run" onClick={() => void remove(r.id)}>
                  <Trash2 className="h-4 w-4" />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
        </TabsContent>
      </Tabs>
    </div>
  )
}

/** The up-to-3 OpenRouter model ids, each with its list price. Shared by the
 * test-suite and single-prompt tabs so a pick carries across. */
function ModelPickers({
  max,
  catalog,
  models,
  setModels,
}: {
  max: number
  catalog: ModelInfo[]
  models: string[]
  setModels: React.Dispatch<React.SetStateAction<string[]>>
}) {
  const byId = useMemo(() => new Map(catalog.map((m) => [m.id, m])), [catalog])
  return (
    <div className="grid gap-4 md:grid-cols-3">
      {Array.from({ length: max }, (_, i) => {
        const info = byId.get(models[i] ?? '')
        return (
          <div key={i} className="space-y-1.5">
            <Label htmlFor={`model-${i}`} className="text-xs text-muted-foreground">
              Model {i + 1}
            </Label>
            <Input
              id={`model-${i}`}
              list="openrouter-models"
              value={models[i] ?? ''}
              placeholder="provider/model"
              onChange={(e) =>
                setModels((prev) => {
                  const next = [...prev]
                  next[i] = e.target.value
                  return next
                })
              }
              className="font-mono text-xs"
            />
            <p className="text-xs text-muted-foreground min-h-4">
              {info
                ? `$${info.input_usd_per_mtok} in / $${info.output_usd_per_mtok} out per 1M tokens`
                : models[i] && catalog.length ? 'Not in the OpenRouter list' : ''}
            </p>
          </div>
        )
      })}
      <datalist id="openrouter-models">
        {catalog.map((m) => (
          <option key={m.id} value={m.id}>{m.name}</option>
        ))}
      </datalist>
    </div>
  )
}
