import { useEffect, useState } from 'react'
import { api } from '../api'
import { Achievements, CV_SLOTS, CVSlot, LinkedIn, MasterCV, Positioning, Prompt } from '../types'
import MarkdownField from '../components/MarkdownField'

type Tab = 'cvs' | 'achievements' | 'positioning' | 'linkedin' | 'prompts'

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
          ['linkedin', 'LinkedIn'],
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
      {tab === 'achievements' && <AchievementsTab />}
      {tab === 'positioning' && <PositioningTab />}
      {tab === 'linkedin' && <LinkedInTab />}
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
          {!cv.content_md?.trim() && (
            <p className="text-sm text-neutral-400 mb-3">
              This slot is empty. Run the <a href="/coach" className="underline">Career Coach</a> to generate a draft, or write your CV below.
            </p>
          )}
          <MarkdownField value={cv.content_md} onSave={saveContent} height={500} />
        </>
      ) : (
        <div className="text-neutral-500 text-sm">Loading…</div>
      )}
    </div>
  )
}

function AchievementsTab() {
  const [doc, setDoc] = useState<Achievements | null>(null)
  useEffect(() => { api.get<Achievements>('/strategy/achievements').then(setDoc) }, [])
  const save = async (md: string) => {
    const next = await api.put<Achievements>('/strategy/achievements', { content_md: md })
    setDoc(next)
  }
  if (!doc) return <div className="text-neutral-500 text-sm">Loading…</div>
  return (
    <>
      {!doc.content_md?.trim() && (
        <p className="text-sm text-neutral-400 mb-3">
          Your achievement library is empty. Run the <a href="/coach" className="underline">Career Coach</a> to extract achievements from your Career Base.
        </p>
      )}
      <MarkdownField value={doc.content_md} onSave={save} height={500} />
    </>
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
  return (
    <>
      {!doc.content_md?.trim() && (
        <p className="text-sm text-neutral-400 mb-3">
          Your positioning statement is empty. Run the <a href="/coach" className="underline">Career Coach</a> to generate one from your Career Base and strategy.
        </p>
      )}
      <MarkdownField value={doc.content_md} onSave={save} height={400} />
    </>
  )
}

function LinkedInTab() {
  const [doc, setDoc] = useState<LinkedIn | null>(null)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => { api.get<LinkedIn>('/strategy/linkedin').then(setDoc) }, [])

  const save = async (md: string) => {
    const next = await api.put<LinkedIn>('/strategy/linkedin', { content_md: md })
    setDoc(next)
  }

  const generate = async () => {
    setGenerating(true)
    setError(null)
    try {
      const next = await api.post<LinkedIn>('/strategy/linkedin/generate')
      setDoc(next)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Generation failed')
    } finally {
      setGenerating(false)
    }
  }

  if (!doc) return <div className="text-neutral-500 text-sm">Loading…</div>

  return (
    <div>
      <div className="flex items-center justify-between mb-4">
        <p className="text-sm text-neutral-500">
          Generates headline, about, experience blurbs, and skills from your strategy library.
          Edit freely after generation.
        </p>
        <button
          onClick={generate}
          disabled={generating}
          className="ml-4 shrink-0 bg-neutral-900 text-white rounded px-3 py-1.5 text-sm hover:bg-neutral-700 disabled:opacity-50"
        >
          {generating ? 'Generating…' : doc.content_md ? 'Regenerate' : 'Generate'}
        </button>
      </div>
      {error && <p className="text-sm text-red-600 mb-3">{error}</p>}
      <MarkdownField value={doc.content_md} onSave={save} height={600} />
    </div>
  )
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

