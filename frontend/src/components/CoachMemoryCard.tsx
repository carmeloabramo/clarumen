import { useEffect, useId, useState } from 'react'
import { Brain, ChevronDown, ChevronUp } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import MarkdownView from './MarkdownView'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

type CoachMemoryResponse = {
  digest_md: string
  updated_at: string
  source_session_count: number
  context: string
}

type LoadState = 'loading' | 'ready' | 'empty' | 'error'

type Props = {
  context?: string
  className?: string
}

/**
 * Read-only "What the coach remembers" panel. Renders the per-context
 * coach memory digest (rolling distillation of past closed sessions),
 * collapsed by default to keep the chat surface clean. Empty state
 * when no closed session yet exists for this context.
 *
 * Backend source: `GET /coach/memory?context=<context>`. The digest is
 * compacted server-side on each session close via Haiku 4.5 — see
 * `backend/app/agents/coach_memory.py`. Forget/pin/edit controls are
 * deliberately not wired this ship (deferred "AI memory UX layer").
 */
export default function CoachMemoryCard({ context = 'coach', className }: Props) {
  const { t } = useTranslation()
  const [state, setState] = useState<LoadState>('loading')
  const [memory, setMemory] = useState<CoachMemoryResponse | null>(null)
  const [open, setOpen] = useState(false)
  // Stable id for the collapsible panel so the toggle button's
  // aria-controls can point at it — WCAG 2.1 SC 4.1.2 (the
  // aria-expanded attribute alone doesn't tell screen readers WHICH
  // region is being controlled).
  const panelId = useId()

  useEffect(() => {
    let cancelled = false
    setState('loading')
    api
      .get<CoachMemoryResponse>(`/coach/memory?context=${encodeURIComponent(context)}`)
      .then((data) => {
        if (cancelled) return
        setMemory(data)
        setState('ready')
      })
      .catch((err: unknown) => {
        if (cancelled) return
        // 404 = no closed session yet for this context → empty state.
        // Anything else = network or server error → error state.
        const status =
          err && typeof err === 'object' && 'status' in err
            ? (err as { status?: number }).status
            : undefined
        setState(status === 404 ? 'empty' : 'error')
      })
    return () => {
      cancelled = true
    }
  }, [context])

  // Loading: render a Skeleton matching the collapsed-card height
  // (CLAUDE.md frontend section — loading states use <Skeleton>, never
  // `null` or the string "Loading…"). Mounted above the chat, so a
  // blank flash would be visible.
  if (state === 'loading') {
    return <Skeleton className={cn('h-10 w-full rounded-lg', className)} />
  }
  // Fetch error: render nothing. The card is supplemental UX and a
  // failed network call here should not bleed an error banner above
  // the chat surface — the chat itself stays fully functional.
  if (state === 'error') return null
  // Empty state: render the muted hint inline so users know the feature
  // exists. Don't render anything before the first sessionful enough
  // close — would be noise.
  if (state === 'empty') {
    return (
      <Card className={cn('border-dashed border-hairline bg-muted/30', className)}>
        <CardContent className="py-3 px-4 flex items-center gap-2 text-xs text-muted-foreground">
          <Brain className="h-3.5 w-3.5 shrink-0" />
          <span>{t('careerCoach.memory.empty')}</span>
        </CardContent>
      </Card>
    )
  }

  if (!memory) return null
  const updated = new Date(memory.updated_at)
  return (
    // Slice C: the sage spine marks the compounding-memory surface — the
    // one card on a coach screen that represents the coach itself.
    <Card className={cn('border-0 border-l-[3px] border-l-primary shadow-xs', className)}>
      <CardContent className="p-0">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="w-full flex items-center gap-2 px-4 py-2.5 text-left text-sm hover:bg-muted/40 transition-colors"
          aria-expanded={open}
          aria-controls={panelId}
        >
          {/* min-w-0 + truncate: in the 28rem FloatingCoach drawer this row
              carries five inline elements — the title gives way first rather
              than pushing the chevron out of the card. */}
          <Brain className="h-4 w-4 shrink-0 text-primary" />
          <span className="font-medium text-foreground min-w-0 truncate">
            {t('careerCoach.memory.title')}
          </span>
          <span className="text-xs text-muted-foreground shrink-0 whitespace-nowrap">
            {t('careerCoach.memory.fromSessions', { count: memory.source_session_count })}
          </span>
          <span className="ml-auto shrink-0 flex items-center gap-2 text-xs text-muted-foreground">
            <span>
              {t('careerCoach.memory.updated', {
                date: updated.toLocaleDateString(),
              })}
            </span>
            {open ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </span>
        </button>
        {open && (
          <div id={panelId} className="border-t border-hairline px-4 py-3">
            <MarkdownView value={memory.digest_md} className="prose-xs" />
          </div>
        )}
      </CardContent>
    </Card>
  )
}
