import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import { coachErrorFromStream, parseCoachError, type CoachError } from '../lib/coachErrors'
import { streamCoachMessage } from '../lib/coachStream'
import { lastAssistantStage } from '../lib/coachStage'
import AiDisclosureFooter from './AiDisclosureFooter'
import CoachStageStrip from './CoachStageStrip'
import CoachErrorBanner from './CoachErrorBanner'
import CoachMemoryCard from './CoachMemoryCard'
import CoachMessageList, { type CoachChatMessage } from './CoachMessageList'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

/** Imperative handle exposed via ref so a parent (FloatingCoach) can
 * cancel an in-flight stream before unmounting / hiding the chat
 * (e.g. drawer close). The handle is stable across renders. */
export type CoachChatHandle = {
  cancelStream: () => void
}

// Shared with the /coach page — field docs live on CoachChatMessage in
// CoachMessageList.tsx (extracted 2026-06-06 bubble-UI consolidation).
type Message = CoachChatMessage

type CoachSession = {
  id: string
  phase: string
  messages: Message[]
  context: string
  status: string
}

type Props = {
  /** Backend context — drives prompt addendum + session isolation. */
  context: 'coach' | 'career_base' | 'offer_decision' | 'promotion' | 'negotiation' | 'role_fit'
  /** When supplied, CoachChat adopts this session directly — loads it via
   * GET /coach/sessions/{id} and skips the GET …/current rediscovery poll
   * and the lazy-create path entirely. Used by RoleFitView to hand off the
   * pre-seeded session created in AssessmentView before navigation. When
   * absent, behaviour is unchanged (current-poll + lazy-create). */
  initialSessionId?: string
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
  /** A message to send for the user once the session lookup settles, so the
   * coach knows what they clicked on even when it resumes an ongoing
   * conversation (`openingHint` is display-only and hidden by then). The
   * parent clears it in `onQueuedMessageTaken`, or a remount sends it again. */
  queuedMessage?: string
  onQueuedMessageTaken?: () => void
}

const MAX_CHARS = 4000

const CoachChat = forwardRef<CoachChatHandle, Props>(function CoachChat(
  { context, initialSessionId, placeholder, openingHint, className, onSessionChange, queuedMessage, onQueuedMessageTaken },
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
  // True once the bootstrap lookup below has settled with a usable answer
  // (a session, or a clean 404). Sending earlier could open a second session.
  const [ready, setReady] = useState(false)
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

  // Session bootstrap:
  //   - initialSessionId supplied → load that session directly and skip the
  //     current-poll entirely. The session was pre-created by the caller
  //     (e.g. AssessmentView seeding a role_fit session with focus_notes)
  //     so we must adopt it rather than discovering/creating a second one.
  //   - No initialSessionId → resume any open session for this context via
  //     GET …/current; if 404, lazy-create on first send (existing behaviour
  //     relied on by offer_decision / promotion / negotiation).
  useEffect(() => {
    if (initialSessionId) {
      api
        .get<CoachSession>(`/coach/sessions/${initialSessionId}`)
        .then(s => {
          setSessionId(s.id)
          setMessages(s.messages)
          setReady(true)
        })
        .catch(e => {
          setError(parseCoachError(e))
        })
    } else {
      api
        .get<CoachSession>(`/coach/sessions/current?context=${context}`)
        .then(s => {
          setSessionId(s.id)
          setMessages(s.messages)
          setReady(true)
        })
        .catch(e => {
          // 404 = no open session yet, that's fine. Anything else is a real
          // problem (auth expired, server down) and shouldn't be silenced —
          // surface it as a generic error so the user knows the panel isn't
          // healthy before they start typing.
          if (e instanceof ApiError && e.status === 404) {
            setReady(true)
            return
          }
          setError(parseCoachError(e))
        })
    }
  }, [context, initialSessionId])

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

  /** Resolves false when the message was not delivered. */
  const send = async (text: string): Promise<boolean> => {
    let delivered = true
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
      return false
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
          delivered = false
          setMessages(snapshot)
          setError(coachErrorFromStream(ev))
          break
        }
      }
    } catch (e) {
      delivered = false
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
    return delivered
  }

  // Send the queued message once. `streaming` guards a turn already running.
  useEffect(() => {
    if (!queuedMessage || !ready || streaming) return
    const text = queuedMessage
    onQueuedMessageTaken?.()
    void send(text).then(ok => {
      // Keep the words if the send failed, so the user can retry.
      if (!ok) setInput(prev => prev || text)
    })
    // `send` is recreated each render; the message itself is the trigger.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queuedMessage, ready, streaming])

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
        {/* P1 "one coach": memory was previously visible only on /coach —
            the other five surfaces accumulated digests the user could never
            see. First child of the scroll area so it scrolls away naturally
            and never eats fixed chat height in the h-[60vh] embedded hosts
            or the 28rem drawer. Renders null on error, a dashed empty card
            before the first close. */}
        <CoachMemoryCard context={context} />
        {empty && openingHint && (
          <div className="bg-muted/40 border border-border rounded-lg px-3 py-2 text-sm text-muted-foreground">
            {openingHint}
          </div>
        )}
        {empty && (
          <p className="text-[11px] text-muted-foreground px-1">
            {t('coachChat.privacyNote')}
          </p>
        )}
        <CoachMessageList
          messages={messages}
          loading={loading}
          sessionId={sessionId}
          compact
          onContinue={() => send(t('coachChat.continueMessage'))}
        />
        {error && <CoachErrorBanner error={error} onStartFresh={startFresh} />}
        <div ref={bottomRef} />
      </div>

      <div className="border-t border-border p-3 flex flex-col sm:flex-row gap-2 bg-card">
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
                  : 'text-faint',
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

      {/* Article 50(1) EU AI Act — persistent (not just empty-state, unlike
          privacyNote above), so it's visible throughout the conversation,
          not only before the first message. Shared component since the
          Art. 50 remediation pass. */}
      <AiDisclosureFooter className="px-3 pt-1 pb-[max(0.5rem,env(safe-area-inset-bottom))]" />
    </div>
  )
})

export default CoachChat
