import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { Check, Info, Pencil, RotateCcw, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api } from '../api'
import { relativeTime } from '../lib/relativeTime'
import AiDisclosureFooter from '../components/AiDisclosureFooter'
import TipTapField from '../components/TipTapField'
import CoachErrorBanner from '../components/CoachErrorBanner'
import CoachMessageList, { type CoachChatMessage } from '../components/CoachMessageList'
import CoachMemoryCard from '../components/CoachMemoryCard'
import SynthesisProgress, { type SynthesisPhase } from '../components/SynthesisProgress'
import CoachProposalsPill from '../components/CoachProposalsPill'
import CoachProposalsReview from '../components/CoachProposalsReview'
import CoachSessionHistory from '../components/CoachSessionHistory'
import CoachStageStrip from '../components/CoachStageStrip'
import CoachSynthesisOffer from '../components/CoachSynthesisOffer'
import CoachDirectionsMessage from '../components/CoachDirectionsMessage'
import { ProgramCardsSection } from '../components/ProgramCards'
import { useCoachProposals } from '../hooks/useCoachProposals'
import { useSurfaceView } from '../hooks/useSurfaceView'
import SynthesisReplaceNotice from '../components/SynthesisReplaceNotice'
import { coachErrorFromStream, parseCoachError, type CoachError } from '../lib/coachErrors'
import { streamCoachMessage, streamCoachSynthesis } from '../lib/coachStream'
import type { CareerBase, CoachStage, MasterCV } from '../types'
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

// Shared with CoachChat — field docs live on CoachChatMessage in
// components/CoachMessageList.tsx (2026-06-06 bubble-UI consolidation).
type Message = CoachChatMessage

