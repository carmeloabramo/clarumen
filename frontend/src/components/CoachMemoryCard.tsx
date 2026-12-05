import { useId, useState } from 'react'
import { Brain, ChevronDown, ChevronUp, MoreHorizontal, Pencil, Pin, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { coachApi } from '../api'
import type { CoachMemoryEntry } from '../types'
import { useCoachMemory } from '../hooks/useCoachMemory'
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
import { Card, CardContent } from '@/components/ui/card'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'
import { formatDate } from '@/lib/formatDate'

type Props = {
  context?: string
  /** Rendered as a second, labelled group under the first (2026-09-06
   * canvas): the Coach page shows the account-wide core facts AND this
   * context's lines in one card, because they are one thing the coach
   * reads. The in-chat and floating mounts keep a single context. */
  secondaryContext?: string
  /** The Coach page opens the card; the chat column keeps it collapsed. */
  defaultOpen?: boolean
  className?: string
}

/**
 * "What the coach remembers" — visible and editable since plan Step 2
 * (2026-09-06). One line per memory entry with pin / edit / forget behind a
 * kebab, the source sessions it came from, and a "tell the coach" row.
 * Collapsed by default so the chat column stays quiet; the sage spine marks
 * it as the one card that represents the coach itself.
 *
 * Backend: GET /coach/memory, PATCH/DELETE /coach/memory/entries/{id},
 * POST /coach/memory/entries. An edited or added line is pinned server-side
 * and the compactor never overwrites it (agents/coach_memory._plan_operations).
 * Fetch error → render nothing (supplemental UX; the chat stays functional).
 */
export default function CoachMemoryCard({
  context = 'coach',
  secondaryContext,
  defaultOpen = false,
  className,
}: Props) {
  const { t } = useTranslation()
  const { memory, state, refresh } = useCoachMemory(context)
  const second = useCoachMemory(secondaryContext ?? context)
  const [open, setOpen] = useState(defaultOpen)
  const panelId = useId()
  const secondEntries = secondaryContext && second.state === 'ready' ? second.memory?.entries ?? [] : []
  const refreshAll = async () => {
    await refresh()
    if (secondaryContext) await second.refresh()
  }

  if (state === 'loading') {
    return <Skeleton className={cn('h-10 w-full rounded-lg', className)} />
  }
  if (state === 'error') return null

  if (state === 'empty' || !memory) {
    return (
      <Card className={cn('border-dashed border-hairline bg-muted/30', className)}>
        <CardContent className="py-3 px-4 space-y-2">
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <Brain className="h-3.5 w-3.5 shrink-0" />
            <span>{t('careerCoach.memory.empty')}</span>
          </div>
          <AddRow context={context} onAdded={refreshAll} />
        </CardContent>
      </Card>
    )
  }

  const updated = new Date(memory.updated_at)
  return (
    <Card className={cn('border-0 border-l-[3px] border-l-primary shadow-xs', className)}>
      <CardContent className="p-0">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="w-full flex items-center gap-2 px-4 py-2.5 text-left text-sm hover:bg-muted/40 transition-colors"
          aria-expanded={open}
          aria-controls={panelId}
        >
          <Brain className="h-4 w-4 shrink-0 text-primary" />
          <span className="font-medium text-foreground min-w-0 truncate">
            {t('careerCoach.memory.title')}
          </span>
          <span className="text-xs text-muted-foreground shrink-0 whitespace-nowrap">
            {t('careerCoach.memory.fromSessions', { count: memory.source_session_count })}
          </span>
          <span className="ml-auto shrink-0 flex items-center gap-2 text-xs text-muted-foreground">
            <span>{t('careerCoach.memory.updated', { date: formatDate(updated) })}</span>
            {open ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </span>
        </button>
        {open && (
          <div id={panelId} className="border-t border-hairline px-4 py-3 space-y-3">
            <p className="text-xs text-muted-foreground">{t('careerCoach.memory.explainer')}</p>
            {secondaryContext && <p className="eyebrow pt-1">{t('careerCoach.memory.coreLabel')}</p>}
            <ul className="space-y-1.5">
              {memory.entries.map((e) => (
                <MemoryRow key={e.id} entry={e} onChanged={refreshAll} />
              ))}
            </ul>
            {secondaryContext && secondEntries.length > 0 && (
              <>
                <p className="eyebrow pt-2">{t('careerCoach.memory.contextLabel')}</p>
                <ul className="space-y-1.5">
                  {secondEntries.map((e) => (
                    <MemoryRow key={e.id} entry={e} onChanged={refreshAll} />
                  ))}
                </ul>
              </>
            )}
            <AddRow context={context} onAdded={refreshAll} />
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function MemoryRow({ entry, onChanged }: { entry: CoachMemoryEntry; onChanged: () => Promise<void> }) {
  const { t } = useTranslation()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(entry.text)
  const [confirmForget, setConfirmForget] = useState(false)
  const [busy, setBusy] = useState(false)

  const run = async (fn: () => Promise<unknown>, okMessage?: string) => {
    setBusy(true)
    try {
      await fn()
      await onChanged()
      if (okMessage) toast.success(okMessage)
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const save = () => {
    const text = draft.trim()
    if (!text || text === entry.text) { setEditing(false); return }
    void run(() => coachApi.updateMemoryEntry(entry.id, { text }), t('careerCoach.memory.saved')).then(() => setEditing(false))
  }

  const sourceLabel =
    entry.source_session_count === 0
      ? entry.pinned
        ? t('careerCoach.memory.youWrote')
        : null
      : t('careerCoach.memory.fromSessionsCount', { count: entry.source_session_count })
  const firstSource = entry.source_sessions[0]

  return (
    <li className="group flex items-start gap-2 text-sm">
      <span className="mt-[9px] h-1 w-1 shrink-0 rounded-full bg-muted-foreground/60" aria-hidden />
      <div className="min-w-0 flex-1">
        {editing ? (
          <div className="space-y-1.5">
            <Textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value.slice(0, 400))}
              rows={2}
              autoFocus
              className="text-sm"
              aria-label={t('careerCoach.memory.edit')}
            />
            <div className="flex items-center gap-2">
              <Button size="sm" onClick={save} disabled={busy}>{t('careerCoach.memory.save')}</Button>
              <Button size="sm" variant="ghost" onClick={() => { setDraft(entry.text); setEditing(false) }} disabled={busy}>
                {t('careerCoach.memory.cancel')}
              </Button>
              <span className="ml-auto text-xs text-faint tabular-nums">{t('careerCoach.memory.charCount', { count: draft.length })}</span>
            </div>
          </div>
        ) : (
          <>
            <p className="break-words text-foreground leading-snug">
              {entry.text}
              {entry.pinned && (
                <Pin className="ml-1.5 inline h-3 w-3 text-primary align-[-1px]" aria-label={t('careerCoach.memory.pinnedHint')} />
              )}
            </p>
            {sourceLabel && (
              <p className="text-xs text-faint">
                {firstSource ? (
                  <Link to={`/coach/sessions/${firstSource.id}`} className="hover:text-primary hover:underline underline-offset-2">
                    {sourceLabel}
                  </Link>
                ) : (
                  sourceLabel
                )}
              </p>
            )}
          </>
        )}
      </div>
      {!editing && (
        <>
          {/* The canvas shows the three actions themselves, not a kebab —
              revealed on hover or focus, with the kebab kept for touch. */}
          <div className="hidden shrink-0 items-center gap-0.5 rounded-md border border-hairline bg-card p-0.5 opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100 md:flex">
            <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" disabled={busy}
              onClick={() => void run(() => coachApi.updateMemoryEntry(entry.id, { pinned: !entry.pinned }))}>
              <Pin className="mr-1 h-3 w-3" />
              {entry.pinned ? t('careerCoach.memory.unpin') : t('careerCoach.memory.pin')}
            </Button>
            <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" disabled={busy}
              onClick={() => { setDraft(entry.text); setEditing(true) }}>
              <Pencil className="mr-1 h-3 w-3" />
              {t('careerCoach.memory.edit')}
            </Button>
            <Button variant="ghost" size="sm" className="h-7 px-2 text-xs text-muted-foreground hover:text-destructive" disabled={busy}
              onClick={() => setConfirmForget(true)}>
              <Trash2 className="mr-1 h-3 w-3" />
              {t('careerCoach.memory.forget')}
            </Button>
          </div>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7 shrink-0 text-muted-foreground md:hidden"
                aria-label={t('careerCoach.memory.menu')}
                disabled={busy}
              >
                <MoreHorizontal className="h-4 w-4" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onClick={() => void run(() => coachApi.updateMemoryEntry(entry.id, { pinned: !entry.pinned }))}>
                {entry.pinned ? t('careerCoach.memory.unpin') : t('careerCoach.memory.pin')}
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => { setDraft(entry.text); setEditing(true) }}>
                {t('careerCoach.memory.edit')}
              </DropdownMenuItem>
              <DropdownMenuItem className="text-destructive focus:text-destructive" onClick={() => setConfirmForget(true)}>
                {t('careerCoach.memory.forget')}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </>
      )}
      <AlertDialog open={confirmForget} onOpenChange={setConfirmForget}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('careerCoach.memory.forgetConfirmTitle')}</AlertDialogTitle>
            <AlertDialogDescription>{t('careerCoach.memory.forgetConfirmBody')}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('careerCoach.memory.cancel')}</AlertDialogCancel>
            <AlertDialogAction
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              onClick={() => void run(() => coachApi.forgetMemoryEntry(entry.id), t('careerCoach.memory.forgotten'))}
            >
              {t('careerCoach.memory.forget')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </li>
  )
}

function AddRow({ context, onAdded }: { context: string; onAdded: () => Promise<void> }) {
  const { t } = useTranslation()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)

  const add = async () => {
    const value = text.trim()
    if (!value) return
    setBusy(true)
    try {
      await coachApi.addMemoryEntry(context, value)
      setText('')
      await onAdded()
      toast.success(t('careerCoach.memory.added'))
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form
      className="flex items-center gap-2"
      onSubmit={(e) => { e.preventDefault(); void add() }}
    >
      <Input
        value={text}
        onChange={(e) => setText(e.target.value.slice(0, 400))}
        placeholder={t('careerCoach.memory.addPlaceholder')}
        aria-label={t('careerCoach.memory.addPlaceholder')}
        className="h-8 text-sm"
        disabled={busy}
      />
      <Button type="submit" size="sm" variant="outline" disabled={busy || !text.trim()}>
        {t('careerCoach.memory.add')}
      </Button>
    </form>
  )
}
