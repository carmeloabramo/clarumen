import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import MarkdownField from '../components/MarkdownField'
import type { CareerBase } from '../types'

type Phase = 'ready' | 'chat' | 'synthesis'

type Message = { role: 'user' | 'assistant'; content: string }

type Direction = {
  slot: string
  title: string
  rationale: string
  cv_md: string
}

type Synthesis = {
  directions: Direction[]
  achievements_md: string
  positioning_md: string
}

type CoachResponse = {
  content: string
  is_synthesis: boolean
  synthesis: Synthesis | null
}

type Drafts = Record<string, string>

export default function CareerCoach() {
  const [phase, setPhase] = useState<Phase>('ready')
  const [careerBase, setCareerBase] = useState<CareerBase | null>(null)
  const [notes, setNotes] = useState('')
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [synthesis, setSynthesis] = useState<Synthesis | null>(null)
  const [drafts, setDrafts] = useState<Drafts>({})
  const [activeSlot, setActiveSlot] = useState<string>('slot_1')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()

  useEffect(() => {
    api.get<CareerBase>('/career-base').then(setCareerBase)
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  const send = async (userContent: string, synthesize = false) => {
    setError(null)
    const next: Message[] = [...messages, { role: 'user', content: userContent }]
    setMessages(next)
    setInput('')
    setLoading(true)
    try {
      const res = await api.post<CoachResponse>('/coach/message', {
        messages: next,
        synthesize,
      })
      if (res.is_synthesis && res.synthesis) {
        const s = res.synthesis
        setSynthesis(s)
        const d: Drafts = {
          achievements_md: s.achievements_md,
          positioning_md: s.positioning_md,
        }
        for (const dir of s.directions) d[dir.slot] = dir.cv_md
        setDrafts(d)
        setActiveSlot(s.directions[0]?.slot ?? 'slot_1')
        setPhase('synthesis')
      } else {
        setMessages([...next, { role: 'assistant', content: res.content }])
      }
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Something went wrong')
    } finally {
      setLoading(false)
    }
  }

  const startSession = () => {
    const opening = notes.trim()
      ? `I'd like to work on my career strategy. Additional context: ${notes}`
      : `I'd like to work on my career strategy.`
    setPhase('chat')
    send(opening)
  }

  const saveToLibrary = async () => {
    if (!synthesis) return
    setSaving(true)
    setError(null)
    try {
      await Promise.all([
        ...synthesis.directions.map((d) =>
          api.put(`/strategy/master-cvs/${d.slot}`, {
            title: d.title,
            content_md: drafts[d.slot] ?? d.cv_md,
          })
        ),
        api.put('/strategy/achievements', { content_md: drafts.achievements_md }),
        api.put('/strategy/positioning', { content_md: drafts.positioning_md }),
      ])
      navigate('/strategy')
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  const careerBaseEmpty = !careerBase?.content_md?.trim()

  if (phase === 'ready') {
    return (
      <div className="p-6 max-w-3xl mx-auto">
        <h1 className="text-2xl font-semibold mb-1">Career Coach</h1>
        <p className="text-sm text-neutral-500 mb-6">
          A guided coaching session to understand what you want from your career and build your strategy library.
          The coach reads your Career Base automatically.
        </p>

        {careerBaseEmpty && (
          <div className="mb-5 rounded border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
            Your Career Base is empty — the coach will have limited context.{' '}
            <Link to="/career-base" className="underline font-medium">Add your career history first</Link>{' '}
            for a much better session.
          </div>
        )}

        <div className="space-y-4">
          <div>
            <label className="block text-xs uppercase tracking-wide text-neutral-500 mb-1">
              Anything specific you want to focus on? (optional)
            </label>
            <textarea
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              rows={3}
              placeholder="E.g. I am relocating to Berlin, I want to move away from slide-heavy strategy work…"
              className="w-full border border-neutral-300 rounded px-3 py-2 text-sm resize-y"
            />
          </div>
          <button
            onClick={startSession}
            className="bg-brand-700 text-white rounded px-4 py-2 text-sm hover:bg-brand-800 transition-colors"
          >
            Start coaching session
          </button>
        </div>
      </div>
    )
  }

  if (phase === 'chat') {
    return (
      <div className="flex flex-col h-[calc(100vh-57px)]">
        <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4 max-w-3xl mx-auto w-full">
          {messages.map((m, i) => (
            <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div
                className={`max-w-[75%] rounded-lg px-4 py-3 text-sm whitespace-pre-wrap ${
                  m.role === 'user'
                    ? 'bg-brand-700 text-white'
                    : 'bg-white border border-neutral-200 text-neutral-900'
                }`}
              >
                {m.content}
              </div>
            </div>
          ))}
          {loading && (
            <div className="flex justify-start">
              <div className="bg-white border border-neutral-200 rounded-lg px-4 py-3 text-sm text-neutral-400">
                Thinking…
              </div>
            </div>
          )}
          {error && (
            <div className="text-sm text-red-600 text-center">{error}</div>
          )}
          <div ref={bottomRef} />
        </div>

        <div className="border-t border-neutral-200 bg-white px-6 py-3 max-w-3xl mx-auto w-full">
          <div className="flex gap-2">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !loading) {
                  e.preventDefault()
                  if (input.trim()) send(input.trim())
                }
              }}
              rows={2}
              placeholder="Reply… (Enter to send, Shift+Enter for new line)"
              disabled={loading}
              className="flex-1 border border-neutral-300 rounded px-3 py-2 text-sm resize-none disabled:opacity-50"
            />
            <div className="flex flex-col gap-2">
              <button
                onClick={() => input.trim() && send(input.trim())}
                disabled={loading || !input.trim()}
                className="bg-brand-700 text-white rounded px-3 py-2 text-sm disabled:opacity-40 whitespace-nowrap hover:bg-brand-800 transition-colors"
              >
                Send
              </button>
              <button
                onClick={() => send(input.trim() || 'I am ready for the synthesis.', true)}
                disabled={loading || messages.length < 4}
                className="border border-neutral-300 rounded px-3 py-2 text-xs text-neutral-600 disabled:opacity-40 whitespace-nowrap"
                title="Generate directions, CV drafts, achievements and positioning"
              >
                Synthesise
              </button>
            </div>
          </div>
        </div>
      </div>
    )
  }

  // phase === 'synthesis'
  if (!synthesis) return null
  const slotLabels: Record<string, string> = Object.fromEntries(
    synthesis.directions.map((d) => [d.slot, d.title])
  )

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-8">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-semibold mb-1">Your strategy — review & save</h1>
          <p className="text-sm text-neutral-500">
            Edit the drafts below, then save to your strategy library.
          </p>
        </div>
        <button
          onClick={saveToLibrary}
          disabled={saving}
          className="bg-brand-700 text-white rounded px-4 py-2 text-sm disabled:opacity-40 hover:bg-brand-800 transition-colors"
        >
          {saving ? 'Saving…' : 'Save to strategy library'}
        </button>
      </div>

      {error && <div className="text-sm text-red-600">{error}</div>}

      {/* Directions rationale */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {synthesis.directions.map((d) => (
          <div key={d.slot} className="border border-neutral-200 rounded p-4">
            <div className="text-xs uppercase tracking-wide text-neutral-500 mb-1">{d.slot.replace('_', ' ')}</div>
            <div className="font-medium mb-2">{d.title}</div>
            <p className="text-sm text-neutral-600">{d.rationale}</p>
          </div>
        ))}
      </div>

      {/* CV slot editors */}
      <div>
        <h2 className="text-base font-semibold mb-3">Master CVs</h2>
        <div className="flex gap-2 mb-4">
          {synthesis.directions.map((d) => (
            <button
              key={d.slot}
              onClick={() => setActiveSlot(d.slot)}
              className={`px-3 py-1 rounded text-sm ${
                activeSlot === d.slot
                  ? 'bg-brand-700 text-white'
                  : 'bg-neutral-100 text-neutral-700'
              }`}
            >
              {slotLabels[d.slot] || d.slot}
            </button>
          ))}
        </div>
        {synthesis.directions.map((d) =>
          activeSlot === d.slot ? (
            <MarkdownField
              key={d.slot}
              value={drafts[d.slot] ?? ''}
              onSave={(md) => {
                setDrafts((prev) => ({ ...prev, [d.slot]: md }))
              }}
              height={500}
            />
          ) : null
        )}
      </div>

      {/* Achievements */}
      <div>
        <h2 className="text-base font-semibold mb-3">Achievement library</h2>
        <MarkdownField
          value={drafts.achievements_md ?? ''}
          onSave={(md) => setDrafts((prev) => ({ ...prev, achievements_md: md }))}
          height={400}
        />
      </div>

      {/* Positioning */}
      <div>
        <h2 className="text-base font-semibold mb-3">Positioning</h2>
        <MarkdownField
          value={drafts.positioning_md ?? ''}
          onSave={(md) => setDrafts((prev) => ({ ...prev, positioning_md: md }))}
          height={300}
        />
      </div>

      <div className="flex justify-end pb-8">
        <button
          onClick={saveToLibrary}
          disabled={saving}
          className="bg-brand-700 text-white rounded px-4 py-2 text-sm disabled:opacity-40 hover:bg-brand-800 transition-colors"
        >
          {saving ? 'Saving…' : 'Save to strategy library'}
        </button>
      </div>
    </div>
  )
}
