import { useCallback, useEffect, useId, useState } from 'react'
import { ChevronDown, Loader2, X } from 'lucide-react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { practiceApi } from '@/api'
import type { CoachAction } from '@/types'
import {
  ACTION_TEXT_MAX,
  MAX_OPEN_ACTIONS,
  actionErrorKind,
  isOverdue,
  localToday,
  splitActions,
  type ActionErrorKind,
} from '@/lib/practice'
import { fmtDate } from '@/lib/dates'
import { cn } from '@/lib/utils'
import { SectionCard } from '@/components/app/SectionCard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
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

const ERROR_KEY = {
  rejected: 'practice.client.actions.errors.rejected',
  empty: 'practice.client.actions.errors.empty',
  too_many: 'practice.client.actions.errors.too_many',
  resolved: 'practice.client.actions.errors.resolved',
  rate_limited: 'practice.client.actions.errors.rate_limited',
  gone: 'practice.client.actions.errors.unknown',
  unknown: 'practice.client.actions.errors.unknown',
} as const satisfies Record<ActionErrorKind, string>

type Load = { status: 'loading' } | { status: 'ok'; actions: CoachAction[] } | { status: 'error' }

type Props = {
  clientId: string
  /** First name, or the translated "Your client". */
  name: string
  /** Called after add / withdraw so the brief's counts can move. */
  onChanged: () => void
  /** The link is no longer active (404). */
  onGone: () => void
}

/** The coach's own next steps for this client. Shown whatever the client
 * shared: it is the coach's content, not the client's. */
