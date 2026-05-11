import { useEffect, useState } from 'react'
import { api } from '../../api'
import { useToast } from '../../components/Toast'

type Prompt = { kind: string; content: string; updated_at: string }

export default function AdminPrompts() {
  const [prompts, setPrompts] = useState<Prompt[]>([])
  const [active, setActive] = useState<string>('')
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)
  const { showToast } = useToast()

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
      showToast('Prompt saved')
    } catch (e) {
      showToast(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex gap-2 flex-wrap">
        {prompts.map((p) => (
          <button
            key={p.kind}
            onClick={() => selectPrompt(p.kind)}
            className={`px-3 py-1 rounded text-sm font-mono ${
              active === p.kind ? 'bg-brand-700 text-white' : 'bg-neutral-100 text-neutral-700'
            }`}
          >
            {p.kind}
          </button>
        ))}
      </div>

      {active && (
        <>
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            rows={20}
            className="w-full border border-neutral-300 rounded px-3 py-2 text-sm font-mono resize-y"
          />
          <div className="flex justify-end">
            <button
              onClick={save}
              disabled={saving}
              className="bg-brand-700 text-white rounded px-4 py-2 text-sm hover:bg-brand-800 disabled:opacity-50 transition-colors"
            >
              {saving ? 'Saving…' : 'Save prompt'}
            </button>
          </div>
        </>
      )}
    </div>
  )
}
