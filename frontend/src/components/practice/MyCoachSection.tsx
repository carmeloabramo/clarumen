import { useCallback, useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { coachLinkApi } from '@/api'
import type { CoachLink, ShareFlags, ShareScope } from '@/types'
import { NO_SHARING, pendingInvites, sharesNothing } from '@/lib/practice'
import { SectionCard } from '@/components/app/SectionCard'
import { Button } from '@/components/ui/button'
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
import { ShareScopeToggles } from './ShareScopeToggles'
import { formatDate } from '@/lib/formatDate'

function flagsOf(l: ShareFlags): ShareFlags {
  return {
    share_profile: l.share_profile,
    share_strategy: l.share_strategy,
    share_search: l.share_search,
  }
}

/** Settings "My coach" card. Renders NOTHING when the account has no
 * invitation and no active link (the 99% case) — and also when the fetch
 * fails, so a backend hiccup never paints an error on a page most users
 * visit for something else. */
export function MyCoachSection() {
  const { t, i18n } = useTranslation()
  const location = useLocation()
  const [links, setLinks] = useState<CoachLink[] | null>(null)

  useEffect(() => {
    let ignore = false
    coachLinkApi
      .list()
      .then((l) => { if (!ignore) setLinks(l) })
      .catch(() => { if (!ignore) setLinks([]) })
    return () => { ignore = true }
  }, [])

  // The browser can't scroll to #my-coach on arrival: the element only exists
  // after the async fetch above. Do it once the links have rendered.
  const hasLinks = (links?.length ?? 0) > 0
  useEffect(() => {
    if (hasLinks && location.hash === '#my-coach') {
      document.getElementById('my-coach')?.scrollIntoView({ block: 'start' })
    }
  }, [hasLinks, location.hash])

  const replace = useCallback((next: CoachLink) => {
    setLinks((prev) => (prev ?? []).map((l) => (l.id === next.id ? next : l)))
  }, [])
  const drop = useCallback((id: string) => {
    setLinks((prev) => (prev ?? []).filter((l) => l.id !== id))
  }, [])

  if (!links || links.length === 0) return null

  const invites = pendingInvites(links)
  const active = links.filter((l) => l.status === 'active')

  return (
    <section id="my-coach" className="scroll-mt-20">
      <SectionCard padding="lg">
        <h2 className="t-section text-foreground">{t('myCoach.title')}</h2>
        <p className="mt-1 mb-4 text-sm text-muted-foreground">{t('myCoach.intro')}</p>
        <div className="space-y-6">
          {invites.map((l) => (
            <PendingInvite
              key={l.id}
              link={l}
              onAccepted={(next) => {
                replace(next)
                toast.success(t('myCoach.accepted', { name: next.coach_name }))
              }}
              onDeclined={() => {
                drop(l.id)
                toast.success(t('myCoach.declined'))
              }}
            />
          ))}
          {active.map((l) => (
            <ActiveLink
              key={l.id}
              link={l}
              dateLocale={i18n.language}
              onUpdated={replace}
              onStopped={() => {
                drop(l.id)
                toast.success(t('myCoach.stopped'))
              }}
            />
          ))}
        </div>
      </SectionCard>
    </section>
  )
}

function PendingInvite({
  link,
  onAccepted,
  onDeclined,
}: {
  link: CoachLink
  onAccepted: (next: CoachLink) => void
  onDeclined: () => void
}) {
  const { t } = useTranslation()
  // All three start OFF: the client must make an explicit choice.
  const [flags, setFlags] = useState<ShareFlags>(NO_SHARING)
  const [busy, setBusy] = useState<'accept' | 'decline' | null>(null)

  const run = async (kind: 'accept' | 'decline') => {
    setBusy(kind)
    try {
      if (kind === 'accept') onAccepted(await coachLinkApi.accept(link.id, flags))
      else {
        await coachLinkApi.decline(link.id)
        onDeclined()
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
      setBusy(null)
    }
  }

  return (
    <div className="rounded-lg border border-border p-4 md:p-5">
      <p className="text-sm font-medium text-foreground break-words">
        {t('myCoach.invitedBy', { name: link.coach_name, email: link.coach_email })}
      </p>
      {link.note && (
        <figure className="mt-3 rounded-md bg-secondary px-3 py-2">
          <figcaption className="text-xs text-muted-foreground">{t('myCoach.noteLabel')}</figcaption>
          {/* Plain text on purpose: the note is written by another user. */}
          <blockquote className="mt-0.5 whitespace-pre-wrap break-words text-sm text-foreground">
            {link.note}
          </blockquote>
        </figure>
      )}
      <h3 className="mt-4 text-sm font-medium text-foreground">{t('myCoach.shareHeading')}</h3>
      <ShareScopeToggles
        value={flags}
        onChange={(scope, next) => setFlags((f) => ({ ...f, [scope]: next }))}
        disabled={busy !== null}
      />
      {sharesNothing(flags) && (
        <p className="mt-3 text-xs text-muted-foreground" role="status">
          {t('myCoach.acceptNothingNote')}
        </p>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        <Button onClick={() => void run('accept')} disabled={busy !== null}>
          {busy === 'accept' && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden />}
          {t('myCoach.accept')}
        </Button>
        <Button variant="outline" onClick={() => void run('decline')} disabled={busy !== null}>
          {busy === 'decline' && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden />}
          {t('myCoach.decline')}
        </Button>
      </div>
    </div>
  )
}

function ActiveLink({
  link,
  dateLocale,
  onUpdated,
  onStopped,
}: {
  link: CoachLink
  dateLocale: string
  onUpdated: (next: CoachLink) => void
  onStopped: () => void
}) {
  const { t } = useTranslation()
  const [saving, setSaving] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [stopping, setStopping] = useState(false)

  const change = async (scope: ShareScope, next: boolean) => {
    setSaving(true)
    try {
      onUpdated(await coachLinkApi.update(link.id, { [scope]: next }))
      toast.success(t('myCoach.saved'))
    } catch (e) {
      // State was never optimistically flipped, so the switch simply stays put.
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setSaving(false)
    }
  }

  const stop = async () => {
    setStopping(true)
    try {
      await coachLinkApi.stopSharing(link.id)
      setConfirmOpen(false)
      onStopped()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
      setStopping(false)
    }
  }

  const since = link.responded_at
    ? formatDate(link.responded_at, undefined, dateLocale)
    : null

  return (
    <div className="rounded-lg border border-border p-4 md:p-5">
      <p className="text-sm font-medium text-foreground break-words">
        {t('myCoach.activeHeading', { name: link.coach_name, email: link.coach_email })}
      </p>
      {since && (
        <p className="mt-0.5 text-xs text-faint">{t('myCoach.connectedSince', { date: since })}</p>
      )}
      <p className="mt-2 text-xs text-muted-foreground">{t('myCoach.actions.settingsNote')}</p>
      <div className="mt-2">
        <ShareScopeToggles
          value={flagsOf(link)}
          onChange={(scope, next) => void change(scope, next)}
          disabled={saving || stopping}
        />
      </div>
      <div className="mt-4">
        <Button variant="outline" onClick={() => setConfirmOpen(true)}>
          {t('myCoach.stop')}
        </Button>
      </div>

      <AlertDialog open={confirmOpen} onOpenChange={(o) => !stopping && setConfirmOpen(o)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('myCoach.stopTitle', { name: link.coach_name })}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('myCoach.stopBody', { name: link.coach_name })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={stopping}>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction
              onClick={(e) => {
                e.preventDefault() // keep open until the request settles
                void stop()
              }}
              disabled={stopping}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            >
              {stopping && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden />}
              {t('myCoach.stopConfirm')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
