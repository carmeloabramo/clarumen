import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, Info } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import { parseCoachError, type CoachError } from '../lib/coachErrors'
import { type CoachStage } from '../types'
import { lastAssistantStage } from '../lib/coachStage'
import CoachStageStrip from './CoachStageStrip'
import SaveInsightButton from './SaveInsightButton'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

type Message = {
  role: 'user' | 'assistant'
  content: string
  /** GROW stage tag the LLM emitted for this turn (assistant turns
   * only, post-migration 0063). Used by CoachStageStrip via
   * `lastAssistantStage(messages)`. Optional — pre-0063 messages
   * lack the key entirely. */
  stage?: CoachStage | null
}

type CoachSession = {
  id: string
  phase: string
  messages: Message[]
  context: string
  status: string
}

type Props = {
  /** Backend context — drives prompt addendum + session isolation. */
  context: 'coach' | 'career_base' | 'offer_decision' | 'promotion'
  /** Optional placeholder when chat is empty. Defaults to "Ask the coach…". */
  placeholder?: string
  /** Optional opening assistant message shown before the user has sent anything.
   * Not persisted — purely a UX hint that vanishes once a real session exists. */
  openingHint?: string
  className?: string
  /** Notifies the parent whenever the active session id changes (resume, lazy
   * create, start fresh). Lets a host component fire side effects keyed to the
   * session — for example POST /coach/sessions/{id}/extract on drawer close. */
  onSessionChange?: (sessionId: string | null, userTurnCount: number) => void
}

const MAX_CHARS = 4000

function CoachErrorBanner({
  error,
  onStartFresh,
}: {
  error: CoachError
  onStartFresh?: () => void
}) {
  const { t } = useTranslation()
  const informational = error.kind === 'budget_exceeded'
  const Icon = informational ? Info : AlertTriangle
  return (
    <Alert
      variant={informational ? 'default' : 'destructive'}
      className={cn(
        error.kind === 'off_topic' &&
          'bg-amber-50 dark:bg-amber-950/30 border-amber-300 dark:border-amber-900 text-amber-900 dark:text-amber-200',
        error.kind === 'budget_exceeded' && 'bg-muted/40 border-border text-foreground',
      )}
    >
      <Icon className="h-4 w-4" />
      <AlertDescription className="flex items-center justify-between gap-3">
        <span>{error.message}</span>
        {error.kind === 'session_cap' && onStartFresh && (
          <button onClick={onStartFresh} className="underline font-medium shrink-0">
            {t('coachChat.startFresh')}
          </button>
        )}
      </AlertDescription>
    </Alert>
  )
}

