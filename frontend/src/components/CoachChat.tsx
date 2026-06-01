import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { AlertTriangle, Info } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import { coachErrorFromStream, parseCoachError, type CoachError } from '../lib/coachErrors'
import { streamCoachMessage } from '../lib/coachStream'
import { type CoachStage } from '../types'
import { lastAssistantStage } from '../lib/coachStage'
import CoachStageStrip from './CoachStageStrip'
import MarkdownView from './MarkdownView'
import SaveInsightButton from './SaveInsightButton'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

/** Imperative handle exposed via ref so a parent (FloatingCoach) can
 * cancel an in-flight stream before unmounting / hiding the chat
 * (e.g. drawer close). The handle is stable across renders. */
export type CoachChatHandle = {
  cancelStream: () => void
}

type Message = {
  role: 'user' | 'assistant'
  content: string
  /** GROW stage tag the LLM emitted for this turn (assistant turns
   * only, post-migration 0063). Used by CoachStageStrip via
   * `lastAssistantStage(messages)`. Optional — pre-0063 messages
   * lack the key entirely. */
  stage?: CoachStage | null
  /** True when Anthropic returned stop_reason='max_tokens' on this
   * turn — the assistant text is cut off mid-response. Set only on
   * assistant turns and only by the SSE `done` event. Not persisted
   * server-side today (server keeps the partial content as the
   * canonical turn); on session resume, prior truncated turns
   * appear normally without the notice. Acceptable: the notice is
   * a real-time signal for the in-flight turn, not durable state. */
  truncated?: boolean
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
  context: 'coach' | 'career_base' | 'offer_decision' | 'promotion' | 'negotiation'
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

const CoachChat = forwardRef<CoachChatHandle, Props>(function CoachChat(
  { context, placeholder, openingHint, className, onSessionChange },
  ref,
) {
  const { t } = useTranslation()
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  // `loading` covers the pre-first-delta wait. Once the first delta
  // arrives, the in-flight assistant bubble itself communicates
  // progress; the three-dot indicator hides. `streaming` is true
  // for the whole stream duration; used to disable Send and to
  // signal that an AbortController is live.
  const [loading, setLoading] = useState(false)
  const [streaming, setStreaming] = useState(false)
  const [error, setError] = useState<CoachError | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  // Single in-flight AbortController per CoachChat instance. Created
  // fresh per `send()`; previous controllers are cancelled before a
  // new send fires. Imperative `cancelStream()` (exposed via ref to
  // FloatingCoach) also aborts this controller.
  const abortRef = useRef<AbortController | null>(null)

  useImperativeHandle(
    ref,
    () => ({
      cancelStream: () => {
        abortRef.current?.abort()
        abortRef.current = null
      },
    }),
    [],
  )

  // Cancel any in-flight stream when CoachChat unmounts — the parent
  // navigated away or remounted with a different context. The
  // server's `is_disconnected` check exits the async generator
  // cleanly; nothing persists.
  useEffect(() => {
    return () => {
      abortRef.current?.abort()
      abortRef.current = null
    }
  }, [])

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
    // Cancel any in-flight stream from a previous send before
    // starting the new one. The server detects the disconnect and
    // exits the generator without persisting.
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller

    const snapshot = messages
    // Append optimistic user + empty assistant placeholder. The
    // assistant placeholder fills in as deltas arrive.
    setMessages([
      ...snapshot,
      { role: 'user', content: text },
      { role: 'assistant', content: '' },
    ])
    setInput('')
    setLoading(true)
    setStreaming(true)

    let firstDelta = true
    let sid: string
    try {
      sid = await ensureSession()
    } catch (e) {
      setMessages(snapshot)
      setError(parseCoachError(e))
      setLoading(false)
      setStreaming(false)
      abortRef.current = null
      return
    }

    try {
      for await (const ev of streamCoachMessage(sid, text, controller.signal)) {
        if (ev.kind === 'delta') {
          if (firstDelta) {
            setLoading(false)
            firstDelta = false
          }
          setMessages(prev => {
            const next = [...prev]
            const last = next[next.length - 1]
            if (last && last.role === 'assistant') {
              next[next.length - 1] = { ...last, content: last.content + ev.text }
            }
            return next
          })
        } else if (ev.kind === 'done') {
          setMessages(prev => {
            const next = [...prev]
            const last = next[next.length - 1]
            if (last && last.role === 'assistant') {
              next[next.length - 1] = {
                ...last,
                stage: ev.stage,
                truncated: ev.truncated,
              }
            }
            return next
          })
        } else if (ev.kind === 'error') {
          // Roll back to the pre-send snapshot; the server didn't
          // persist anything (atomic-on-success semantics). `break`
          // is load-bearing: without it, any frame following the
          // error frame would silently re-apply optimistic state
          // by setting messages on the next `delta` iteration.
          // TypeScript can't catch the missing-break; the defect
          // is latent until the producer's error path emits a
          // trailing frame. The defensive habit: rollback then
          // exit the loop, never continue.
          setMessages(snapshot)
          setError(coachErrorFromStream(ev))
          break
        }
      }
    } catch (e) {
      // AbortError from cancel-on-unmount / cancel-on-new-send is
      // expected; don't surface it. Anything else is a network or
      // parse failure — show the same generic banner.
      if (controller.signal.aborted) {
        // Cancelled — leave the snapshot in place is wrong because
        // the optimistic user message is still appended. Roll back
        // so the next send starts from a clean state. The server
        // didn't persist (disconnect detected), so this matches.
        setMessages(snapshot)
      } else {
        setMessages(snapshot)
        setError(parseCoachError(e))
      }
    } finally {
      setLoading(false)
      setStreaming(false)
      if (abortRef.current === controller) {
        abortRef.current = null
      }
    }
  }

  const startFresh = async () => {
    // Cancel any in-flight stream first — start-fresh implies "throw
    // this session away," which includes any pending assistant turn.
    abortRef.current?.abort()
    abortRef.current = null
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
        {messages.map((m, i) => {
          // Suppress the trailing optimistic empty assistant bubble
          // during the pre-first-delta wait — the three-dot indicator
          // below stands in. Once any delta arrives, content becomes
          // non-empty and the bubble re-appears with the live text.
          if (
            m.role === 'assistant' &&
            !m.content &&
            i === messages.length - 1 &&
            loading
          ) {
            return null
          }
          return (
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
                'max-w-[85%] rounded-lg px-3 py-2 text-sm',
                m.role === 'user'
                  ? 'bg-primary text-primary-foreground whitespace-pre-wrap'
                  : 'bg-card border border-border text-card-foreground',
              )}
            >
              {m.role === 'assistant' ? (
                <MarkdownView
                  value={m.content}
                  className="[&>*:first-child]:mt-0 [&>*:last-child]:mb-0"
                />
              ) : (
                m.content
              )}
              {m.role === 'assistant' && m.truncated && (
                <p className="mt-2 pt-2 border-t border-border/50 text-[11px] text-muted-foreground/80 flex items-center gap-1">
                  <Info className="h-3 w-3 shrink-0" />
                  <span>{t('coachChat.truncatedNotice')}</span>
                </p>
              )}
            </div>
          </div>
          )
        })}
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
              if (e.key === 'Enter' && !e.shiftKey && !streaming) {
                e.preventDefault()
                if (input.trim()) send(input.trim())
              }
            }}
            rows={2}
            maxLength={MAX_CHARS}
            placeholder={placeholder ?? t('coachChat.placeholderDefault')}
            disabled={streaming}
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
          disabled={streaming || !input.trim()}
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
})

export default CoachChat
