import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import { api } from '../api'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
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

type AuthSessionRow = {
  id: string
  created_at: string
  last_seen_at: string
  ua: string | null
  ip: string | null
  is_current: boolean
}

function shortUA(ua: string | null): string {
  // Best-effort browser-name extraction without a UA-parsing dep.
  // Falls back to a truncated raw string for shapes we don't recognise —
  // the user gets enough signal to spot "the laptop I never use" without
  // shipping ua-parser-js for a feature that's used once a quarter.
  if (!ua) return '—'
  const lc = ua.toLowerCase()
  let browser = 'Unknown browser'
  if (lc.includes('edg/')) browser = 'Edge'
  else if (lc.includes('chrome/') && !lc.includes('chromium')) browser = 'Chrome'
  else if (lc.includes('firefox/')) browser = 'Firefox'
  else if (lc.includes('safari/') && !lc.includes('chrome')) browser = 'Safari'
  else return ua.slice(0, 64) + (ua.length > 64 ? '…' : '')

  let os = ''
  if (lc.includes('windows')) os = 'Windows'
  else if (lc.includes('mac os x') || lc.includes('macintosh')) os = 'macOS'
  else if (lc.includes('android')) os = 'Android'
  else if (lc.includes('iphone') || lc.includes('ipad')) os = 'iOS'
  else if (lc.includes('linux')) os = 'Linux'
  return os ? `${browser} on ${os}` : browser
}

function relativeAge(iso: string, t: TFunction): string {
  const now = Date.now()
  const then = new Date(iso).getTime()
  if (Number.isNaN(then)) return '—'
  const diffMin = Math.floor((now - then) / 60_000)
  if (diffMin < 1) return t('settingsSessions.ageJustNow')
  if (diffMin < 60) return t('settingsSessions.ageMinutesAgo', { count: diffMin })
  const diffHr = Math.floor(diffMin / 60)
  if (diffHr < 24) return t('settingsSessions.ageHoursAgo', { count: diffHr })
  const diffDay = Math.floor(diffHr / 24)
  if (diffDay < 30) return t('settingsSessions.ageDaysAgo', { count: diffDay })
  // Past 30 days: native locale date formatting via the i18n language.
  return new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

export default function ActiveSessionsPanel() {
  const { t } = useTranslation()
  const [sessions, setSessions] = useState<AuthSessionRow[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmRevokeAll, setConfirmRevokeAll] = useState(false)

  const reload = async () => {
    setError(null)
    try {
      const data = await api.get<AuthSessionRow[]>('/auth/sessions')
      setSessions(data)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  useEffect(() => {
    void reload()
  }, [])

  const revoke = async (id: string) => {
    setBusy(true)
    setError(null)
    try {
      await api.delete(`/auth/sessions/${id}`)
      await reload()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const revokeAll = async () => {
    setConfirmRevokeAll(false)
    setBusy(true)
    setError(null)
    try {
      await api.post('/auth/sessions/revoke-all')
      await reload()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (sessions === null) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-4 w-48" />
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-full" />
      </div>
    )
  }

  const otherCount = sessions.filter((s) => !s.is_current).length

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground leading-relaxed">
        {t('settingsSessions.intro')}
      </p>
      {error && <p className="text-destructive text-sm">{error}</p>}
      <div className="space-y-2">
        {sessions.map((s) => (
          <div
            key={s.id}
            className="flex items-start justify-between gap-4 rounded-md border border-hairline bg-card px-4 py-3"
          >
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <p className="text-sm font-medium text-foreground truncate">
                  {shortUA(s.ua)}
                </p>
                {s.is_current && <Badge variant="secondary">{t('settingsSessions.thisDevice')}</Badge>}
              </div>
              <p className="text-xs text-muted-foreground mt-1">
                {t('settingsSessions.lastSeen', { age: relativeAge(s.last_seen_at, t) })}
                {s.ip && (
                  <>
                    {' · '}
                    <span className="font-mono">{s.ip}</span>
                  </>
                )}
              </p>
            </div>
            {!s.is_current && (
              <Button
                variant="outline"
                size="sm"
                disabled={busy}
                onClick={() => revoke(s.id)}
                className="shrink-0"
              >
                {t('settingsSessions.revoke')}
              </Button>
            )}
          </div>
        ))}
      </div>

      {otherCount > 0 && (
        <div className="flex items-center justify-between gap-4 pt-2">
          <p className="text-xs text-muted-foreground max-w-prose">
            {t('settingsSessions.revokeAllHint', { count: otherCount })}
          </p>
          <Button
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => setConfirmRevokeAll(true)}
            className="shrink-0"
          >
            {t('settingsSessions.revokeAll')}
          </Button>
        </div>
      )}

      <AlertDialog open={confirmRevokeAll} onOpenChange={setConfirmRevokeAll}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('settingsSessions.confirmRevokeAllTitle')}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('settingsSessions.confirmRevokeAllBody', { count: otherCount })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={revokeAll}>
              {t('settingsSessions.revokeAll')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
