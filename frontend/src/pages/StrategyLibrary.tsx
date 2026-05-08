import { useEffect, useState } from 'react'
import { api } from '../api'
import { Achievement, CV_SLOTS, CVSlot, MasterCV, Positioning, Prompt } from '../types'
import MarkdownField from '../components/MarkdownField'

type Tab = 'cvs' | 'achievements' | 'positioning' | 'prompts'

export default function StrategyLibrary() {
  const [tab, setTab] = useState<Tab>('cvs')

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <h1 className="text-2xl font-semibold mb-4">Strategy library</h1>
      <div className="flex gap-1 mb-6 border-b border-neutral-200">
        {([
          ['cvs', 'Master CVs'],
          ['achievements', 'Achievements'],
          ['positioning', 'Positioning'],
          ['prompts', 'Prompts'],
        ] as [Tab, string][]).map(([k, label]) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={`px-3 py-2 text-sm border-b-2 -mb-px ${
              tab === k ? 'border-neutral-900 text-neutral-900' : 'border-transparent text-neutral-500'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'cvs' && <MasterCVs />}
      {tab === 'achievements' && <Achievements />}
      {tab === 'positioning' && <PositioningTab />}
      {tab === 'prompts' && <Prompts />}
    </div>
  )
}

function MasterCVs() {
  const [cvs, setCvs] = useState<MasterCV[]>([])
  const [active, setActive] = useState<CVSlot>('slot_1')
  const [titleDraft, setTitleDraft] = useState<string>('')

  useEffect(() => {
    api.get<MasterCV[]>('/strategy/master-cvs').then(setCvs)
  }, [])

  const cv = cvs.find((c) => c.variant === active)

  useEffect(() => {
    setTitleDraft(cv?.title ?? '')
  }, [cv?.id, cv?.title])

  const saveContent = async (md: string) => {
    if (!cv) return
    const next = await api.put<MasterCV>(`/strategy/master-cvs/${cv.variant}`, { content_md: md })
    setCvs((prev) => prev.map((c) => (c.variant === next.variant ? next : c)))
  }

  const saveTitle = async () => {
    if (!cv || titleDraft === cv.title) return
    const next = await api.put<MasterCV>(`/strategy/master-cvs/${cv.variant}`, { title: titleDraft })
    setCvs((prev) => prev.map((c) => (c.variant === next.variant ? next : c)))
  }

  return (
    <div>
      <div className="flex gap-2 mb-4">
        {CV_SLOTS.map((slot) => {
          const slotCv = cvs.find((c) => c.variant === slot)
          const label = slotCv?.title?.trim() || slot.replace('_', ' ')
          const empty = !slotCv?.content_md?.trim()
          return (
            <button
              key={slot}
              onClick={() => setActive(slot)}
              className={`px-3 py-1 rounded text-sm ${
                active === slot ? 'bg-neutral-900 text-white' : 'bg-neutral-100 text-neutral-700'
              } ${empty ? 'italic opacity-70' : ''}`}
              title={empty ? 'Empty slot' : undefined}
            >
              {label}
              {empty && ' ·'}
            </button>
          )
        })}
      </div>
      {cv ? (
        <>
          <div className="mb-3">
            <label className="block text-xs uppercase tracking-wide text-neutral-500 mb-1">Slot title</label>
            <input
              value={titleDraft}
              onChange={(e) => setTitleDraft(e.target.value)}
              onBlur={saveTitle}
              maxLength={200}
              placeholder="Name this CV variant"
              className="w-full border border-neutral-300 rounded px-2 py-1 text-sm"
            />
          </div>
          <MarkdownField value={cv.content_md} onSave={saveContent} height={500} />
        </>
      ) : (
        <div className="text-neutral-500 text-sm">Loading…</div>
      )}
    </div>
  )
}

function Achievements() {
  const [items, setItems] = useState<Achievement[]>([])
  const [editing, setEditing] = useState<Achievement | null>(null)

  const reload = () => api.get<Achievement[]>('/strategy/achievements').then(setItems)
  useEffect(() => { reload() }, [])

  const save = async () => {
    if (!editing) return
    if (editing.id) {
      await api.put(`/strategy/achievements/${editing.id}`, editing)
    } else {
      await api.post('/strategy/achievements', editing)
    }
    setEditing(null)
    reload()
  }

  const remove = async (id: string) => {
    if (!confirm('Delete this achievement?')) return
    await api.delete(`/strategy/achievements/${id}`)
    reload()
  }

  if (editing) {
    return (
      <div className="space-y-3 bg-white border border-neutral-200 rounded p-4">
        <Field label="Theme">
          <input
            value={editing.theme}
            onChange={(e) => setEditing({ ...editing, theme: e.target.value })}
            className="w-full border border-neutral-300 rounded px-2 py-1"
          />
        </Field>
        <Field label="Situation">
          <textarea
            value={editing.situation}
            onChange={(e) => setEditing({ ...editing, situation: e.target.value })}
            rows={2}
            className="w-full border border-neutral-300 rounded px-2 py-1 text-sm"
          />
        </Field>
        <Field label="Action">
          <textarea
            value={editing.action}
            onChange={(e) => setEditing({ ...editing, action: e.target.value })}
            rows={2}
            className="w-full border border-neutral-300 rounded px-2 py-1 text-sm"
          />
        </Field>
        <Field label="Impact">
          <textarea
            value={editing.impact}
            onChange={(e) => setEditing({ ...editing, impact: e.target.value })}
            rows={2}
            className="w-full border border-neutral-300 rounded px-2 py-1 text-sm"
          />
        </Field>
        <Field label="Reusable bullets (markdown)">
          <textarea
            value={editing.bullets_md}
            onChange={(e) => setEditing({ ...editing, bullets_md: e.target.value })}
            rows={4}
            className="w-full border border-neutral-300 rounded px-2 py-1 text-sm font-mono"
          />
        </Field>
        <div className="flex gap-2 justify-end">
          <button onClick={() => setEditing(null)} className="text-sm px-3 py-1">Cancel</button>
          <button onClick={save} className="bg-neutral-900 text-white rounded px-3 py-1 text-sm">Save</button>
        </div>
      </div>
    )
  }

  return (
    <div>
      <button
        onClick={() =>
          setEditing({ id: '', theme: '', situation: '', action: '', impact: '', bullets_md: '' })
        }
        className="bg-neutral-900 text-white rounded px-3 py-1 text-sm mb-4"
      >
        + Add achievement
      </button>
      <div className="space-y-2">
        {items.map((a) => (
          <div key={a.id} className="bg-white border border-neutral-200 rounded p-3">
            <div className="flex justify-between items-start">
              <div>
                <div className="font-medium">{a.theme || '(no theme)'}</div>
                <div className="text-sm text-neutral-600 line-clamp-2">{a.impact}</div>
              </div>
              <div className="flex gap-2">
                <button onClick={() => setEditing(a)} className="text-sm text-neutral-600 hover:text-neutral-900">Edit</button>
                <button onClick={() => remove(a.id)} className="text-sm text-red-600 hover:text-red-700">Delete</button>
              </div>
            </div>
          </div>
        ))}
        {items.length === 0 && (
          <div className="text-sm text-neutral-500">No achievements yet. Add some to fuel assessment evidence.</div>
        )}
      </div>
    </div>
  )
}

function PositioningTab() {
  const [doc, setDoc] = useState<Positioning | null>(null)
  useEffect(() => { api.get<Positioning>('/strategy/positioning').then(setDoc) }, [])
  const save = async (md: string) => {
    const next = await api.put<Positioning>('/strategy/positioning', { content_md: md })
    setDoc(next)
  }
  if (!doc) return <div className="text-neutral-500 text-sm">Loading…</div>
  return <MarkdownField value={doc.content_md} onSave={save} height={400} />
}

function Prompts() {
  const [prompts, setPrompts] = useState<Prompt[]>([])
  const [active, setActive] = useState<string>('assessment')

  useEffect(() => { api.get<Prompt[]>('/strategy/prompts').then(setPrompts) }, [])

  const current = prompts.find((p) => p.kind === active)
  const save = async (content: string) => {
    if (!current) return
    const next = await api.put<Prompt>(`/strategy/prompts/${current.kind}`, { content })
    setPrompts((prev) => prev.map((p) => (p.kind === next.kind ? next : p)))
  }

  return (
    <div>
      <div className="flex gap-2 mb-4">
        {prompts.map((p) => (
          <button
            key={p.kind}
            onClick={() => setActive(p.kind)}
            className={`px-3 py-1 rounded text-sm ${
              active === p.kind ? 'bg-neutral-900 text-white' : 'bg-neutral-100 text-neutral-700'
            }`}
          >
            {p.kind}
          </button>
        ))}
      </div>
      {current && (
        <MarkdownField value={current.content} onSave={save} height={400} />
      )}
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-neutral-500 mb-1">{label}</div>
      {children}
    </div>
  )
}