export function ClientActions({ clientId, name, onChanged, onGone }: Props) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const uid = useId()
  const [load, setLoad] = useState<Load>({ status: 'loading' })
  const [text, setText] = useState('')
  const [due, setDue] = useState('')
  const [adding, setAdding] = useState(false)
  const [error, setError] = useState<ActionErrorKind | null>(null)
  const [target, setTarget] = useState<CoachAction | null>(null)
  const [withdrawing, setWithdrawing] = useState(false)
  const [withdrawError, setWithdrawError] = useState<ActionErrorKind | null>(null)

  const fetchActions = useCallback(() => {
    return practiceApi
      .actions(clientId)
      .then((actions) => setLoad({ status: 'ok', actions }))
      .catch((e) => {
        if (actionErrorKind(e) === 'gone') onGone()
        else setLoad((prev) => (prev.status === 'ok' ? prev : { status: 'error' }))
      })
  }, [clientId, onGone])

  useEffect(() => {
    void fetchActions()
  }, [fetchActions])

  const { open, answered } = splitActions(load.status === 'ok' ? load.actions : [])
  const full = open.length >= MAX_OPEN_ACTIONS
  const trimmed = text.trim()

  const add = async () => {
    if (!trimmed || adding || full) return
    setAdding(true)
    setError(null)
    try {
      await practiceApi.addAction(clientId, { text: trimmed, due_date: due || null })
      setText('')
      setDue('')
      toast.success(t('practice.client.actions.added'))
      await Promise.all([fetchActions(), Promise.resolve(onChanged())])
    } catch (e) {
      const kind = actionErrorKind(e)
      if (kind === 'gone') onGone()
      else {
        setError(kind)
        // The list may be stale (e.g. 5 open already): refresh quietly.
        if (kind === 'too_many') void fetchActions()
      }
    } finally {
      setAdding(false)
    }
  }

  const withdraw = async () => {
    if (!target) return
    setWithdrawing(true)
    setWithdrawError(null)
    try {
      await practiceApi.withdrawAction(clientId, target.id)
      setTarget(null)
      toast.success(t('practice.client.actions.withdrawn'))
      await Promise.all([fetchActions(), Promise.resolve(onChanged())])
    } catch (e) {
      const kind = actionErrorKind(e)
      if (kind === 'gone') onGone()
      else {
        setWithdrawError(kind)
        // Already answered by the client: show it as answered.
        if (kind === 'resolved') void fetchActions()
      }
    } finally {
      setWithdrawing(false)
    }
  }

  const inputId = `${uid}-text`
  const dueId = `${uid}-due`
  const hintId = `${uid}-hint`
  const errId = `${uid}-err`

  return (
    <section aria-labelledby={`${uid}-title`} className="mb-8">
      <SectionCard padding="sm" className="min-w-0 space-y-4 md:p-5">
        <div className="space-y-1">
          <h2 id={`${uid}-title`} className="t-section text-foreground">
            {t('practice.client.actions.title', { name })}
          </h2>
          <p className="text-sm text-muted-foreground">{t('practice.client.actions.intro', { name })}</p>
        </div>

        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault()
            void add()
          }}
        >
          <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <div className="min-w-0 flex-1 space-y-1.5">
              <Label htmlFor={inputId}>{t('practice.client.actions.textLabel')}</Label>
              <Input
                id={inputId}
                value={text}
                maxLength={ACTION_TEXT_MAX}
                onChange={(e) => {
                  setText(e.target.value)
                  if (error) setError(null)
                }}
                disabled={full}
                placeholder={t('practice.client.actions.placeholder')}
                aria-describedby={[hintId, error ? errId : null].filter(Boolean).join(' ')}
                aria-invalid={error ? true : undefined}
              />
            </div>
            <div className="space-y-1.5 sm:w-40">
              <Label htmlFor={dueId}>{t('practice.client.actions.dueLabel')}</Label>
              <Input
                id={dueId}
                type="date"
                value={due}
                min={localToday()}
                onChange={(e) => setDue(e.target.value)}
                disabled={full}
              />
            </div>
            <Button type="submit" className="shrink-0" disabled={full || adding || !trimmed}>
              {adding && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden />}
              {t('practice.client.actions.add')}
            </Button>
          </div>
          <div id={hintId} className="flex items-start justify-between gap-3 text-xs text-muted-foreground">
            <span>
              {full
                ? t('practice.client.actions.limitReached', { max: MAX_OPEN_ACTIONS, name })
                : t('practice.client.actions.hint', { max: MAX_OPEN_ACTIONS })}
            </span>
            <span className="shrink-0 tabular-nums" aria-label={t('practice.client.actions.counterAria', { count: text.length, max: ACTION_TEXT_MAX })}>
              {text.length}/{ACTION_TEXT_MAX}
            </span>
          </div>
          {error && (
            <p id={errId} role="alert" className="text-sm text-destructive">
              {t(ERROR_KEY[error], { max: MAX_OPEN_ACTIONS })}
            </p>
          )}
        </form>

        {load.status === 'loading' && (
          <div className="space-y-2" aria-hidden>
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        )}

        {load.status === 'error' && (
          <div className="space-y-2">
            <p className="text-sm text-destructive" role="alert">{t('practice.client.actions.loadFailed')}</p>
            <Button variant="outline" size="sm" onClick={() => { setLoad({ status: 'loading' }); void fetchActions() }}>
              {t('common.tryAgain')}
            </Button>
          </div>
        )}

        {load.status === 'ok' && (
          <>
            {open.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t('practice.client.actions.empty', { name })}</p>
            ) : (
              <ul className="divide-y divide-border rounded-md border border-border" aria-label={t('practice.client.actions.openLabel')}>
                {open.map((a) => (
                  <li key={a.id} className="flex items-start justify-between gap-3 p-3">
                    <div className="min-w-0 space-y-1">
                      <p className="whitespace-pre-wrap break-words text-sm text-foreground">{a.text}</p>
                      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                        {a.due_date && <span>{t('practice.client.actions.due', { date: fmtDate(a.due_date, lang) })}</span>}
                        {isOverdue(a.due_date) && (
                          <span className="inline-flex items-center rounded-full bg-attention-tint px-2 py-0.5 font-medium text-attention">
                            {t('practice.client.actions.overdue')}
                          </span>
                        )}
                      </p>
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="h-8 w-8 shrink-0"
                      aria-label={t('practice.client.actions.withdrawAria', { text: a.text })}
                      onClick={() => { setWithdrawError(null); setTarget(a) }}
                    >
                      <X className="h-4 w-4" aria-hidden />
                    </Button>
                  </li>
                ))}
              </ul>
            )}

            {answered.length > 0 && (
              <Collapsible>
                <CollapsibleTrigger className="group flex items-center gap-1.5 rounded-sm text-sm font-medium text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                  <ChevronDown className="h-4 w-4 transition-transform group-data-[state=open]:rotate-180" aria-hidden />
                  {t('practice.client.actions.answered', { count: answered.length })}
                </CollapsibleTrigger>
                <CollapsibleContent>
                  <ul className="mt-2 space-y-2">
                    {answered.map((a) => (
                      <li key={a.id} className="rounded-md bg-muted/40 p-3">
                        <p className="whitespace-pre-wrap break-words text-sm text-foreground">{a.text}</p>
                        <p className="mt-1 text-xs text-muted-foreground">
                          <span className={cn('font-medium', a.status === 'done' ? 'text-ok' : 'text-muted-foreground')}>
                            {t(a.status === 'done' ? 'practice.client.actions.statusDone' : 'practice.client.actions.statusDropped')}
                          </span>
                          {a.resolved_at && <> · {t('practice.client.actions.answeredOn', { date: fmtDate(a.resolved_at, lang) })}</>}
                        </p>
                        {a.client_note && (
                          // Plain text on purpose: written by the client.
                          <p className="mt-1.5 whitespace-pre-wrap break-words text-sm text-foreground">
                            <span className="text-muted-foreground">{t('practice.client.actions.theirNote', { name })} </span>
                            {a.client_note}
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                </CollapsibleContent>
              </Collapsible>
            )}
          </>
        )}
      </SectionCard>

      <AlertDialog open={target !== null} onOpenChange={(o) => !withdrawing && !o && setTarget(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('practice.client.actions.withdrawTitle')}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('practice.client.actions.withdrawBody', { name })}
              {target && <span className="mt-2 block break-words font-medium text-foreground">{target.text}</span>}
            </AlertDialogDescription>
          </AlertDialogHeader>
          {withdrawError && (
            <p role="alert" className="text-sm text-destructive">{t(ERROR_KEY[withdrawError], { max: MAX_OPEN_ACTIONS })}</p>
          )}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={withdrawing}>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction
              disabled={withdrawing}
              onClick={(e) => {
                e.preventDefault() // stay open until the request settles
                void withdraw()
              }}
            >
              {withdrawing && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden />}
              {t('practice.client.actions.withdrawConfirm')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  )
}