export default function CoachChat({ context, placeholder, openingHint, className, onSessionChange }: Props) {
  const { t } = useTranslation()
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<CoachError | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const scrollRef = useRef<HTMLDivElement>(null)

  // Resume any open session for this context; otherwise lazy-create on first send
  useEffect(() => {
    api
      .get<CoachSession>(`/coach/sessions/current?context=${context}`)
      .then(s => {
        setSessionId(s.id)
        setMessages(s.messages)
      })
      .catch(e => {
        // 404 = no open session yet, that's fine. Anything else is a real
        // problem (auth expired, server down) and shouldn't be silenced —
        // surface it as a generic error so the user knows the panel isn't
        // healthy before they start typing.
        if (e instanceof ApiError && e.status === 404) return
        setError(parseCoachError(e))
      })
  }, [context])

  // Only auto-scroll if the user is already near the bottom — otherwise an
  // incoming message would yank them away from older content they're reading.
  useEffect(() => {
    const el = scrollRef.current
    if (!el) return
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
    if (distanceFromBottom < 80) {
      bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [messages, loading])

  // Notify the host whenever the (sessionId, userTurnCount) pair changes so
  // it can decide whether to fire post-conversation side effects like the
  // coach extractor. Counting user turns specifically (not total messages)
  // matches the extractor's MIN_USER_TURNS threshold.
  useEffect(() => {
    if (!onSessionChange) return
    const userTurns = messages.filter(m => m.role === 'user').length
    onSessionChange(sessionId, userTurns)
  }, [sessionId, messages, onSessionChange])

  const ensureSession = async (): Promise<string> => {
    if (sessionId) return sessionId
    const s = await api.post<CoachSession>('/coach/sessions', { context })
    setSessionId(s.id)
    return s.id
  }

  const send = async (text: string) => {
    setError(null)
    const snapshot = messages
    setMessages([...snapshot, { role: 'user', content: text }])
    setInput('')
    setLoading(true)
    try {
      const sid = await ensureSession()
      const s = await api.post<CoachSession>(`/coach/sessions/${sid}/message`, { content: text })
      setMessages(s.messages)
    } catch (e) {
      setMessages(snapshot)
      setError(parseCoachError(e))
    } finally {
      setLoading(false)
    }
  }

  const startFresh = async () => {
    if (sessionId) {
      await api.post(`/coach/sessions/${sessionId}/close`, {}).catch(() => null)
    }
    setSessionId(null)
    setMessages([])
    setError(null)
  }

  const empty = messages.length === 0 && !loading
  const currentStage = lastAssistantStage(messages)

  return (
    <div className={cn('flex flex-col h-full', className)}>
      {!empty && (
        <div className="border-b border-border px-4 py-2 bg-background/60 backdrop-blur-sm">
          <CoachStageStrip currentStage={currentStage} />
        </div>
      )}
      <div ref={scrollRef} className="flex-1 overflow-y-auto p-4 space-y-3">
        {empty && openingHint && (
          <div className="bg-muted/40 border border-border rounded-lg px-3 py-2 text-sm text-muted-foreground">
            {openingHint}
          </div>
        )}
        {empty && (
          <p className="text-[11px] text-muted-foreground/70 px-1">
            {t('coachChat.privacyNote')}
          </p>
        )}
        {messages.map((m, i) => (
          <div
            key={i}
            className={cn(
              'flex items-end gap-1',
              m.role === 'user' ? 'justify-end' : 'justify-start',
            )}
          >
            {/* Bookmark only on user turns AND only after the session
                is persisted server-side (sessionId set). Pre-persist
                user turns can't be saved — the index would refer to
                a row that doesn't exist yet. */}
            {m.role === 'user' && sessionId && (
              <SaveInsightButton sessionId={sessionId} messageIdx={i} />
            )}
            <div
              className={cn(
                'max-w-[85%] rounded-lg px-3 py-2 text-sm whitespace-pre-wrap',
                m.role === 'user'
                  ? 'bg-primary text-primary-foreground'
                  : 'bg-card border border-border text-card-foreground',
              )}
            >
              {m.content}
            </div>
          </div>
        ))}
        {loading && (
          <div className="flex justify-start">
            <div className="bg-card border border-border rounded-lg px-3 py-2">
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

      <div className="border-t border-border p-3 flex flex-col sm:flex-row gap-2">
        <div className="relative flex-1">
          <Textarea
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter' && !e.shiftKey && !loading) {
                e.preventDefault()
                if (input.trim()) send(input.trim())
              }
            }}
            rows={2}
            maxLength={MAX_CHARS}
            placeholder={placeholder ?? t('coachChat.placeholderDefault')}
            disabled={loading}
            className="resize-none w-full pr-16"
          />
          {input.length > MAX_CHARS * 0.5 && (
            <div
              className={cn(
                'pointer-events-none absolute bottom-1.5 right-2 text-[10px] tabular-nums',
                input.length > MAX_CHARS * 0.9
                  ? 'text-amber-600 dark:text-amber-400'
                  : 'text-muted-foreground/60',
              )}
            >
              {input.length} / {MAX_CHARS}
            </div>
          )}
        </div>
        <Button
          size="sm"
          onClick={() => input.trim() && send(input.trim())}
          disabled={loading || !input.trim()}
          className="w-full sm:w-auto"
        >
          {t('coachChat.send')}
        </Button>
      </div>

      <div className="px-3 pt-1 pb-[max(0.5rem,env(safe-area-inset-bottom))] text-[10px] text-muted-foreground/70 text-center">
        {t('coachChat.helplineFooterPrefix')}{' '}
        <a
          href="https://findahelpline.com"
          target="_blank"
          rel="noreferrer noopener"
          className="underline hover:text-foreground"
        >
          findahelpline.com
        </a>
      </div>
    </div>
  )
}
