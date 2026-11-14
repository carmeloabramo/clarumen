import { useEffect, useId, useRef, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { coachLinkApi } from '@/api'
import type { MyCoachAction } from '@/types'
import { fmtDate } from '@/lib/dates'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

const NOTE_MAX = 500

/** Group actions by coach, keeping the API order inside and between groups. */
function groupByCoach(actions: MyCoachAction[]): { coach: string; items: MyCoachAction[] }[] {
  const groups = new Map<string, MyCoachAction[]>()
  for (const a of actions) groups.set(a.coach_name, [...(groups.get(a.coach_name) ?? []), a])
  return [...groups].map(([coach, items]) => ({ coach, items }))
}

/**
 * Next steps a human coach set for the user. Own group, deliberately apart
 * from the AI coach's commitment check-in. The fetch is optional: any failure
 * renders nothing and never touches the rest of Home.
 */
export default function CoachActions() {
  const [actions, setActions] = useState<MyCoachAction[]>([])

  useEffect(() => {
    let ignore = false
    coachLinkApi
      .actions()
      .then((a) => { if (!ignore) setActions(a) })
      .catch(() => undefined)
    return () => { ignore = true }
  }, [])

  if (actions.length === 0) return null

  return (
    <div className="space-y-8">
      {groupByCoach(actions).map(({ coach, items }) => (
        <CoachGroup
          key={coach}
          coach={coach}
          items={items}
          onResolved={(id) => setActions((prev) => prev.filter((a) => a.id !== id))}
        />
      ))}
    </div>
  )
}

function CoachGroup({
  coach,
  items,
  onResolved,
}: {
  coach: string
  items: MyCoachAction[]
  onResolved: (id: string) => void
}) {
  const { t } = useTranslation()
  const headingId = useId()
  return (
    <section aria-labelledby={headingId}>
      <header className="mb-4">
        <h2 id={headingId} className="t-section break-words text-foreground">
          {t('myCoach.actions.heading', { name: coach })}
        </h2>
      </header>
      <ul className="space-y-3">
        {items.map((a) => (
          <li key={a.id}>
            <ActionRow action={a} onResolved={() => onResolved(a.id)} />
          </li>
        ))}
      </ul>
    </section>
  )
}

function ActionRow({ action, onResolved }: { action: MyCoachAction; onResolved: () => void }) {
  const { t, i18n } = useTranslation()
  const noteId = useId()
  const [choice, setChoice] = useState<'done' | 'dropped' | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const noteRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (choice) noteRef.current?.focus()
  }, [choice])

  const confirm = async () => {
    if (!choice) return
    setBusy(true)
    try {
      const trimmed = note.trim()
      await coachLinkApi.resolveAction(action.id, {
        status: choice,
        ...(trimmed ? { note: trimmed } : {}),
      })
      toast.success(t(choice === 'done' ? 'myCoach.actions.toastDone' : 'myCoach.actions.toastDropped'))
      onResolved()
    } catch {
      toast.error(t('myCoach.actions.failed'))
      setBusy(false)
    }
  }

  return (
    <Card className="shadow-xs border-0">
      <CardContent className="p-4">
        <p className="eyebrow mb-1.5">{t('myCoach.actions.eyebrow')}</p>
        <p className="whitespace-pre-wrap break-words text-sm font-medium text-foreground">{action.text}</p>
        {action.due_date && (
          <p className="mt-0.5 text-sm text-muted-foreground">
            {t('myCoach.actions.due', { date: fmtDate(action.due_date, i18n.language) })}
          </p>
        )}
        {choice === null ? (
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" onClick={() => setChoice('done')}>{t('myCoach.actions.done')}</Button>
            <Button size="sm" variant="outline" onClick={() => setChoice('dropped')}>{t('myCoach.actions.notDoing')}</Button>
          </div>
        ) : (
          <form
            className="mt-3 space-y-2"
            onSubmit={(e) => {
              e.preventDefault()
              void confirm()
            }}
          >
            <p className="text-xs font-medium text-foreground">
              {t(choice === 'done' ? 'myCoach.actions.choiceDone' : 'myCoach.actions.choiceDropped')}
            </p>
            <Label htmlFor={noteId} className="block text-sm font-normal">
              {t('myCoach.actions.noteLabel', { name: action.coach_name })}
            </Label>
            <Input
              ref={noteRef}
              id={noteId}
              value={note}
              maxLength={NOTE_MAX}
              onChange={(e) => setNote(e.target.value)}
              disabled={busy}
              className="text-sm"
              aria-describedby={`${noteId}-hint`}
            />
            <p id={`${noteId}-hint`} className="text-xs text-muted-foreground">
              {t('myCoach.actions.noteHint', { name: action.coach_name })}
            </p>
            <div className="flex gap-2">
              <Button size="sm" type="submit" disabled={busy}>
                {busy && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden />}
                {t('myCoach.actions.confirm')}
              </Button>
              <Button size="sm" type="button" variant="ghost" disabled={busy} onClick={() => { setChoice(null); setNote('') }}>
                {t('common.cancel')}
              </Button>
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  )
}