type Direction = {
  slot: string
  title: string
  rationale: string
  // Absent since coach_synthesis v7 (0253): the CV composer writes each CV
  // after save. Pre-v7 sessions still carry one, edited and saved as before.
  cv_md?: string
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
// Mirrors FloatingCoach's gate: below two user turns the extractor
// backend returns [] anyway (agents/coach_extractor.py MIN_USER_TURNS),
// so skip the round-trip.
const MIN_EXTRACT_USER_TURNS = 2

// CoachErrorBanner moved to components/CoachErrorBanner.tsx (shared with
// CoachChat); call sites pass className="mx-auto max-w-2xl" for the
// page-width layout this local copy used to bake in.

// The Art. 50 disclosure + helpline footer moved to the shared
// components/AiDisclosureFooter.tsx (Art. 50 remediation pass) — all
// three phases of this page render it now, including synthesis.

// relativeTime moved to lib/relativeTime.ts (P1) — the session-history
// surfaces share it now.

export default function CareerCoach() {
  const { t } = useTranslation()
  useSurfaceView('coach')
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
  // True only during the synthesis stream. Kept separate from `loading`
  // (which also covers 2s chat turns) so the 90-250s Opus call renders an
  // honest "this takes a few minutes" card instead of the same three
  // typing dots as a normal reply.
  const [synthesizing, setSynthesizing] = useState(false)
  // Progress signals for the 90-250s synthesis call. `phase` flips on the first
  // SSE delta — deltas were already arriving and being discarded, so this is a
  // free liveness signal. See components/SynthesisProgress.tsx.
  const [synthesisPhase, setSynthesisPhase] = useState<SynthesisPhase>('analysing')
  const [synthesisStartedAt, setSynthesisStartedAt] = useState(0)
  const [synthesis, setSynthesis] = useState<Synthesis | null>(null)
  const [drafts, setDrafts] = useState<Drafts>({})
  const [activeSlot, setActiveSlot] = useState<string>('slot_1')
  const [saving, setSaving] = useState(false)
  // Post-save CV composition (coach_synthesis v7): 1-based index of the CV
  // being written, null when idle.
  const [composeStep, setComposeStep] = useState<{ current: number; total: number } | null>(null)
  const [error, setError] = useState<CoachError | null>(null)
  // Inline "ready to synthesise" offer — dismissed per session (in-memory; a
  // resumed session re-offers, which is fine). Sticky once dismissed; the side
  // Synthesise button remains as the backstop.
  const [offerDismissed, setOfferDismissed] = useState(false)
  // Playback mode (Admin -> Settings, migration 0273): the coach decides when
  // to reflect back directions; the synthesis then starts without a click and
  // shows in the chat, which stays open. Off = the offer card + side button.
  // null = not loaded yet: render neither the old controls nor playback ones.
  const [playbackMode, setPlaybackMode] = useState<boolean | null>(null)
  // Set when an automatic playback failed for a reason a retry can fix.
  const [playbackRetryable, setPlaybackRetryable] = useState(false)
  // Current library content, fetched when the synthesis review screen appears,
  // so we can warn the user about (and let them view) what Save will overwrite.
  // save-to-library replaces each targeted slot + the singleton achievements /
  // positioning docs; this surfaces that instead of silently clobbering.
  const [existingCvBySlot, setExistingCvBySlot] = useState<Record<string, string>>({})
  const [existingAchievements, setExistingAchievements] = useState('')
  const [existingPositioning, setExistingPositioning] = useState('')
  const [existingLoaded, setExistingLoaded] = useState(false)
  const [confirmSaveOpen, setConfirmSaveOpen] = useState(false)
  // P1: /coach feeds and surfaces the proposals queue like every other
  // coach surface — previously it neither fired /extract nor mounted the
  // review UI, so bookmarked insights pointed at a page the user had to
  // leave the session to reach.
  const {
    proposals,
    loading: proposalsLoading,
    refresh: refreshProposals,
  } = useCoachProposals()
  const [reviewOpen, setReviewOpen] = useState(false)
  const bottomRef = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const location = useLocation()

  useEffect(() => {
    api.get<CareerBase>('/career-base').then(setCareerBase).catch(() => null)
    api
      .get<{ auto_synthesis: boolean }>('/coach/config')
      .then((c) => setPlaybackMode(c.auto_synthesis === true))
      .catch(() => setPlaybackMode(false))

    // `focusSeed`: what another page wants to talk about (onboarding's answer,
    // a test result).
    const seed = (location.state as { focusSeed?: string } | null)?.focusSeed?.trim()

    api.get<CoachSession>('/coach/sessions/current')
      .then((session) => {
        // A conversation is already open: offer the topic as an unsent message.
        // Then drop it from the history entry (`usr` is React Router's state),
        // or a reload would put a sent message back in the box.
        if (seed) {
          setInput((prev) => prev || seed)
          window.history.replaceState({ ...window.history.state, usr: null }, '')
        }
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
          // Playback mode keeps the session in chat after the directions
          // were shown; hydrate them so they render under the ready turn.
          if (session.synthesis) hydrateSynthesis(session.synthesis)
          setPhase('chat')
        }
      })
      .catch(() => {
        // No open session — surface topic seeds. Two sources, both
        // intentionally scoped to this .catch() branch (when a session is
        // already open we never overwrite the user's focus notes
        // mid-conversation):
        //
        // 1. Router state `focusSeed` — the onboarding answer ("what's
        //    going on with your career right now?"), passed by
        //    Onboarding.tsx on the searcher path. The coach must not
        //    forget the first sentence the user wrote 30 seconds ago.
        //    Also a test result's "Talk it through with the coach".
        // 2. ?hint=cv_configure — set by the empty-slot nudge on the
        //    Strategy Library CVs tab; seeds a canned focus line.
        if (seed) {
          setNotes(seed)
          return
        }
        const hint = searchParams.get('hint')
        if (hint === 'cv_configure') {
          setNotes(t('careerCoach.hint.cvConfigure'))
        }
      })
  }, [searchParams, location.state, t])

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

  // On the synthesis review screen, fetch the current library docs so the
  // "Replaces your current X" notices + the pre-save confirm can show what
  // the save will overwrite. Best-effort: if every fetch fails, existingLoaded
  // stays false and requestSave falls back to a generic confirm.
  useEffect(() => {
    if (phase !== 'synthesis') return
    let cancelled = false
    Promise.all([
      api.get<MasterCV[]>('/strategy/master-cvs').catch(() => null),
      api.get<{ content_md: string }>('/strategy/achievements').catch(() => null),
      api.get<{ content_md: string }>('/strategy/positioning').catch(() => null),
    ]).then(([cvs, ach, pos]) => {
      if (cancelled) return
      if (cvs) setExistingCvBySlot(Object.fromEntries(cvs.map((c) => [c.variant, c.content_md])))
      setExistingAchievements(ach?.content_md ?? '')
      setExistingPositioning(pos?.content_md ?? '')
      // Trust the per-section emptiness checks only when all three resolved;
      // a partial failure could miss a section, so fall back to the generic
      // confirm rather than risk a silent overwrite.
      setExistingLoaded(cvs !== null && ach !== null && pos !== null)
    })
    return () => {
      cancelled = true
    }
  }, [phase])

  function hydrateSynthesis(s: Synthesis) {
    setSynthesis(s)
    const d: Drafts = {
      achievements_md: s.achievements_md,
      positioning_md: s.positioning_md,
    }
    for (const dir of s.directions) if (dir.cv_md) d[dir.slot] = dir.cv_md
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
    let startPlayback = false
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
              // `truncated` added in the 2026-06-06 consolidation — the
              // /coach page previously dropped it, so the max_tokens
              // notice only ever showed in the embedded CoachChat.
              next[next.length - 1] = {
                ...last,
                stage: ev.stage,
                truncated: ev.truncated,
                ...(ev.ready ? { ready: true } : {}),
              }
            }
            return next
          })
          // The server only sends ready when playback mode is on.
          if (ev.ready) startPlayback = true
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
    // Playback mode: the coach's turn ended with its reflecting lead-in;
    // bring the directions in right after it, no click.
    if (startPlayback && !controller.signal.aborted) {
      void synthesize('auto', sid)
    }
  }

  const startSession = async () => {
    setError(null)
    setLoading(true)
    try {
      const session = await api.post<CoachSession>('/coach/sessions', { focus_notes: notes })
      setSessionId(session.id)
      // A new session may come with tidy-up cards (duplicate jobs, old notes).
      void refreshProposals()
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

  const synthesize = async (
    trigger: 'auto' | 'offer' | 'button' = 'button',
    sid: string | null = sessionId,
  ) => {
    if (!sid) return
    const auto = trigger === 'auto'
    setError(null)
    setPlaybackRetryable(false)
    setLoading(true)
    setSynthesizing(true)
    setSynthesisPhase('analysing')
    setSynthesisStartedAt(Date.now())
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
        sid,
        controller.signal,
        trigger,
      )) {
        if (ev.kind === 'delta') {
          // Content still discarded — synthesis output is JSON, not prose. But
          // ARRIVAL is meaningful: the model has stopped thinking and started
          // writing. React bails on an identical value, so this re-renders once.
          setSynthesisPhase('drafting')
        } else if (ev.kind === 'done') {
          // Keep the session status in sync from the server payload (the
          // session stays open; only /close closes it).
          setSessionStatus(ev.session.status)
          if (ev.session.synthesis) {
            hydrateSynthesis(ev.session.synthesis)
            // Playback mode: the directions appear in the chat and the
            // conversation continues; the full screen is one click away.
            if (auto) break
            setPhase('synthesis')
          }
          // P1: mine the closed conversation for incremental proposals,
          // exactly as the program views do post-synthesis. Fire-and-forget
          // (the pattern set by FloatingCoach) — an extractor failure must
          // never disturb the synthesis review.
          const userTurns = messages.filter((m) => m.role === 'user').length
          if (userTurns >= MIN_EXTRACT_USER_TURNS) {
            api
              .post(`/coach/sessions/${sessionId}/extract`, {})
              .then(() => refreshProposals())
              .catch(() => null)
          }
        } else if (ev.kind === 'error') {
          if (auto && ev.code === 'insufficient_depth') {
            // Not an error to the person: show the hint as a coach note under
            // the ready turn (the server stored it too, for the next turn).
            setMessages((prev) => {
              const next = [...prev]
              for (let i = next.length - 1; i >= 0; i--) {
                if (next[i].role === 'assistant') {
                  next[i] = { ...next[i], depth_hint: ev.message.slice(0, 400) }
                  break
                }
              }
              return next
            })
            break
          }
          if (auto) {
            setPlaybackRetryable(
              ['network', 'llm_error', 'synthesis_truncated', 'internal'].includes(ev.code),
            )
          }
          setError(coachErrorFromStream(ev))
          break
        }
      }
    } catch (e: unknown) {
      if (auto) setPlaybackRetryable(true)
      setError(parseCoachError(e))
    } finally {
      setLoading(false)
      setSynthesizing(false)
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
    // Capture before state resets: extraction runs against the session
    // being discarded (the endpoint accepts closed sessions).
    const priorSessionId = sessionId
    const priorUserTurns = messages.filter((m) => m.role === 'user').length
    if (sessionId) {
      await api.post(`/coach/sessions/${sessionId}/close`, {}).catch(() => null)
    }
    // P1: even an abandoned conversation may contain proposable facts —
    // mirror FloatingCoach's drawer-close extraction. Fire-and-forget.
    if (priorSessionId && priorUserTurns >= MIN_EXTRACT_USER_TURNS) {
      api
        .post(`/coach/sessions/${priorSessionId}/extract`, {})
        .then(() => refreshProposals())
        .catch(() => null)
    }
    setSessionId(null)
    setResumedAt(null)
    setMessages([])
    setNotes('')
    setSynthesis(null)
    setDrafts({})
    setError(null)
    setOfferDismissed(false)
    setExistingCvBySlot({})
    setExistingAchievements('')
    setExistingPositioning('')
    setExistingLoaded(false)
    setConfirmSaveOpen(false)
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
        const md = drafts[d.slot] ?? d.cv_md
        if (md) cv_md_by_slot[d.slot] = md
      }
      const saved = await api.post<{ slots_saved: string[]; compose_slots?: string[] }>(
        `/coach/sessions/${sessionId}/save-to-library`,
        {
          cv_md_by_slot,
          achievements_md: drafts.achievements_md ?? '',
          positioning_md: drafts.positioning_md ?? '',
        },
      )
      // coach_synthesis v7: the summary no longer writes CVs. The save left
      // those slots empty; the CV composer writes them now, one at a time
      // (the first compose of a coach-built slot is free). The library is
      // already saved, so a failure here never undoes it: the user can
      // press Compose on the empty slot in their direction.
      const toCompose = saved.compose_slots ?? []
      let failed = 0
      for (let i = 0; i < toCompose.length; i++) {
        setComposeStep({ current: i + 1, total: toCompose.length })
        try {
          await api.post(`/strategy/master-cvs/${toCompose[i]}/compose`)
        } catch {
          failed += 1
        }
      }
      setComposeStep(null)
      if (failed > 0) {
        toast.error(t('careerCoach.synthesis.composeFailed', { count: failed }))
      }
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

  // P1 — pill + review sheet shared across the three phase trees (this
  // page returns a completely different tree per phase, so both are
  // defined once here and dropped into each).
  const proposalsPill = proposals && proposals.length > 0 && (
    <CoachProposalsPill count={proposals.length} onReview={() => setReviewOpen(true)} />
  )
  const proposalsReview = (
    <CoachProposalsReview
      open={reviewOpen}
      onOpenChange={setReviewOpen}
      proposals={proposals}
      loading={proposalsLoading}
      onResolved={refreshProposals}
    />
  )

  if (phase === 'ready') {
    return (
      <PageContainer size="md">
        <PageHeader title={t('careerCoach.title')} description={t('careerCoach.subtitleCanvas')} divider={false} />

        {/* Informational, not blocking: the Searcher must be able to talk
            before documenting (PRODUCT.md). coach_system v9 gathers history
            conversationally when the base is empty (migration 0164). */}
        {careerBaseEmpty && (
          <Alert className="mb-5 bg-primary/5 border-primary/20 text-foreground">
            <Info className="h-4 w-4 text-primary" />
            <AlertDescription>
              {t('careerCoach.careerBaseEmptyPrefix')}
              <Link to="/career-base" className="font-medium text-primary hover:underline underline-offset-2">{t('careerCoach.careerBaseEmptyLink')}</Link>
              {t('careerCoach.careerBaseEmptySuffix')}
            </AlertDescription>
          </Alert>
        )}

        {!careerBaseEmpty && (
          <Alert className="mb-5 bg-muted/40 border-hairline text-foreground">
            <Info className="h-4 w-4 text-muted-foreground" />
            <AlertDescription>{t('careerCoach.contextOnFile')}</AlertDescription>
          </Alert>
        )}

        {/* "What the coach remembers" belongs on the screen a returning user
            actually sees. Previously mounted only inside the chat phase, so
            the compounding-memory story was invisible until AFTER the user
            committed to a brand-new session — the empty-state card was the
            only memory copy most users ever read.
            `_core` = the account-wide digest written on every close from ANY
            context (P1) — the ready screen shows what the coach knows about
            you overall; the in-chat card below stays context-scoped. */}
        <div className="mb-5">
          <CoachMemoryCard context="_core" secondaryContext="coach" defaultOpen />
        </div>

        {proposalsPill && <div className="mb-5">{proposalsPill}</div>}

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
            <Button onClick={startSession} disabled={loading}>
              {loading ? t('careerCoach.starting') : t('careerCoach.startSession')}
            </Button>
            <p className="text-xs text-muted-foreground">
              {t('careerCoach.synthesisExpectationHint')}
            </p>
            {error && <CoachErrorBanner error={error} className="mx-auto max-w-2xl" />}
          </CardContent>
        </Card>

        {/* P2 — the situational programs, as cards rather than a link at the
            foot of the page (2026-09-06, plan Step 0a): Programs left the
            rail, and the coach page is where a user looks for them. The
            section carries the "see all" link to /programs. */}
        <ProgramCardsSection className="mt-5" />

        {/* P1 — session history: closed sessions (all contexts, program
            syntheses included) were previously unreachable after close. */}
        <CoachSessionHistory className="mt-5" />

        <AiDisclosureFooter className="mt-6" />
        {proposalsReview}
      </PageContainer>
    )
  }

  if (phase === 'chat') {
    const turnCount = Math.floor(messages.length / 2)
    const currentStage = lastAssistantStage(messages)
    // Layered trigger for synthesis: the GROW commitment stage is the
    // "earned" moment, with a turn-count fallback so a deep session that
    // never reached 'will' still gets offered the payoff. The side button
    // uses the same earned condition — the server gates on depth (the LLM's
    // own insufficient_depth verdict), and this heuristic is the closest
    // client proxy, so the button no longer appears turns before it can
    // possibly succeed.
    const FALLBACK_TURNS = 6
    const heuristicEarned =
      messages.length >= 4 && (currentStage === 'will' || turnCount >= FALLBACK_TURNS)
    // Playback mode replaces the offer card. The side button stays as a quiet
    // escape hatch (if the coach never signals ready) until directions exist,
    // and then runs in playback style. Neither shows until the mode is known.
    const synthesisEarned =
      playbackMode === false
        ? heuristicEarned
        : playbackMode === true && heuristicEarned && !synthesis
    const synthesisOfferReady = !loading && playbackMode === false && heuristicEarned
    // Playback mode: what goes under the coach turn that reflected back.
    let lastReadyIdx = -1
    messages.forEach((m, i) => {
      if (m.role === 'assistant' && m.ready) lastReadyIdx = i
    })
    const renderPlayback = (m: Message, i: number) => {
      if (m.role !== 'assistant') return null
      if (m.depth_hint) {
        return (
          <div className="flex justify-start">
            <p className="max-w-[75%] rounded-lg border border-hairline bg-card px-4 py-3 text-sm text-card-foreground">
              {m.depth_hint}
            </p>
          </div>
        )
      }
      if (i !== lastReadyIdx || synthesizing) return null
      if (synthesis) {
        return (
          <CoachDirectionsMessage
            directions={synthesis.directions}
            onOpenFull={() => setPhase('synthesis')}
          />
        )
      }
      // The automatic run failed for a retryable reason (network, model
      // error): one quiet retry, instead of a dead end after "let me reflect
      // back". Quota, budget and consent errors show only their banner.
      if (loading || !playbackRetryable) return null
      return (
        <div className="flex justify-start">
          <Button variant="outline" size="sm" className="text-xs" onClick={() => synthesize('auto')}>
            {t('careerCoach.playback.retry')}
          </Button>
        </div>
      )
    }
    // --topbar-h is Layout's one layout contract: 57px below md (slim
    // top bar), 0 at md+ (sidebar shell, no top bar).
    return (
      <div className="flex flex-col h-[calc(100dvh-var(--topbar-h))] bg-background">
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
                      className="h-8 px-2.5 sm:h-6 sm:px-2 text-[11px]"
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
          {proposalsPill}
          <CoachMessageList
            messages={messages}
            loading={loading && !synthesizing}
            sessionId={sessionId}
            onContinue={() => sessionId && sendMessage(sessionId, t('coachChat.continueMessage'))}
            onInsightSaved={() => {
              refreshProposals()
              setReviewOpen(true)
            }}
            renderAfter={playbackMode === true ? renderPlayback : undefined}
          />
          {/* Honest wait state for the 90-250s synthesis stream — previously
              this rendered the same three typing dots as a 2s chat turn, with
              no duration warning. */}
          {synthesizing && (
            <SynthesisProgress phase={synthesisPhase} startedAt={synthesisStartedAt} />
          )}
          {synthesisOfferReady && !offerDismissed && (
            <CoachSynthesisOffer
              onSynthesise={() => synthesize('offer')}
              onDismiss={() => setOfferDismissed(true)}
              loading={loading}
            />
          )}
          {error && (
            <CoachErrorBanner
              error={error}
              onStartFresh={startFresh}
              className="mx-auto max-w-2xl"
            />
          )}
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
                input.length > MAX_CHARS * 0.9 ? 'text-attention' : 'text-faint'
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
              {/* Backstop for users who dismissed the inline offer. Gated on
                  the same earned condition as the offer (see synthesisEarned
                  above) — hidden rather than shown as a dead disabled button
                  (NN/G: disabled buttons hurt UX). */}
              {synthesisEarned && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => synthesize(playbackMode ? 'auto' : 'button')}
                  disabled={loading}
                  title={t('careerCoach.synthesiseTitle')}
                  className="text-xs"
                >
                  {t('careerCoach.synthesise')}
                </Button>
              )}
              <Button
                variant="outline"
                size="sm"
                onClick={startFresh}
                disabled={loading}
                className="h-8 text-xs"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden />
                {t('careerCoach.startFresh')}
              </Button>
            </div>
          </div>
          {/* Article 50(1) EU AI Act disclosure + helpline (shared component;
              this page renders its own composer, not CoachChat.tsx). */}
          <AiDisclosureFooter className="mt-2" />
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
        {proposalsReview}
      </div>
    )
  }

  // phase === 'synthesis'
  if (!synthesis) return null
  const slotLabels: Record<string, string> = Object.fromEntries(
    synthesis.directions.map((d) => [d.slot, d.title])
  )

  // Sections whose existing library content this save would overwrite — drives
  // the pre-save confirm. Save always writes positioning + achievements + every
  // direction slot, so "existing non-empty" == "will be replaced".
  const hasCvDrafts = synthesis.directions.some((d) => !!d.cv_md)
  const saveLabel = composeStep
    ? t('careerCoach.synthesis.composing', composeStep)
    : saving
      ? t('careerCoach.synthesis.saving')
      : t('careerCoach.synthesis.save')
  const replacedLabels: string[] = []
  for (const d of synthesis.directions) {
    if ((existingCvBySlot[d.slot] ?? '').trim()) replacedLabels.push(d.title)
  }
  if (existingAchievements.trim()) replacedLabels.push(t('careerCoach.synthesis.achievementLibrary'))
  if (existingPositioning.trim()) replacedLabels.push(t('careerCoach.synthesis.positioning'))

  const requestSave = () => {
    // Confirm whenever something will be overwritten, or when we couldn't
    // load the current docs (can't prove nothing will be lost).
    if (!existingLoaded || replacedLabels.length > 0) {
      setConfirmSaveOpen(true)
    } else {
      void saveToLibrary()
    }
  }

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-8">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-medium tracking-tight mb-1 text-foreground">{t('careerCoach.synthesis.title')}</h1>
          <p className="text-sm text-muted-foreground">{t('careerCoach.synthesis.subtitle')}</p>
        </div>
        <div className="flex gap-2 shrink-0">
          {/* Playback mode: the session is still open; go back and keep talking. */}
          {playbackMode && sessionStatus === 'open' && (
            <Button variant="outline" onClick={() => setPhase('chat')}>
              {t('careerCoach.playback.backToChat')}
            </Button>
          )}
          <Button variant="outline" onClick={startFresh}>
            {t('careerCoach.startFresh')}
          </Button>
          <Button onClick={requestSave} disabled={saving}>
            {saveLabel}
          </Button>
        </div>
      </div>

      {proposalsPill}

      {error && <CoachErrorBanner error={error} className="mx-auto max-w-2xl" />}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {synthesis.directions.map((d) => (
          <Card key={d.slot} className="border-hairline shadow-xs">
            <CardHeader className="pb-3">
              <CardDescription className="eyebrow">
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
        {!hasCvDrafts && (
          <p className="text-sm text-muted-foreground leading-relaxed max-w-2xl">
            {t('careerCoach.synthesis.cvAfterSave')}
          </p>
        )}
        {hasCvDrafts && (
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
        )}
        {hasCvDrafts && synthesis.directions.map((d) =>
          activeSlot === d.slot ? (
            <div key={d.slot}>
              <SynthesisReplaceNotice
                sectionLabel={d.title}
                currentMd={existingCvBySlot[d.slot] ?? ''}
              />
              <TipTapField
                value={drafts[d.slot] ?? ''}
                onSave={(md) => setDrafts((prev) => ({ ...prev, [d.slot]: md }))}
                minHeight="500px"
              />
            </div>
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
        <SynthesisReplaceNotice
          sectionLabel={t('careerCoach.synthesis.achievementLibrary')}
          currentMd={existingAchievements}
        />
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
        <SynthesisReplaceNotice
          sectionLabel={t('careerCoach.synthesis.positioning')}
          currentMd={existingPositioning}
        />
        <TipTapField
          value={drafts.positioning_md ?? ''}
          onSave={(md) => setDrafts((prev) => ({ ...prev, positioning_md: md }))}
          minHeight="300px"
        />
      </div>

      <div className="flex justify-end pb-8">
        <Button onClick={requestSave} disabled={saving}>
          {saveLabel}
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

      {/* Art. 50 — the synthesis phase previously carried no disclosure at
          all: the chat's footer lives in the chat tree, and this phase is
          the one where the AI's output is the entire screen. */}
      <AiDisclosureFooter disclosureKey="coachChat.aiGeneratedNote" className="pb-4" />

      <AlertDialog open={confirmSaveOpen} onOpenChange={setConfirmSaveOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('careerCoach.synthesis.confirmReplaceTitle')}</AlertDialogTitle>
            <AlertDialogDescription>
              {replacedLabels.length > 0
                ? t('careerCoach.synthesis.confirmReplaceBody', {
                    sections: replacedLabels.join(', '),
                  })
                : t('careerCoach.synthesis.confirmReplaceGeneric')}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                setConfirmSaveOpen(false)
                void saveToLibrary()
              }}
            >
              {t('careerCoach.synthesis.confirmReplaceCta')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      {proposalsReview}
    </div>
  )
}
