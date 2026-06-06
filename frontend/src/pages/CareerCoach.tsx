import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { AlertTriangle, Check, Info, Pencil, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import i18n from '../i18n'
import { api } from '../api'
import TipTapField from '../components/TipTapField'
import MarkdownView from '../components/MarkdownView'
import CoachMemoryCard from '../components/CoachMemoryCard'
import CoachStageStrip from '../components/CoachStageStrip'
import SaveInsightButton from '../components/SaveInsightButton'
import { coachErrorFromStream, parseCoachError, type CoachError } from '../lib/coachErrors'
import { streamCoachMessage, streamCoachSynthesis } from '../lib/coachStream'
import type { CareerBase, CoachStage } from '../types'
import { lastAssistantStage } from '../lib/coachStage'
import { Input } from '@/components/ui/input'
import { Alert, AlertDescription } from '@/components/ui/alert'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'

type Phase = 'ready' | 'chat' | 'synthesis'

type Message = {
  role: 'user' | 'assistant'
  content: string
  // GROW stage on assistant turns (migration 0063); optional/pre-0063.
  stage?: CoachStage | null
}

type Direction = {
  slot: string
  title: string
  rationale: string
  cv_md: string
  // Prompt v4 (migration 0137): emitted role config the save-to-library
  // endpoint resolves server-side. Optional — pre-v4 syntheses omit both;
  // not rendered on the review screen.
  role_ids?: string[]
  target_audience?: string
}

type Synthesis = {
  directions: Direction[]
  achievements_md: string
  positioning_md: string
}

// Bucket B B25 — per-session tone preference. NULL on the wire means
// "use the base prompt without an extra directive block" (the default
// balanced behaviour). The three named values map to the
// `_TONE_DIRECTIVES` dict on the backend.
export type CoachTone = 'facilitative' | 'balanced' | 'directive'

type CoachSession = {
  id: string
  phase: Phase
  focus_notes: string
  messages: Message[]
  synthesis: Synthesis | null
  status: string
  // Migration 0062: nullable human-readable handle; seeded server-side
  // from focus_notes[:60] at session create. Editable via PATCH.
  title: string | null
  // Server-derived: stage of the most recent assistant message; null
  // when no assistant turn yet or pre-0063 session.
  current_stage: CoachStage | null
  // B25: per-session tone preference; NULL means base behaviour.
  tone: CoachTone | null
  created_at: string
  updated_at: string
}

const TONE_OPTIONS: CoachTone[] = ['facilitative', 'balanced', 'directive']

type Drafts = Record<string, string>

const MAX_CHARS = 4000
const NEAR_CAP_TURNS = 45  // soft warning before the 50-turn default

function CoachErrorBanner({ error, onStartFresh }: { error: CoachError; onStartFresh?: () => void }) {
  const { t } = useTranslation()
  // Budget-exceeded is informational, not an error. Off-topic and session-cap are advisory.
  const informational = error.kind === 'budget_exceeded'
  const Icon = informational ? Info : AlertTriangle
  return (
    <Alert
      variant={informational ? 'default' : 'destructive'}
      className={cn(
        'mx-auto max-w-2xl',
        error.kind === 'off_topic' && 'bg-attention/20 border-attention/40 text-foreground',
        error.kind === 'budget_exceeded' && 'bg-muted/40 border-hairline text-foreground',
      )}
    >
      <Icon className="h-4 w-4" />
      <AlertDescription className="flex items-center justify-between gap-3">
        <span>{error.message}</span>
        {error.kind === 'session_cap' && onStartFresh && (
          <button onClick={onStartFresh} className="underline font-medium shrink-0">
            {t('careerCoach.startFresh')}
          </button>
        )}
      </AlertDescription>
    </Alert>
  )
}

// relativeTime lives outside React, so it uses the module-level `i18n`
// import rather than useTranslation(). Safe because i18n.init() resolves
// synchronously with bundled resources (see i18n/index.ts).
function relativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 2) return i18n.t('careerCoach.relativeTime.justNow')
  if (mins < 60) return i18n.t('careerCoach.relativeTime.minutesAgo', { count: mins })
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return i18n.t('careerCoach.relativeTime.hoursAgo', { count: hrs })
  return i18n.t('careerCoach.relativeTime.daysAgo', { count: Math.floor(hrs / 24) })
}

