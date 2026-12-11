import { useEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { AlertCircle, BadgeCheck, ShieldAlert } from 'lucide-react'
import { api, ApiError } from '../api'
import AuthShell from '@/components/auth/AuthShell'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { safeHttpUrl, sameHost } from '@/lib/safeUrl'
import { saveOAuthReturn } from '@/lib/oauthReturn'

/** The consent screen for apps connecting over OAuth (MCP plan, PR 9).
 * The API's /oauth/authorize checks the request and sends the browser here
 * with the same query. Wording approved by the owner on 2026-12-11. The app
 * name shown comes from the server, which only trusts known redirect hosts. */

type Preview = {
  app_name: string
  verified: boolean
  redirect_host: string
  scopes: string[]
  available: boolean
  email: string
  daily_job_cap: number
}

const SCOPE_ORDER = ['profile:read', 'profile:write', 'jobs:read', 'jobs:write'] as const
const SCOPE_KEY = {
  'profile:read': 'oauthConsent.scope.profile_read',
  'profile:write': 'oauthConsent.scope.profile_write',
  'jobs:read': 'oauthConsent.scope.jobs_read',
  'jobs:write': 'oauthConsent.scope.jobs_write',
} as const

export default function OAuthConsent() {
  const { t } = useTranslation()
  const location = useLocation()
  const nav = useNavigate()
  const params = useMemo(
    () => Object.fromEntries(new URLSearchParams(location.search).entries()),
    [location.search],
  )
  const [preview, setPreview] = useState<Preview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let alive = true
    api
      .post<Preview>('/oauth/authorize/preview', { params, approve: false })
      .then((p) => alive && setPreview(p))
      .catch((err) => {
        if (!alive) return
        if (err instanceof ApiError && err.status === 401) {
          saveOAuthReturn(location.pathname + location.search)
          nav('/login', { replace: true })
          return
        }
        setError(t('oauthConsent.invalid'))
      })
    return () => {
      alive = false
    }
  }, [params, location.pathname, location.search, nav, t])

  const decide = async (approve: boolean) => {
    setBusy(true)
    try {
      const res = await api.post<{ redirect_to: string }>('/oauth/authorize', { params, approve })
      const target = safeHttpUrl(res.redirect_to)
      if (!target || !sameHost(target, preview?.redirect_host)) throw new Error('bad redirect')
      window.location.assign(target)
    } catch {
      setBusy(false)
      setError(t('oauthConsent.failed'))
    }
  }

  const switchAccount = async () => {
    try {
      await api.post('/auth/logout')
    } catch {
      /* signed out either way */
    }
    saveOAuthReturn(location.pathname + location.search)
    window.location.assign('/login')
  }

  if (error) {
    return (
      <AuthShell>
        <div className="flex items-start gap-3 text-sm text-muted-foreground" role="alert">
          <AlertCircle className="h-5 w-5 shrink-0 text-destructive" />
          <p>{error}</p>
        </div>
      </AuthShell>
    )
  }

  if (!preview) {
    return (
      <AuthShell>
        <div className="space-y-3">
          <Skeleton className="h-6 w-3/4" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-5/6" />
        </div>
      </AuthShell>
    )
  }

  const app = preview.app_name
  const scopes = SCOPE_ORDER.filter((s) => preview.scopes.includes(s))

  return (
    <AuthShell
      footer={
        <p>
          {t('oauthConsent.signedInAs', { email: preview.email })}{' '}
          <button type="button" className="underline hover:text-foreground" onClick={switchAccount}>
            {t('oauthConsent.switchAccount')}
          </button>
        </p>
      }
    >
      <h1 className="text-lg font-semibold tracking-tight text-foreground">
        {t('oauthConsent.title', { app })}
      </h1>
      <p className="mt-2 flex items-center gap-1.5 text-sm text-muted-foreground">
        {preview.verified ? (
          <>
            <BadgeCheck className="h-4 w-4 text-primary" aria-hidden />
            {t('oauthConsent.verified', { host: preview.redirect_host })}
          </>
        ) : (
          <>
            <ShieldAlert className="h-4 w-4 text-amber-600" aria-hidden />
            {t('oauthConsent.unverified', { host: preview.redirect_host })}
          </>
        )}
      </p>

      {!preview.available ? (
        <div className="mt-6 space-y-4">
          <p className="text-sm text-muted-foreground">{t('oauthConsent.unavailable')}</p>
          <Button variant="outline" disabled={busy} onClick={() => decide(false)}>
            {t('oauthConsent.back')}
          </Button>
        </div>
      ) : (
        <>
          <h2 className="mt-6 text-sm font-medium text-foreground">{t('oauthConsent.canTitle')}</h2>
          <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm text-muted-foreground">
            {scopes.map((s) => (
              <li key={s}>
                {t(SCOPE_KEY[s], { cap: preview.daily_job_cap })}
              </li>
            ))}
          </ul>
          <p className="mt-4 text-sm text-muted-foreground">
            <span className="font-medium text-foreground">{t('oauthConsent.cannotTitle')}</span>{' '}
            {t('oauthConsent.cannot')}
          </p>
          <p className="mt-4 text-sm text-muted-foreground">
            <span className="font-medium text-foreground">{t('oauthConsent.dataTitle')}</span>{' '}
            {t('oauthConsent.data', { app })}
          </p>
          <p className="mt-4 text-sm text-muted-foreground">{t('oauthConsent.disconnect')}</p>
          <div className="mt-6 flex justify-end gap-2">
            <Button variant="outline" disabled={busy} onClick={() => decide(false)}>
              {t('oauthConsent.cancel')}
            </Button>
            <Button disabled={busy} onClick={() => decide(true)}>
              {t('oauthConsent.allow')}
            </Button>
          </div>
        </>
      )}
    </AuthShell>
  )
}
