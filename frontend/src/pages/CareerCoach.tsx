import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AlertTriangle, Info } from 'lucide-react'
import { api, ApiError } from '../api'
import MarkdownField from '../components/MarkdownField'
import type { CareerBase } from '../types'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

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

type CoachSession = {
  id: string
  phase: Phase
  focus_notes: string
  messages: Message[]
  synthesis: Synthesis | null
  status: string
  created_at: string
  updated_at: string
}

type Drafts = Record<string, string>

type CoachErrorKind = 'off_topic' | 'session_cap' | 'budget_exceeded' | 'too_long' | 'insufficient_depth' | 'generic'

type CoachError = { kind: CoachErrorKind; message: string }

const MAX_CHARS = 4000
const NEAR_CAP_TURNS = 45  // soft warning before the 50-turn default

function CoachErrorBanner({ error, onStartFresh }: { error: CoachError; onStartFresh?: () => void }) {
  // Budget-exceeded is informational, not an error. Off-topic and session-cap are advisory.
  const informational = error.kind === 'budget_exceeded'
  const Icon = informational ? Info : AlertTriangle
  return (
    <Alert
      variant={informational ? 'default' : 'destructive'}
      className={cn(
        'mx-auto max-w-2xl',
        error.kind === 'off_topic' && 'bg-amber-50 dark:bg-amber-950/30 border-amber-300 dark:border-amber-900 text-amber-900 dark:text-amber-200',
        error.kind === 'budget_exceeded' && 'bg-muted/40 border-border text-foreground',
      )}
    >
      <Icon className="h-4 w-4" />
      <AlertDescription className="flex items-center justify-between gap-3">
        <span>{error.message}</span>
        {error.kind === 'session_cap' && onStartFresh && (
          <button onClick={onStartFresh} className="underline font-medium shrink-0">
            Start fresh
          </button>
        )}
      </AlertDescription>
    </Alert>
  )
}

function parseCoachError(e: unknown): CoachError {
  if (e instanceof ApiError) {
    const detail = e.detail as { code?: string; message?: string } | undefined
    if (e.status === 429 && detail?.code === 'session_cap') {
      return { kind: 'session_cap', message: detail.message ?? 'Session limit reached.' }
    }
    if (e.status === 429 && detail?.code === 'budget_exceeded') {
      return { kind: 'budget_exceeded', message: detail.message ?? 'Daily limit reached.' }
    }
    if (e.status === 422 && detail?.code === 'off_topic') {
      return { kind: 'off_topic', message: detail.message ?? 'Off-topic.' }
    }
    if (e.status === 400 && detail?.code === 'insufficient_depth') {
      return { kind: 'insufficient_depth', message: detail.message ?? 'Keep chatting before synthesis.' }
    }
    if (e.status === 422) {
      return { kind: 'too_long', message: 'Message too long. Please shorten and retry.' }
    }
  }
  return { kind: 'generic', message: e instanceof Error ? e.message : 'Something went wrong' }
}

function relativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 2) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  return `${Math.floor(hrs / 24)}d ago`
}

