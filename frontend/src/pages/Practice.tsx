import { useCallback, useEffect, useState } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { Loader2, UserPlus, Users } from 'lucide-react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { api, ApiError, practiceApi } from '@/api'
import type { Account, ClientLink } from '@/types'
import {
  SHARE_SCOPES,
  inviteErrorKind,
  looksLikeEmail,
  sharedScopes,
  sharesNothing,
  sortClients,
  type InviteErrorKind,
} from '@/lib/practice'
import { fmtDate } from '@/lib/dates'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState } from '@/components/app/EmptyState'
import { SectionCard } from '@/components/app/SectionCard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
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
import { cn } from '@/lib/utils'

const NOTE_MAX = 500

const STATUS_KEY = {
  invited: 'practice.status.invited',
  active: 'practice.status.active',
  declined: 'practice.status.declined',
  revoked: 'practice.status.revoked',
} as const satisfies Record<ClientLink['status'], string>

const SCOPE_KEY = {
  share_profile: 'practice.scopes.profile',
  share_strategy: 'practice.scopes.strategy',
  share_search: 'practice.scopes.search',
} as const satisfies Record<(typeof SHARE_SCOPES)[number], string>

const ERROR_KEY = {
  already_linked: 'practice.invite.errors.already_linked',
  declined: 'practice.invite.errors.declined',
  self_invite: 'practice.invite.errors.self_invite',
  invalid_email: 'practice.invite.errors.invalid_email',
  rate_limited: 'practice.invite.errors.rate_limited',
  unknown: 'common.error',
} as const satisfies Record<InviteErrorKind, string>

const STATUS_VARIANT: Record<ClientLink['status'], 'default' | 'secondary' | 'outline'> = {
  active: 'default',
  invited: 'secondary',
  declined: 'outline',
  revoked: 'outline',
}

type Gate = 'checking' | 'allowed' | 'denied'

/** Coach-side "Clients" page. Internally named practice/practitioner so it
 * never gets confused with the AI Coach (/coach, Coach*). */
export default function Practice() {
  const { t, i18n } = useTranslation()
  const [gate, setGate] = useState<Gate>('checking')
  const [clients, setClients] = useState<ClientLink[] | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [inviteOpen, setInviteOpen] = useState(false)
  const [removeTarget, setRemoveTarget] = useState<ClientLink | null>(null)

  const load = useCallback(() => {
    setLoadFailed(false)
    practiceApi
      .clients()
      .then(setClients)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 403) setGate('denied')
        else setLoadFailed(true)
      })
  }, [])

  useEffect(() => {
    let ignore = false
    api
      .get<Account>('/accounts/me')
      .then((me) => {
        if (ignore) return
        if (me.is_practitioner) {
          setGate('allowed')
          load()
        } else setGate('denied')
      })
      .catch(() => { if (!ignore) setGate('denied') })
    return () => { ignore = true }
  }, [load])

  if (gate === 'denied') return <Navigate to="/home" replace />

  const inviteButton = (
    <Button onClick={() => setInviteOpen(true)} disabled={gate !== 'allowed'}>
      <UserPlus className="mr-2 h-4 w-4" aria-hidden />
      {t('practice.invite.button')}
    </Button>
  )

  return (
    <PageContainer size="md">
      <PageHeader
        title={t('practice.title')}
        description={t('practice.description')}
        actions={inviteButton}
      />

      {loadFailed ? (
        <div className="space-y-3">
          <p className="text-sm text-destructive" role="alert">{t('practice.loadFailed')}</p>
          <Button variant="outline" size="sm" onClick={load}>{t('common.tryAgain')}</Button>
        </div>
      ) : gate === 'checking' || clients === null ? (
        <div className="space-y-3">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-20 w-full" />
        </div>
      ) : clients.length === 0 ? (
        <EmptyState
          icon={<Users className="h-5 w-5" aria-hidden />}
          title={t('practice.empty.title')}
          description={
            <>
              {t('practice.empty.description')}
              <ol className="mt-3 list-decimal space-y-1 pl-5 text-left">
                <li>{t('practice.empty.step1')}</li>
                <li>{t('practice.empty.step2')}</li>
                <li>{t('practice.empty.step3')}</li>
              </ol>
            </>
          }
          action={inviteButton}
        />
      ) : (
        <ul className="space-y-3">
          {sortClients(clients).map((c) => (
            <ClientRow
              key={c.id}
              client={c}
              dateLocale={i18n.language}
              onRemove={() => setRemoveTarget(c)}
            />
          ))}
        </ul>
      )}

      <InviteDialog
        open={inviteOpen}
        onOpenChange={setInviteOpen}
        onInvited={(link) => {
          setClients((prev) => [link, ...(prev ?? []).filter((c) => c.id !== link.id)])
          toast.success(t('practice.invite.sent', { email: link.client_email }))
        }}
      />

      <RemoveDialog
        target={removeTarget}
        onClose={() => setRemoveTarget(null)}
        onRemoved={(id) => {
          setClients((prev) => (prev ?? []).filter((c) => c.id !== id))
          toast.success(t('practice.removed'))
        }}
      />
    </PageContainer>
  )
}

function displayName(c: ClientLink, fallback: string): string {
  return c.client_name?.trim() || c.client_email || fallback
}

