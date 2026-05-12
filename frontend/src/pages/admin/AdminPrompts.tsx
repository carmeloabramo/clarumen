import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api } from '../../api'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'

type Prompt = { kind: string; content: string; updated_at: string }

export default function AdminPrompts() {
  const [prompts, setPrompts] = useState<Prompt[]>([])
  const [active, setActive] = useState<string>('')
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api.get<Prompt[]>('/admin/prompts').then((rows) => {
      setPrompts(rows)
      if (rows.length > 0 && !active) {
        setActive(rows[0].kind)
        setDraft(rows[0].content)
      }
    })
  }, [])

  const selectPrompt = (kind: string) => {
    const p = prompts.find((x) => x.kind === kind)
    if (p) { setActive(kind); setDraft(p.content) }
  }

  const save = async () => {
    setSaving(true)
    try {
      const updated = await api.put<Prompt>(`/admin/prompts/${active}`, { content: draft })
      setPrompts((prev) => prev.map((p) => (p.kind === active ? updated : p)))
      toast.success('Prompt saved')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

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
          </Button>
        ))}
      </div>

      {active && (
        <>
          <Textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            rows={20}
            className="font-mono resize-y"
          />
          <div className="flex justify-end">
            <Button onClick={save} disabled={saving}>
              {saving ? 'Saving…' : 'Save prompt'}
            </Button>
          </div>
        </>
      )}
    </div>
  )
}