export default function CareerCoach() {
  const [phase, setPhase] = useState<Phase>('ready')
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [resumedAt, setResumedAt] = useState<string | null>(null)
  const [careerBase, setCareerBase] = useState<CareerBase | null>(null)
  const [notes, setNotes] = useState('')
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [synthesis, setSynthesis] = useState<Synthesis | null>(null)
  const [drafts, setDrafts] = useState<Drafts>({})
  const [activeSlot, setActiveSlot] = useState<string>('slot_1')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<CoachError | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()

  useEffect(() => {
    api.get<CareerBase>('/career-base').then(setCareerBase).catch(() => null)

    api.get<CoachSession>('/coach/sessions/current')
      .then((session) => {
        setSessionId(session.id)
        setNotes(session.focus_notes)
        setMessages(session.messages)
        setResumedAt(session.updated_at)
        if (session.phase === 'synthesis' && session.synthesis) {
          hydrateSynthesis(session.synthesis)
          setPhase('synthesis')
        } else {
          setPhase('chat')
        }
      })
      .catch(() => null)
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  function hydrateSynthesis(s: Synthesis) {
    setSynthesis(s)
    const d: Drafts = {
      achievements_md: s.achievements_md,
      positioning_md: s.positioning_md,
    }
    for (const dir of s.directions) d[dir.slot] = dir.cv_md
    setDrafts(d)
    setActiveSlot(s.directions[0]?.slot ?? 'slot_1')
  }

  const sendMessage = async (sid: string, content: string) => {
    setError(null)
    const snapshot = messages
    setMessages([...snapshot, { role: 'user', content }])
    setInput('')
    setLoading(true)
    try {
      const session = await api.post<CoachSession>(`/coach/sessions/${sid}/message`, { content })
      setMessages(session.messages)
    } catch (e: unknown) {
      // Roll back the optimistic user message — server never accepted it
      setMessages(snapshot)
      setError(parseCoachError(e))
    } finally {
      setLoading(false)
    }
  }

  const startSession = async () => {
    setError(null)
    setLoading(true)
    try {
      const session = await api.post<CoachSession>('/coach/sessions', { focus_notes: notes })
      setSessionId(session.id)
      setResumedAt(null)
      setPhase('chat')
      const opening = notes.trim()
        ? `I'd like to work on my career strategy. Additional context: ${notes}`
        : `I'd like to work on my career strategy.`
      await sendMessage(session.id, opening)
    } catch (e: unknown) {
      setError(parseCoachError(e))
      setLoading(false)
    }
  }

  const synthesize = async () => {
    if (!sessionId) return
    setError(null)
    setLoading(true)
    try {
      const session = await api.post<CoachSession>(`/coach/sessions/${sessionId}/synthesize`, {})
      if (session.synthesis) {
        hydrateSynthesis(session.synthesis)
        setPhase('synthesis')
      }
    } catch (e: unknown) {
      setError(parseCoachError(e))
    } finally {
      setLoading(false)
    }
  }

  const startFresh = async () => {
    const inChat = phase === 'chat' && messages.length > 0
    if (inChat) {
      if (!window.confirm('End this session and start over?')) return
    }
    if (sessionId) {
      await api.post(`/coach/sessions/${sessionId}/close`, {}).catch(() => null)
    }
    setSessionId(null)
    setResumedAt(null)
    setMessages([])
    setNotes('')
    setSynthesis(null)
    setDrafts({})
    setError(null)
    setPhase('ready')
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
      setError(parseCoachError(e))
    } finally {
      setSaving(false)
    }
  }

  const careerBaseEmpty = !careerBase?.content_md?.trim()

  if (phase === 'ready') {
    return (
      <div className="p-6 max-w-3xl mx-auto">
        <h1 className="text-2xl font-semibold mb-1 text-foreground">Career Coach</h1>
        <p className="text-sm text-muted-foreground mb-6">
          A guided coaching session to understand what you want from your career and build your strategy library.
          The coach reads your Career Base automatically.
        </p>

        {careerBaseEmpty && (
          <Alert className="mb-5 bg-amber-50 dark:bg-amber-950/30 border-amber-200 dark:border-amber-900 text-amber-900 dark:text-amber-200">
            <AlertTriangle className="h-4 w-4" />
            <AlertDescription>
              Your Career Base is empty — the coach will have limited context.{' '}
              <Link to="/career-base" className="underline font-medium">Add your career history first</Link>{' '}
              for a much better session.
            </AlertDescription>
          </Alert>
        )}

        <Card>
          <CardContent className="p-6 space-y-4">
            <div className="space-y-2">
              <Label htmlFor="focus-notes" className="text-xs uppercase tracking-wide text-muted-foreground">
                Anything specific you want to focus on? (optional)
              </Label>
              <Textarea
                id="focus-notes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={3}
                placeholder="E.g. I am relocating to Berlin, I want to move away from slide-heavy strategy work…"
              />
            </div>
            <Button onClick={startSession} disabled={loading}>
              {loading ? 'Starting…' : 'Start coaching session'}
            </Button>
            {error && <CoachErrorBanner error={error} />}
          </CardContent>
        </Card>
      </div>
    )
  }

  if (phase === 'chat') {
    const turnCount = Math.floor(messages.length / 2)
    return (
      <div className="flex flex-col h-[calc(100vh-57px)] bg-background">
        {resumedAt && (
          <div className="text-xs text-muted-foreground text-center py-1.5 border-b border-border bg-muted/30">
            Resumed from {relativeTime(resumedAt)}
          </div>
        )}
        {turnCount >= NEAR_CAP_TURNS && (
          <div className="text-xs text-amber-700 dark:text-amber-400 text-center py-1.5 border-b border-amber-200 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/30">
            You're approaching this session's turn limit. Consider starting fresh after this exchange.
          </div>
        )}
        <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4 max-w-3xl mx-auto w-full">
          {messages.map((m, i) => (
            <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div
                className={cn(
                  'max-w-[75%] rounded-lg px-4 py-3 text-sm whitespace-pre-wrap',
                  m.role === 'user'
                    ? 'bg-primary text-primary-foreground'
                    : 'bg-card border border-border text-card-foreground'
                )}
              >
                {m.content}
              </div>
            </div>
          ))}
          {loading && (
            <div className="flex justify-start">
              <div className="bg-card border border-border rounded-lg px-4 py-3">
                <span className="flex gap-1">
                  <span className="w-1.5 h-1.5 rounded-full bg-muted-foreground animate-bounce [animation-delay:0ms]" />
                  <span className="w-1.5 h-1.5 rounded-full bg-muted-foreground animate-bounce [animation-delay:150ms]" />
                  <span className="w-1.5 h-1.5 rounded-full bg-muted-foreground animate-bounce [animation-delay:300ms]" />
                </span>
              </div>
            </div>
          )}
          {error && <CoachErrorBanner error={error} onStartFresh={startFresh} />}
          <div ref={bottomRef} />
        </div>

        <div className="border-t border-border bg-background px-6 py-3 max-w-3xl mx-auto w-full">
          <div className="flex gap-2">
            <div className="flex-1 flex flex-col gap-1">
              <Textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey && !loading && sessionId) {
                    e.preventDefault()
                    if (input.trim()) sendMessage(sessionId, input.trim())
                  }
                }}
                rows={2}
                maxLength={MAX_CHARS}
                placeholder="Reply… (Enter to send, Shift+Enter for new line)"
                disabled={loading}
                className="resize-none"
              />
              <div className={cn(
                'text-xs text-right tabular-nums',
                input.length > MAX_CHARS * 0.9 ? 'text-amber-600 dark:text-amber-400' : 'text-muted-foreground/60'
              )}>
                {input.length} / {MAX_CHARS}
              </div>
            </div>
            <div className="flex flex-col gap-2">
              <Button
                onClick={() => sessionId && input.trim() && sendMessage(sessionId, input.trim())}
                disabled={loading || !input.trim() || !sessionId}
                size="sm"
              >
                Send
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={synthesize}
                disabled={loading || messages.length < 4}
                title="Generate directions, CV drafts, achievements and positioning"
                className="text-xs"
              >
                Synthesise
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={startFresh}
                disabled={loading}
                className="text-xs"
              >
                Start fresh
              </Button>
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
          <h1 className="text-2xl font-semibold mb-1 text-foreground">Your strategy — review & save</h1>
          <p className="text-sm text-muted-foreground">
            Edit the drafts below, then save to your strategy library.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={startFresh}>
            Start fresh
          </Button>
          <Button onClick={saveToLibrary} disabled={saving}>
            {saving ? 'Saving…' : 'Save to strategy library'}
          </Button>
        </div>
      </div>

      {error && <CoachErrorBanner error={error} />}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {synthesis.directions.map((d) => (
          <Card key={d.slot}>
            <CardHeader className="pb-3">
              <CardDescription className="text-xs uppercase tracking-wide">
                {d.slot.replace('_', ' ')}
              </CardDescription>
              <CardTitle className="text-base">{d.title}</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-muted-foreground">{d.rationale}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <div>
        <h2 className="text-base font-semibold mb-3 text-foreground">Master CVs</h2>
        <div className="flex gap-2 mb-4 flex-wrap">
          {synthesis.directions.map((d) => (
            <Button
              key={d.slot}
              variant={activeSlot === d.slot ? 'default' : 'secondary'}
              size="sm"
              onClick={() => setActiveSlot(d.slot)}
            >
              {slotLabels[d.slot] || d.slot}
            </Button>
          ))}
        </div>
        {synthesis.directions.map((d) =>
          activeSlot === d.slot ? (
            <MarkdownField
              key={d.slot}
              value={drafts[d.slot] ?? ''}
              onSave={(md) => setDrafts((prev) => ({ ...prev, [d.slot]: md }))}
              height={500}
            />
          ) : null
        )}
      </div>

      <div>
        <h2 className="text-base font-semibold mb-3 text-foreground">Achievement library</h2>
        <MarkdownField
          value={drafts.achievements_md ?? ''}
          onSave={(md) => setDrafts((prev) => ({ ...prev, achievements_md: md }))}
          height={400}
        />
      </div>

      <div>
        <h2 className="text-base font-semibold mb-3 text-foreground">Positioning</h2>
        <MarkdownField
          value={drafts.positioning_md ?? ''}
          onSave={(md) => setDrafts((prev) => ({ ...prev, positioning_md: md }))}
          height={300}
        />
      </div>

      <div className="flex justify-end pb-8">
        <Button onClick={saveToLibrary} disabled={saving}>
          {saving ? 'Saving…' : 'Save to strategy library'}
        </Button>
      </div>
    </div>
  )
}