function ClientRow({
  client: c,
  dateLocale,
  onRemove,
}: {
  client: ClientLink
  dateLocale: string
  onRemove: () => void
}) {
  const { t } = useTranslation()
  const fmt = (iso: string) => fmtDate(iso, dateLocale)
  const name = displayName(c, t('practice.unnamed'))
  const shared = sharedScopes(c)

  return (
    <li>
      <SectionCard padding="sm" className="md:p-5">
        <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
          <div className="min-w-0 space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="min-w-0 break-words text-sm font-medium text-foreground">{name}</span>
              <Badge variant={STATUS_VARIANT[c.status]}>{t(STATUS_KEY[c.status])}</Badge>
            </div>
            {c.client_name && (
              <p className="break-all text-xs text-muted-foreground">{c.client_email}</p>
            )}

            {/* Only an active link shares anything; the other states say
                what is going on instead of showing three empty chips. */}
            {c.status === 'active' ? (
              <div className="flex flex-wrap items-center gap-1.5" aria-label={t('practice.sharing')}>
                {sharesNothing(c) ? (
                  <span className="text-xs text-muted-foreground">{t('practice.sharingNothing')}</span>
                ) : (
                  shared.map((s) => (
                    <span
                      key={s}
                      className="inline-flex items-center rounded-full bg-ok-tint px-2.5 py-0.5 text-xs font-medium text-ok"
                    >
                      {t(SCOPE_KEY[s])}
                    </span>
                  ))
                )}
              </div>
            ) : c.status === 'invited' ? (
              <p className="text-xs text-muted-foreground">{t('practice.awaiting')}</p>
            ) : null}

            <p className={cn('flex flex-wrap gap-x-3 text-xs text-faint')}>
              <span>{t('practice.invitedOn', { date: fmt(c.invited_at) })}</span>
              {c.responded_at && (
                <span>{t('practice.respondedOn', { date: fmt(c.responded_at) })}</span>
              )}
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2 self-start">
            {c.status === 'active' && (
              <Button asChild size="sm">
                <Link to={`/practice/clients/${c.id}`} aria-label={t('practice.client.openAria', { name })}>
                  {t('practice.client.open')}
                </Link>
              </Button>
            )}
            <Button
              variant="outline"
              size="sm"
              onClick={onRemove}
              aria-label={t('practice.removeAria', { name })}
            >
              {t('practice.remove')}
            </Button>
          </div>
        </div>
      </SectionCard>
    </li>
  )
}

function InviteDialog({
  open,
  onOpenChange,
  onInvited,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onInvited: (link: ClientLink) => void
}) {
  const { t } = useTranslation()
  const [email, setEmail] = useState('')
  const [note, setNote] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<InviteErrorKind | null>(null)

  const close = (o: boolean) => {
    if (sending) return
    onOpenChange(o)
    if (!o) {
      setEmail('')
      setNote('')
      setError(null)
    }
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!looksLikeEmail(email)) {
      setError('invalid_email')
      return
    }
    setSending(true)
    setError(null)
    try {
      const trimmed = note.trim()
      const link = await practiceApi.invite({
        email: email.trim(),
        ...(trimmed ? { note: trimmed } : {}),
      })
      onInvited(link)
      setSending(false)
      close(false)
    } catch (err) {
      setError(inviteErrorKind(err))
      setSending(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="sm:max-w-md">
        <form onSubmit={(e) => void submit(e)} className="space-y-4">
          <DialogHeader>
            <DialogTitle>{t('practice.invite.title')}</DialogTitle>
            <DialogDescription>{t('practice.invite.description')}</DialogDescription>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label htmlFor="practice-invite-email">{t('practice.invite.emailLabel')}</Label>
            <Input
              id="practice-invite-email"
              type="email"
              autoComplete="off"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              maxLength={255}
              placeholder={t('practice.invite.emailPlaceholder')}
              aria-invalid={error !== null && error !== 'rate_limited' && error !== 'unknown'}
              aria-describedby={error ? 'practice-invite-error' : undefined}
              required
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="practice-invite-note">{t('practice.invite.noteLabel')}</Label>
            <Textarea
              id="practice-invite-note"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={NOTE_MAX}
              rows={3}
              placeholder={t('practice.invite.notePlaceholder')}
            />
            <p className="text-right text-xs text-faint" aria-hidden>
              {note.length}/{NOTE_MAX}
            </p>
          </div>
          {error && (
            <p id="practice-invite-error" className="text-sm text-destructive" role="alert">
              {t(ERROR_KEY[error])}
            </p>
          )}
          <DialogFooter className="gap-2 sm:gap-0">
            <Button type="button" variant="outline" onClick={() => close(false)} disabled={sending}>
              {t('common.cancel')}
            </Button>
            <Button type="submit" disabled={sending || email.trim().length < 3}>
              {sending && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden />}
              {t('practice.invite.send')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function RemoveDialog({
  target,
  onClose,
  onRemoved,
}: {
  target: ClientLink | null
  onClose: () => void
  onRemoved: (id: string) => void
}) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  // Keep the last target while the close animation plays so the copy doesn't flash empty.
  const [shown, setShown] = useState<ClientLink | null>(null)
  useEffect(() => { if (target) setShown(target) }, [target])

  const name = shown ? displayName(shown, t('practice.unnamed')) : ''

  const remove = async () => {
    if (!target) return
    setBusy(true)
    try {
      await practiceApi.remove(target.id)
      onRemoved(target.id)
      onClose()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AlertDialog open={target !== null} onOpenChange={(o) => !o && !busy && onClose()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{t('practice.removeTitle')}</AlertDialogTitle>
          <AlertDialogDescription>{t('practice.removeBody', { name })}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={busy}>{t('common.cancel')}</AlertDialogCancel>
          <AlertDialogAction
            onClick={(e) => {
              e.preventDefault()
              void remove()
            }}
            disabled={busy}
            className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
          >
            {busy && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden />}
            {t('practice.removeConfirm')}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
