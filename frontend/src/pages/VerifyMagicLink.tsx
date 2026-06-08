import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { AlertCircle, Loader2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import AuthShell from '@/components/auth/AuthShell'
import { Button } from '@/components/ui/button'

export default function VerifyMagicLink() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const nav = useNavigate()
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const token = params.get('token')
    if (!token) {
      setError(t('auth.verify.noToken'))
      return
    }

    // Bucket A A2 — POST the token in the request body. Magic-link URL
    // lands the user on this SPA page (which a GET-only mail prefetcher
    // can reach without burning the token); only when JS runs do we
    // actually submit the token to the backend.
    api
      .post<{ ok: boolean; is_new_account: boolean }>('/auth/verify', { token })
      .then((res) => {
        // Phase 1.8: no more profile picker. Route on is_new_account from
        // the verify response — accounts < 15 min old get onboarding, the
        // rest land on /home directly. The previous version checked
        // accounts.intent_path, which incorrectly forced existing users
        // with empty intent_path (legacy accounts predating onboarding)
        // through the optimizer/searcher classification on every login.
        nav(res.is_new_account ? '/onboarding' : '/home', { replace: true })
      })
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : t('auth.verify.failedFallback'))
      })
    // Consume the single-use token once on mount; re-running would re-POST a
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

  return (
    <AuthShell>
      <div className="flex items-center justify-center gap-2 text-muted-foreground text-sm py-4">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
        {t('auth.verify.signingIn')}
      </div>
    </AuthShell>
  )
}
