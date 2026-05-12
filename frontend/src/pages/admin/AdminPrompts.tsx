import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api } from '../../api'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { Badge } from '@/components/ui/badge'

type Prompt = { kind: string; content: string; version: number; updated_at: string }
type PromptVersion = {
  version: number
  content: string
  created_at: string
  created_by_account_id: string | null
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

export default function AdminPrompts() {
  const [prompts, setPrompts] = useState<Prompt[]>([])
  const [active, setActive] = useState<string>('')
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)
  const [versions, setVersions] = useState<PromptVersion[]>([])
  const [selectedVersion, setSelectedVersion] = useState<number | null>(null)
  const [reverting, setReverting] = useState(false)

  useEffect(() => {
    api.get<Prompt[]>('/admin/prompts').then((rows) => {
      setPrompts(rows)
      if (rows.length > 0 && !active) {
        setActive(rows[0].kind)
        setDraft(rows[0].content)
      }
    })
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
    }
  }

  const save = async () => {
    setSaving(true)
    try {
      const updated = await api.put<Prompt>(`/admin/prompts/${active}`, { content: draft })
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
  const compareVersion = selectedVersion != null ? versions.find((v) => v.version === selectedVersion) : null
  const diff = compareVersion ? diffLines(compareVersion.content, draft) : null

  return (
    <div className="space-y-4">
      <div className="flex gap-2 flex-wrap">
        {prompts.map((p) => (
          <Button
            key={p.kind}
            size="sm"
            variant={active === p.kind ? 'default' : 'secondary'}
            onClick={() => selectPrompt(p.kind)}
            className="font-mono"
          >
            {p.kind}
            <Badge variant="outline" className="ml-2 font-mono">v{p.version}</Badge>
          </Button>
        ))}
      </div>

      {active && activePrompt && (
        <div className="grid grid-cols-1 lg:grid-cols-[1fr_280px] gap-4">
          <div className="space-y-3">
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
                        ? 'bg-green-100 dark:bg-green-950/40 text-green-900 dark:text-green-200'
                        : line.kind === 'del'
                        ? 'bg-red-100 dark:bg-red-950/40 text-red-900 dark:text-red-200'
                        : 'text-foreground/80'
                    }
                  >
                    <span className="select-none mr-1">
                      {line.kind === 'add' ? '+' : line.kind === 'del' ? '-' : ' '}
                    </span>
                    {line.text || ' '}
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
            <div className="flex justify-between items-center">
              <div className="text-xs text-muted-foreground">
                Live: v{activePrompt.version} · saved{' '}
                {new Date(activePrompt.updated_at).toLocaleString()}
              </div>
              <div className="flex gap-2">
                {diff && (
                  <Button variant="secondary" size="sm" onClick={() => setSelectedVersion(null)}>
                    Close diff
                  </Button>
                )}
                <Button onClick={save} disabled={saving || reverting}>
                  {saving ? 'Saving…' : 'Save prompt'}
                </Button>
              </div>
            </div>
          </div>

          <aside className="border border-border rounded-md p-3 space-y-2">
            <div className="text-sm font-semibold mb-1">Version history</div>
            {versions.length === 0 ? (
              <p className="text-xs text-muted-foreground">No prior versions.</p>
            ) : (
              versions.map((v) => (
                <div
                  key={v.version}
                  className={
                    'flex items-center justify-between gap-2 rounded p-2 text-xs ' +
                    (selectedVersion === v.version ? 'bg-muted' : 'hover:bg-muted/50')
                  }
                >
                  <div>
                    <div className="font-mono">v{v.version}</div>
                    <div className="text-muted-foreground">
                      {new Date(v.created_at).toLocaleString()}
                    </div>
                  </div>
                  <div className="flex flex-col gap-1">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setSelectedVersion(v.version)}
                    >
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
              ))
            )}
          </aside>
        </div>
      )}
    </div>
  )
}
