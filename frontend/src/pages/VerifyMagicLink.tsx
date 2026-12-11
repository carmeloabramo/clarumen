import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { AlertCircle, Loader2, ShieldCheck } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import AuthShell from '@/components/auth/AuthShell'
import { takeOAuthReturn } from '@/lib/oauthReturn'
import { Button } from '@/components/ui/button'

type VerifyResponse = { ok: boolean; is_new_account: boolean }

export default function VerifyMagicLink() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const nav = useNavigate()
  const [error, setError] = useState<string | null>(null)
  // Set when the link was opened in a browser other than the one that asked
  // for it (A4 login binding): the server names the account, masked, and
  // waits for an explicit "continue" before signing in.
  const [confirmFor, setConfirmFor] = useState<string | null>(null)
  const [confirming, setConfirming] = useState(false)

  const token = params.get('token')

  const verify = (confirm: boolean) =>
    api
      .post<VerifyResponse>('/auth/verify', confirm ? { token, confirm: true } : { token })
      .then((res) => {
        // Phase 1.8: no more profile picker. Route on is_new_account from
        // the verify response — signups get onboarding, the rest land on
        // /home directly.
        // Signed in from an app's connect screen: go back there (MCP OAuth).
        const back = res.is_new_account ? null : takeOAuthReturn()
        nav(back ?? (res.is_new_account ? '/onboarding' : '/home'), { replace: true })
      })
      .catch((err) => {
        const detail = err instanceof ApiError
          ? (err.detail as { code?: string; email_hint?: string; message?: string } | undefined)
          : undefined
        if (!confirm && err instanceof ApiError && err.status === 409 && detail?.code === 'confirm_sign_in') {
          setConfirmFor(detail.email_hint ?? '')
          return
        }
        setConfirmFor(null)
        setError(
          detail?.message
            ?? (err instanceof ApiError ? err.message : t('auth.verify.failedFallback')),
        )
      })

  useEffect(() => {
    if (!token) {
      setError(t('auth.verify.noToken'))
      return
    }
    // Bucket A A2 — POST the token in the request body. Magic-link URL
    // lands the user on this SPA page (which a GET-only mail prefetcher
    // can reach without burning the token); only when JS runs do we
    // actually submit the token to the backend.
    void verify(false)
    // Submit the single-use token once on mount; re-running would re-POST a
    // spent token. nav/params/t are intentionally not deps.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  if (error) {
    return (
      <AuthShell>
        <div className="text-center space-y-4">
          <AlertCircle className="h-8 w-8 mx-auto text-muted-foreground" aria-hidden />
          <p className="text-display text-[18px] font-medium tracking-tight text-foreground">
            {t('auth.verify.failedTitle')}
          </p>
          <p className="text-muted-foreground text-sm leading-relaxed">{error}</p>
          <Button asChild variant="outline" size="sm">
            <a href="/login">{t('auth.verify.backToLogin')}</a>
          </Button>
        </div>
      </AuthShell>
    )
  }

  if (confirmFor !== null) {
    return (
      <AuthShell>
        <div className="text-center space-y-4">
          <ShieldCheck className="h-8 w-8 mx-auto text-primary" aria-hidden />
          <p className="text-display text-[18px] font-medium tracking-tight text-foreground break-words">
            {t('auth.verify.confirmTitle', { email: confirmFor })}
          </p>
          <p className="text-muted-foreground text-sm leading-relaxed">
            {t('auth.verify.confirmBody')}
          </p>
          <div className="flex flex-col gap-2 sm:flex-row sm:justify-center">
            <Button
              disabled={confirming}
              onClick={() => {
                setConfirming(true)
                void verify(true).finally(() => setConfirming(false))
              }}
            >
              {confirming && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden />}
              {t('auth.verify.confirmContinue')}
            </Button>
            <Button asChild variant="outline">
              <a href="/login">{t('auth.verify.confirmNotMe')}</a>
            </Button>
          </div>
        </div>
      </AuthShell>
    )
  }

  return (
    <AuthShell>
      <div className="flex items-center justify-center gap-2 text-muted-foreground text-sm py-4">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
        {t('auth.verify.signingIn')}
      </div>
    </AuthShell>
  )
}