export default function CareerCoach() {
  const { t } = useTranslation()
  const [phase, setPhase] = useState<Phase>('ready')
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [resumedAt, setResumedAt] = useState<string | null>(null)
  const [title, setTitle] = useState<string | null>(null)
  const [titleEditing, setTitleEditing] = useState(false)
  const [titleDraft, setTitleDraft] = useState('')
  const [titleSaving, setTitleSaving] = useState(false)
  // B25 — selected tone for the current session. NULL means "balanced
  // base behaviour" (no directive block sent to the LLM); the selector
  // surfaces it as the middle pill so the user has an obvious neutral.
  const [tone, setToneState] = useState<CoachTone | null>(null)
  const [toneSaving, setToneSaving] = useState(false)
  // B25 review follow-up — explicit session status so the tone selector
  // (and any future open-session-only control) gates on a single field
  // rather than inferring from `phase`. Hydrated from every API
  // response that returns a session; reset on start-fresh. The PATCH
  // /tone endpoint 409s on closed sessions; without this gate, a
  // session closed in another tab would show an interactive selector
  // that snaps back on click (optimistic-then-revert).
  const [sessionStatus, setSessionStatus] = useState<string | null>(null)
  // Re-entrancy guard for saveTitle — must be a ref, not state. React
  // batches state updates so two rapid Enter keypresses both read the
  // stale `titleSaving=false` value before the re-render lands, firing
  // two concurrent PATCH calls. A ref is synchronously mutable and the
  // second invocation sees the first's mutation. `titleSaving` state
  // stays for the UI-visible disabled/loading representation.
  const savingTitleRef = useRef(false)
  // Holds the Pencil-button DOM node so we can return focus there
  // when the user cancels the edit (Escape / X / Save). a11y: WCAG
  // 2.1 SC 2.4.3 — focus should return to the trigger, not drop.
  const renameTriggerRef = useRef<HTMLButtonElement>(null)
  // In-flight AbortController for the streaming coach turn. Cancelled
  // on subsequent send, start-fresh, and unmount — the server's
  // is_disconnected check exits the async generator without persisting.
  const streamAbortRef = useRef<AbortController | null>(null)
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
  const [searchParams] = useSearchParams()

  useEffect(() => {
    api.get<CareerBase>('/career-base').then(setCareerBase).catch(() => null)

    api.get<CoachSession>('/coach/sessions/current')
      .then((session) => {
        setSessionId(session.id)
        setNotes(session.focus_notes)
        setMessages(session.messages)
        setResumedAt(session.updated_at)
        setTitle(session.title)
        setToneState(session.tone)
        setSessionStatus(session.status)
        if (session.phase === 'synthesis' && session.synthesis) {
          hydrateSynthesis(session.synthesis)
          setPhase('synthesis')
        } else {
          setPhase('chat')
        }
      })
      .catch(() => {
        // No open session — surface topic-seeding hints from query params.
        // ?hint=cv_configure is set by the empty-slot nudge on the Strategy
        // Library CVs tab and seeds the focus-notes textarea so the coach
        // opens on the right topic.
        //
        // The hint is intentionally scoped to this .catch() branch (no
        // open session): when a session is already open we don't want to
        // overwrite the user's existing focus notes mid-conversation.
        // Treat the hint as one-shot, fired only when the coach is being
        // opened fresh from a Strategy Library entry point.
        const hint = searchParams.get('hint')
        if (hint === 'cv_configure') {
          setNotes(t('careerCoach.hint.cvConfigure'))
        }
      })
  }, [searchParams, t])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  // Cancel any in-flight stream when the page unmounts (route navigation
  // away from /coach). Server-side is_disconnected detection exits the
  // generator cleanly; no partial persist.
  useEffect(() => {
    return () => {
      streamAbortRef.current?.abort()
      streamAbortRef.current = null
    }
  }, [])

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
    // Cancel any in-flight stream from a previous send. Server-side
    // detects the disconnect and exits without persisting; the next
    // stream starts on a clean slate.
    streamAbortRef.current?.abort()
    const controller = new AbortController()
    streamAbortRef.current = controller

    const snapshot = messages
    // Optimistic: append user turn + an empty assistant placeholder
    // that the streaming deltas fill in. The placeholder is hidden
    // by the message-loop guard until the first delta arrives, so
    // the user sees the dots indicator first.
    setMessages([
      ...snapshot,
      { role: 'user', content },
      { role: 'assistant', content: '' },
    ])
    setInput('')
    setLoading(true)

    let firstDelta = true
    try {
      for await (const ev of streamCoachMessage(sid, content, controller.signal)) {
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
              next[next.length - 1] = { ...last, stage: ev.stage }
            }
            return next
          })
        } else if (ev.kind === 'error') {
          // Server didn't persist anything (atomic-on-success). Roll
          // back the optimistic pair, show the banner, and break —
          // see the matching comment in CoachChat.tsx: the missing
          // break is silently incorrect and not catchable by
          // TypeScript.
          setMessages(snapshot)
          setError(coachErrorFromStream(ev))
          break
        }
      }
    } catch (e: unknown) {
      if (controller.signal.aborted) {
        // Cancelled via start-fresh / unmount / new-send. The server
        // exited without persisting; roll back the optimistic pair.
        setMessages(snapshot)
      } else {
        setMessages(snapshot)
        setError(parseCoachError(e))
      }
    } finally {
      setLoading(false)
      if (streamAbortRef.current === controller) {
        streamAbortRef.current = null
      }
    }
  }

  const startSession = async () => {
    setError(null)
    setLoading(true)
    try {
      const session = await api.post<CoachSession>('/coach/sessions', { focus_notes: notes })
      setSessionId(session.id)
      setResumedAt(null)
      setTitle(session.title)
      setToneState(session.tone)
      setSessionStatus(session.status)
      setPhase('chat')
      const opening = notes.trim()
        ? t('careerCoach.openingWithNotes', { notes })
        : t('careerCoach.openingNoNotes')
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
    // 2026-06-01: synthesis is now streamed via SSE (Phase 3). The proxy
    // never times out because real bytes flow throughout the 90-250s Opus
    // call. `delta` events carry partial JSON which we discard — only the
    // final `done` event has the persisted session payload we display.
    // See the seven 2026-06-01 ADRs in docs/13-decisions.md for the
    // structural history this closes.
    //
    // Cancel any prior in-flight stream (e.g. an earlier coach turn the
    // user didn't wait for) before opening this one, and store the new
    // controller in `streamAbortRef` so `doStartFresh` / unmount can
    // abort an in-flight synthesis. Without storing the controller,
    // mid-synthesis "Start fresh" couldn't cancel the Anthropic call
    // (server-side `is_disconnected()` would catch it eventually but only
    // on the next delta — long thinking phases would burn budget).
    streamAbortRef.current?.abort()
    const controller = new AbortController()
    streamAbortRef.current = controller
    try {
      for await (const ev of streamCoachSynthesis<CoachSession>(
        sessionId,
        controller.signal,
      )) {
        if (ev.kind === 'delta') {
          // Discard — synthesis output is JSON, not user-facing prose.
          // Deltas keep the proxy connection alive; nothing to display.
        } else if (ev.kind === 'done') {
          // synthesize transitions the session to status='closed'
          // server-side; keep local state in sync so the open-only
          // controls (tone selector) hide immediately even before
          // navigation away from the chat phase.
          setSessionStatus(ev.session.status)
          if (ev.session.synthesis) {
            hydrateSynthesis(ev.session.synthesis)
            setPhase('synthesis')
          }
        } else if (ev.kind === 'error') {
          setError(coachErrorFromStream(ev))
          break
        }
      }
    } catch (e: unknown) {
      setError(parseCoachError(e))
    } finally {
      setLoading(false)
      // Clear the ref iff it's still pointing at OUR controller — a
      // concurrent `sendMessage` could have replaced it during the
      // synthesis and we mustn't trample on its abort signal.
      if (streamAbortRef.current === controller) {
        streamAbortRef.current = null
      }
    }
  }

  const [confirmFreshOpen, setConfirmFreshOpen] = useState(false)

  const doStartFresh = async () => {
    // Cancel any in-flight stream first — start-fresh throws away
    // the current session including any pending assistant turn.
    streamAbortRef.current?.abort()
    streamAbortRef.current = null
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
    setTitle(null)
    setTitleEditing(false)
    setToneState(null)
    setSessionStatus(null)
    setPhase('ready')
  }

  const beginTitleEdit = () => {
    setTitleDraft(title ?? '')
    setTitleEditing(true)
  }

  const cancelTitleEdit = () => {
    setTitleEditing(false)
    setTitleDraft('')
    // Return focus to the trigger that opened the editor. setTimeout
    // (rather than direct focus()) waits for the next paint when the
    // Pencil button is actually back in the DOM — without it, the
    // button isn't mounted yet at the time focus() runs.
    setTimeout(() => renameTriggerRef.current?.focus(), 0)
  }

  const saveTitle = async () => {
    if (!sessionId) return
    // Synchronous re-entrancy guard — see savingTitleRef comment.
    // The `titleSaving` state can't sit here: it's updated through
    // React's batched re-render and a fast double-Enter sees the
    // stale `false` on both events.
    if (savingTitleRef.current) return
    const trimmed = titleDraft.trim()
    // Mirror the server-side validator: empty / whitespace-only is
    // rejected (422). Catch it client-side too so the toast comes
    // from a single source of truth.
    if (!trimmed) {
      toast.error(t('careerCoach.titleSaveError'))
      return
    }
    savingTitleRef.current = true
    setTitleSaving(true)
    try {
      const session = await api.patch<CoachSession>(
        `/coach/sessions/${sessionId}/title`,
        { title: trimmed },
      )
      setTitle(session.title)
      setTitleEditing(false)
      setTitleDraft('')
      setTimeout(() => renameTriggerRef.current?.focus(), 0)
    } catch {
      toast.error(t('careerCoach.titleSaveError'))
    } finally {
      savingTitleRef.current = false
      setTitleSaving(false)
    }
  }

  // B25 — set the per-session tone. The server persists + the next
  // coach turn picks up the new directive block. We update local state
  // optimistically and revert on failure; the user's next message
  // either way reads the freshly-persisted preference because the
  // backend reads `session.tone` at the top of `send_message`.
  const setTone = async (next: CoachTone | null) => {
    if (!sessionId || toneSaving) return
    if (next === tone) return
    const prev = tone
    setToneState(next)
    setToneSaving(true)
    try {
      await api.patch<CoachSession>(
        `/coach/sessions/${sessionId}/tone`,
        { tone: next },
      )
    } catch {
      setToneState(prev)
      toast.error(t('careerCoach.toneSaveError'))
    } finally {
      setToneSaving(false)
    }
  }

  const startFresh = () => {
    // Confirm before discarding either an active chat with messages or an
    // unsaved synthesis. Both states represent work the user could lose;
    // pre-launch postmortem (Round 5) flagged that the chat path had a
    // dialog but the synthesis path silently reset.
    const inChat = phase === 'chat' && messages.length > 0
    const inUnsavedSynthesis = phase === 'synthesis' && synthesis !== null
    if (inChat || inUnsavedSynthesis) {
      setConfirmFreshOpen(true)
      return
    }
    void doStartFresh()
  }

  const confirmStartFresh = () => {
    setConfirmFreshOpen(false)
    void doStartFresh()
  }

  const saveToLibrary = async () => {
    if (!synthesis || !sessionId) return
    setSaving(true)
    setError(null)
    try {
      // One atomic backend call replaces the previous five parallel PUTs.
      // Server-side it also writes the per-slot role config + composed_at
      // (no instant stale banner) and closes the session (no stuck
      // review view on revisit) — see POST /coach/sessions/{id}/save-to-library.
      const cv_md_by_slot: Record<string, string> = {}
      for (const d of synthesis.directions) {
        cv_md_by_slot[d.slot] = drafts[d.slot] ?? d.cv_md
      }
      await api.post(`/coach/sessions/${sessionId}/save-to-library`, {
        cv_md_by_slot,
        achievements_md: drafts.achievements_md ?? '',
        positioning_md: drafts.positioning_md ?? '',
      })
      // 0138 UX: the redirect lands the user cold on the Strategy Library
      // with the coach-written role config preselected. The toast bridges
      // the handoff (sonner is mounted once in Layout.tsx and survives
      // navigation).
      toast.success(t('careerCoach.synthesis.savedToast'))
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
      <PageContainer size="md">
        <PageHeader title={t('careerCoach.title')} description={t('careerCoach.subtitle')} divider={false} />

        {careerBaseEmpty && (
          <Alert className="mb-5 bg-attention/20 border-attention/40 text-foreground">
            <AlertTriangle className="h-4 w-4 text-attention" />
            <AlertDescription>
              {t('careerCoach.careerBaseEmptyPrefix')}
              <Link to="/career-base" className="font-medium text-primary hover:underline underline-offset-2">{t('careerCoach.careerBaseEmptyLink')}</Link>
              {t('careerCoach.careerBaseEmptySuffix')}
            </AlertDescription>
          </Alert>
        )}

        <Card className="border-hairline shadow-xs">
          <CardContent className="p-6 space-y-5">
            <div className="space-y-2">
              <Label htmlFor="focus-notes" className="text-xs uppercase tracking-wide text-muted-foreground">
                {t('careerCoach.focusNotesLabel')}
              </Label>
              <Textarea
                id="focus-notes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={3}
                placeholder={t('careerCoach.focusNotesPlaceholder')}
              />
            </div>
            <Button
              onClick={startSession}
              disabled={loading || careerBaseEmpty}
              title={careerBaseEmpty ? t('careerCoach.startDisabledTooltip') : undefined}
            >
              {loading ? t('careerCoach.starting') : t('careerCoach.startSession')}
            </Button>
            {error && <CoachErrorBanner error={error} />}
          </CardContent>
        </Card>
      </PageContainer>
    )
  }

  if (phase === 'chat') {
    const turnCount = Math.floor(messages.length / 2)
    const currentStage = lastAssistantStage(messages)
    return (
      <div className="flex flex-col h-[calc(100dvh-57px)] bg-background">
        {resumedAt && (
          <div className="text-xs text-muted-foreground text-center py-1.5 border-b border-hairline bg-muted/30">
            {t('careerCoach.resumedFrom', { time: relativeTime(resumedAt) })}
          </div>
        )}
        {turnCount >= NEAR_CAP_TURNS && (
          <div className="text-xs text-attention text-center py-1.5 border-b border-attention/40 bg-attention/20">
            {t('careerCoach.nearCapWarning')}
          </div>
        )}
        <div className="border-b border-hairline bg-background/82 backdrop-blur-md px-3 sm:px-6 py-2.5">
          <div className="max-w-3xl mx-auto flex items-center justify-between gap-3">
            {titleEditing ? (
              <div className="flex items-center gap-1.5 flex-1">
                <Input
                  value={titleDraft}
                  onChange={(e) => setTitleDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !titleSaving) {
                      e.preventDefault()
                      saveTitle()
                    } else if (e.key === 'Escape') {
                      e.preventDefault()
                      cancelTitleEdit()
                    }
                  }}
                  maxLength={120}
                  autoFocus
                  disabled={titleSaving}
                  className="h-8 text-sm"
                  aria-label={t('careerCoach.renameSession')}
                />
                <Button
                  size="icon"
                  variant="ghost"
                  className="h-8 w-8"
                  onClick={saveTitle}
                  disabled={titleSaving || !titleDraft.trim()}
                  title={t('careerCoach.titleSave')}
                  aria-label={t('careerCoach.titleSave')}
                >
                  <Check className="h-4 w-4" />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  className="h-8 w-8"
                  onClick={cancelTitleEdit}
                  disabled={titleSaving}
                  title={t('careerCoach.titleCancel')}
                  aria-label={t('careerCoach.titleCancel')}
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>
            ) : (
              <div className="flex items-center gap-1.5 min-w-0 flex-1">
                <h1
                  className={cn(
                    'text-sm font-medium truncate',
                    title ? 'text-foreground' : 'text-muted-foreground italic',
                  )}
                >
                  {title || t('careerCoach.untitledSession')}
                </h1>
                <Button
                  ref={renameTriggerRef}
                  size="icon"
                  variant="ghost"
                  className="h-7 w-7 shrink-0 text-muted-foreground hover:text-foreground"
                  onClick={beginTitleEdit}
                  title={t('careerCoach.renameSession')}
                  aria-label={t('careerCoach.renameSession')}
                >
                  <Pencil className="h-3.5 w-3.5" />
                </Button>
              </div>
            )}
            <CoachStageStrip currentStage={currentStage} className="shrink-0" />
          </div>
          {/* B25 — per-session tone selector. Sits as a slim second row
              under the title/stage row so it's discoverable but not
              shouty. Three pills; the middle ('balanced') is the
              functional default (NULL on the wire), so when nothing
              is selected we treat that as the selected pill.
              Hidden when the session is not open — the PATCH /tone
              endpoint 409s on closed sessions, so showing an
              interactive control there is misleading (B25 review
              follow-up). */}
          {sessionStatus === 'open' && (() => {
            // Hoisted above the map so the null-coalesce runs once
            // per render, not three times.
            const effectiveTone: CoachTone = tone ?? 'balanced'
            return (
              <div className="max-w-3xl mx-auto mt-1.5 flex items-center justify-end gap-1.5">
                <span className="text-[11px] text-muted-foreground mr-1">
                  {t('careerCoach.tone.label')}
                </span>
                {TONE_OPTIONS.map((opt) => {
                  const selected = effectiveTone === opt
                  return (
                    <Button
                      key={opt}
                      size="sm"
                      variant={selected ? 'default' : 'outline'}
                      className="h-6 px-2 text-[11px]"
                      disabled={toneSaving}
                      onClick={() => {
                        // Clicking 'balanced' clears to NULL on the
                        // wire so the backend's "no extra block" path
                        // stays the observable default.
                        void setTone(opt === 'balanced' ? null : opt)
                      }}
                      title={t(`careerCoach.tone.${opt}Tooltip`)}
                      aria-label={t(`careerCoach.tone.${opt}Tooltip`)}
                      aria-pressed={selected}
                    >
                      {t(`careerCoach.tone.${opt}`)}
                    </Button>
                  )
                })}
              </div>
            )
          })()}
        </div>
        <div className="flex-1 overflow-y-auto px-3 sm:px-6 py-4 space-y-4 max-w-3xl mx-auto w-full">
          <CoachMemoryCard context="coach" />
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
                'flex items-end gap-1.5',
                m.role === 'user' ? 'justify-end' : 'justify-start',
              )}
            >
              {m.role === 'user' && sessionId && (
                <SaveInsightButton sessionId={sessionId} messageIdx={i} />
              )}
              <div
                className={cn(
                  'max-w-[75%] rounded-lg px-4 py-3 text-sm leading-relaxed',
                  m.role === 'user'
                    ? 'bg-primary text-primary-foreground shadow-xs whitespace-pre-wrap'
                    : 'bg-card border border-hairline text-card-foreground shadow-xs'
                )}
              >
                {/* Parity with CoachChat.tsx (Jun 1 fix that missed this
                    duplicate render path): assistant turns are markdown;
                    user turns stay raw text. pre-wrap moves to the user
                    branch only — combined with prose it double-spaces
                    paragraphs. */}
                {m.role === 'assistant' ? (
                  <MarkdownView
                    value={m.content}
                    className="[&>*:first-child]:mt-0 [&>*:last-child]:mb-0"
                  />
                ) : (
                  m.content
                )}
              </div>
            </div>
            )
          })}
          {loading && (
            <div className="flex justify-start">
              <div className="bg-card border border-hairline rounded-lg px-4 py-3 shadow-xs">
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

        <div className="border-t border-hairline bg-background px-3 sm:px-6 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] max-w-3xl mx-auto w-full">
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
                placeholder={t('careerCoach.chatPlaceholder')}
                disabled={loading}
                className="resize-none"
              />
              <div className={cn(
                'text-xs text-right tabular-nums',
                input.length > MAX_CHARS * 0.9 ? 'text-attention' : 'text-muted-foreground/60'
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
                {t('careerCoach.send')}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={synthesize}
                disabled={loading || messages.length < 4}
                title={t('careerCoach.synthesiseTitle')}
                className="text-xs"
              >
                {t('careerCoach.synthesise')}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={startFresh}
                disabled={loading}
                className="text-xs"
              >
                {t('careerCoach.startFresh')}
              </Button>
            </div>
          </div>
        </div>
        <AlertDialog open={confirmFreshOpen} onOpenChange={setConfirmFreshOpen}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{t('careerCoach.startFresh')}</AlertDialogTitle>
              <AlertDialogDescription>{t('careerCoach.startFreshConfirm')}</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
              <AlertDialogAction onClick={confirmStartFresh}>
                {t('careerCoach.startFresh')}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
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
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-medium tracking-tight mb-1 text-foreground">{t('careerCoach.synthesis.title')}</h1>
          <p className="text-sm text-muted-foreground">{t('careerCoach.synthesis.subtitle')}</p>
        </div>
        <div className="flex gap-2 shrink-0">
          <Button variant="outline" onClick={startFresh}>
            {t('careerCoach.startFresh')}
          </Button>
          <Button onClick={saveToLibrary} disabled={saving}>
            {saving ? t('careerCoach.synthesis.saving') : t('careerCoach.synthesis.save')}
          </Button>
        </div>
      </div>

      {error && <CoachErrorBanner error={error} />}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {synthesis.directions.map((d) => (
          <Card key={d.slot} className="border-hairline shadow-xs">
            <CardHeader className="pb-3">
              <CardDescription className="text-[11px] uppercase tracking-[0.06em] text-muted-foreground">
                {d.slot.replace('_', ' ')}
              </CardDescription>
              <CardTitle className="text-base font-medium tracking-tight">{d.title}</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-muted-foreground leading-relaxed">{d.rationale}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <div>
        <div className="flex items-baseline gap-3 mb-3 flex-wrap">
          <h2 className="text-base font-medium tracking-tight text-foreground">{t('careerCoach.synthesis.masterCvs')}</h2>
          <Link to="/strategy" className="text-xs text-muted-foreground hover:text-primary inline-flex items-center gap-1">
            {t('careerCoach.synthesis.savesToStrategy')} <span aria-hidden>→</span>
          </Link>
        </div>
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
            <TipTapField
              key={d.slot}
              value={drafts[d.slot] ?? ''}
              onSave={(md) => setDrafts((prev) => ({ ...prev, [d.slot]: md }))}
              minHeight="500px"
            />
          ) : null
        )}
      </div>

      <div>
        <div className="flex items-baseline gap-3 mb-3 flex-wrap">
          <h2 className="text-base font-medium tracking-tight text-foreground">{t('careerCoach.synthesis.achievementLibrary')}</h2>
          <Link to="/strategy" className="text-xs text-muted-foreground hover:text-primary inline-flex items-center gap-1">
            {t('careerCoach.synthesis.savesToStrategy')} <span aria-hidden>→</span>
          </Link>
        </div>
        <TipTapField
          value={drafts.achievements_md ?? ''}
          onSave={(md) => setDrafts((prev) => ({ ...prev, achievements_md: md }))}
          minHeight="400px"
        />
      </div>

      <div>
        <div className="flex items-baseline gap-3 mb-3 flex-wrap">
          <h2 className="text-base font-medium tracking-tight text-foreground">{t('careerCoach.synthesis.positioning')}</h2>
          <Link to="/strategy" className="text-xs text-muted-foreground hover:text-primary inline-flex items-center gap-1">
            {t('careerCoach.synthesis.savesToStrategy')} <span aria-hidden>→</span>
          </Link>
        </div>
        <TipTapField
          value={drafts.positioning_md ?? ''}
          onSave={(md) => setDrafts((prev) => ({ ...prev, positioning_md: md }))}
          minHeight="300px"
        />
      </div>

      <div className="flex justify-end pb-8">
        <Button onClick={saveToLibrary} disabled={saving}>
          {saving ? t('careerCoach.synthesis.saving') : t('careerCoach.synthesis.save')}
        </Button>
      </div>

      <AlertDialog open={confirmFreshOpen} onOpenChange={setConfirmFreshOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('careerCoach.startFresh')}</AlertDialogTitle>
            <AlertDialogDescription>{t('careerCoach.startFreshConfirm')}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={confirmStartFresh}>
              {t('careerCoach.startFresh')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
