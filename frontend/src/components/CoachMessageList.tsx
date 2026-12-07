import { Fragment, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Info } from 'lucide-react'
import { type CoachStage } from '../types'
import MarkdownView from './MarkdownView'
import SaveInsightButton from './SaveInsightButton'
import { cn } from '@/lib/utils'

/** Shared message shape for both coach chat surfaces (the /coach page and
 * the embedded CoachChat used by offer/promotion/negotiation + the
 * FloatingCoach drawer). Extracted 2026-06-06 after the Jun 1 markdown fix
 * landed in one copy of the duplicated bubble UI and missed the other. */
export type CoachChatMessage = {
  role: 'user' | 'assistant'
  content: string
  /** GROW stage tag the LLM emitted for this turn (assistant turns
   * only, post-migration 0063). Used by CoachStageStrip via
   * `lastAssistantStage(messages)`. Optional — pre-0063 messages
   * lack the key entirely. */
  stage?: CoachStage | null
  /** True when Anthropic returned stop_reason='max_tokens' on this
   * turn — the assistant text is cut off mid-response. Set on
   * assistant turns by the SSE `done` event AND persisted server-side
   * since the CV-in-chat journey fix (2026-06-12), so the notice +
   * Continue affordance survive a session resume. */
  truncated?: boolean
  /** Playback mode: this coach turn reflected back directions; the
   * directions are rendered right after it (see `renderAfter`). */
  ready?: boolean
  /** Playback mode: the directions could not be formed yet. A one-line,
   * user-facing hint of what to talk about next, shown as a coach note. */
  depth_hint?: string
}

type Props = {
  messages: CoachChatMessage[]
  /** Pre-first-delta wait: shows the three-dot indicator and suppresses
   * the trailing optimistic empty assistant bubble. */
  loading: boolean
  /** Persisted session id — gates SaveInsightButton (pre-persist user
   * turns can't be bookmarked; the index would refer to a row that
   * doesn't exist yet). */
  sessionId: string | null
  /** Embedded/drawer sizing (CoachChat): narrower padding, wider relative
   * max-width. Default is the /coach full-page scale. */
  compact?: boolean
  /** Fires when the user clicks "Continue generating" on a truncated
   * last assistant turn. The host sends the canonical continuation
   * message through its normal send path (which pairs with the
   * coach_system continuation directive — resume, don't restart). */
  onContinue?: () => void
  /** Forwarded to SaveInsightButton: when the host page renders its own
   * proposals review UI (P1: /coach does), the bookmark toast's Review
   * action opens it in place instead of navigating to /career-base. */
  onInsightSaved?: () => void
  /** Optional content rendered right after a message (playback mode puts
   * the directions under the coach turn that reflected them back). */
  renderAfter?: (m: CoachChatMessage, index: number) => ReactNode
}

export default function CoachMessageList({
  messages,
  loading,
  sessionId,
  compact = false,
  onContinue,
  onInsightSaved,
  renderAfter,
}: Props) {
  const { t } = useTranslation()
  return (
    <>
      {messages.map((m, i) => {
        // Suppress the trailing optimistic empty assistant bubble
        // during the pre-first-delta wait — the three-dot indicator
        // below stands in. Once any delta arrives, content becomes
        // non-empty and the bubble re-appears with the live text.
        if (m.role === 'assistant' && !m.content && i === messages.length - 1 && loading) {
          return null
        }
        const after = renderAfter?.(m, i)
        return (
          <Fragment key={i}>
          <div
            className={cn(
              'flex items-end',
              compact ? 'gap-1' : 'gap-1.5',
              m.role === 'user' ? 'justify-end' : 'justify-start',
            )}
          >
            {m.role === 'user' && sessionId && (
              <SaveInsightButton sessionId={sessionId} messageIdx={i} onSaved={onInsightSaved} />
            )}
            <div
              className={cn(
                'rounded-lg text-sm shadow-xs',
                compact ? 'max-w-[85%] px-3 py-2' : 'max-w-[75%] px-4 py-3 leading-relaxed',
                m.role === 'user'
                  ? 'bg-primary text-primary-foreground whitespace-pre-wrap'
                  : 'bg-card border border-hairline text-card-foreground',
              )}
            >
              {/* Assistant turns are markdown; user turns stay raw text
                  (pre-wrap lives on the user branch only — combined with
                  prose it double-spaces paragraphs). */}
              {m.role === 'assistant' ? (
                <MarkdownView
                  value={m.content}
                  className="[&>*:first-child]:mt-0 [&>*:last-child]:mb-0"
                />
              ) : (
                m.content
              )}
              {m.role === 'assistant' && m.truncated && (
                <p className="mt-2 pt-2 border-t border-hairline/50 text-[11px] text-muted-foreground flex items-center gap-1 flex-wrap">
                  <Info className="h-3 w-3 shrink-0" />
                  <span>{t('coachChat.truncatedNotice')}</span>
                  {/* One-click continue — only on the last message (an
                      older truncated turn already has follow-up context
                      below it; continuing it would confuse the thread). */}
                  {onContinue && i === messages.length - 1 && !loading && (
                    <button
                      type="button"
                      onClick={onContinue}
                      className="underline underline-offset-2 text-primary hover:opacity-80"
                    >
                      {t('coachChat.continueGenerating')}
                    </button>
                  )}
                </p>
              )}
            </div>
          </div>
          {after}
          </Fragment>
        )
      })}
      {loading && (
        <div className="flex justify-start">
          <div
            className={cn(
              'bg-card border border-hairline rounded-lg shadow-xs',
              compact ? 'px-3 py-2' : 'px-4 py-3',
            )}
          >
            <span className="flex gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-muted-foreground animate-bounce [animation-delay:0ms]" />
              <span className="w-1.5 h-1.5 rounded-full bg-muted-foreground animate-bounce [animation-delay:150ms]" />
              <span className="w-1.5 h-1.5 rounded-full bg-muted-foreground animate-bounce [animation-delay:300ms]" />
            </span>
          </div>
        </div>
      )}
    </>
  )
}
