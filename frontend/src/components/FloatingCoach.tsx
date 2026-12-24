import { useRef } from 'react'
import { cn } from '@/lib/utils'
import { MessageCircle } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import CoachChat, { type CoachChatHandle } from './CoachChat'
import { api } from '../api'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

const MIN_USER_TURNS_FOR_EXTRACTION = 2

type Props = {
  context: 'coach' | 'career_base' | 'offer_decision' | 'promotion'
  open: boolean
  onOpenChange: (open: boolean) => void
  openingHint?: string
  placeholder?: string
  /** Sent for the user when the drawer opens; see CoachChat. */
  queuedMessage?: string
  onQueuedMessageTaken?: () => void
  /** Fires after the drawer closes if the conversation produced new
   * extractor proposals. The host (e.g. CareerBase) refreshes its
   * pending-proposals state and surfaces the review sheet + pill. */
  onProposalsExtracted?: () => void
}

export default function FloatingCoach({
  context,
  open,
  onOpenChange,
  openingHint,
  placeholder,
  queuedMessage,
  onQueuedMessageTaken,
  onProposalsExtracted,
}: Props) {
  const { t } = useTranslation()
  const sessionRef = useRef<{ id: string | null; userTurns: number }>({
    id: null,
    userTurns: 0,
  })
  // Imperative handle to CoachChat — used to cancel any in-flight
  // stream when the drawer closes. Without this, the fetch stays
  // open invisibly inside the hidden Sheet and the LLM keeps
  // generating tokens we'll never persist.
  const chatRef = useRef<CoachChatHandle>(null)
  const fabRef = useRef<HTMLButtonElement>(null)

  const handleOpenChange = (next: boolean) => {
    if (!next) {
      // Cancel any in-flight stream BEFORE firing the extractor. The
      // extractor reads `session.messages` from the DB; an aborted
      // stream means the latest assistant turn was never persisted,
      // so the extractor correctly sees the pre-stream state.
      chatRef.current?.cancelStream()
    }
    onOpenChange(next)
    // Fire the extractor in the background when the drawer closes — never
    // block the close itself. Skip when the conversation is too short to
    // be worth Sonnet tokens (matches the agent's MIN_USER_TURNS).
    if (!next && sessionRef.current.id && sessionRef.current.userTurns >= MIN_USER_TURNS_FOR_EXTRACTION) {
      const sid = sessionRef.current.id
      ;(async () => {
        try {
          await api.post(`/coach/sessions/${sid}/extract`, {})
          onProposalsExtracted?.()
        } catch {
          // Silent failure — never bother the user about the extractor not
          // running. The next conversation can re-trigger it.
        }
      })()
    }
  }

  return (
    <>
      <Button
        ref={fabRef}
        onClick={() => handleOpenChange(true)}
        className={cn(
          // On sm+ the button is ~110px wide at right-6 (24px) = ~134px footprint from the
          // viewport right. Right-aligned page content compensates with sm:pr-40 2xl:pr-0
          // (see CareerBase.tsx roles header). Update both if right-N or label width changes.
          'fixed right-4 sm:right-6 bottom-[max(1rem,env(safe-area-inset-bottom))] sm:bottom-6 rounded-full h-12 w-12 sm:w-auto sm:px-5 shadow-lg z-30 sm:gap-2 shrink-0',
          // Hidden while the Sheet is open — on narrow viewports the FAB
          // otherwise floats on top of the drawer it just opened.
          open && 'hidden',
        )}
        aria-label={t('floatingCoach.openAria')}
      >
        <MessageCircle className="h-5 w-5" />
        <span className="hidden sm:inline" aria-hidden="true">
          {t('floatingCoach.buttonLabel')}
        </span>
      </Button>

      <Sheet open={open} onOpenChange={handleOpenChange}>
        <SheetContent
          side="right"
          className="flex flex-col p-0 w-full sm:max-w-md sm:w-[28rem]"
          // The FAB is not a Radix SheetTrigger (it's a standalone button),
          // so Radix can't restore focus to it on close (WCAG 2.4.3) —
          // do it explicitly.
          onCloseAutoFocus={(e) => {
            e.preventDefault()
            fabRef.current?.focus()
          }}
        >
          <SheetHeader className="px-4 py-3 border-b border-hairline">
            <SheetTitle>{t('floatingCoach.title')}</SheetTitle>
            <SheetDescription className="text-xs">
              {t('floatingCoach.subtitle')}
            </SheetDescription>
          </SheetHeader>
          <div className="flex-1 min-h-0">
            <CoachChat
              ref={chatRef}
              context={context}
              openingHint={openingHint}
              placeholder={placeholder}
              queuedMessage={queuedMessage}
              onQueuedMessageTaken={onQueuedMessageTaken}
              onSessionChange={(id, userTurns) => {
                sessionRef.current = { id, userTurns }
              }}
            />
          </div>
        </SheetContent>
      </Sheet>
    </>
  )
}
