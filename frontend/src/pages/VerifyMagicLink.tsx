import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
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

    api
      .get<{ ok: boolean; is_new_account: boolean }>(
        `/auth/verify?token=${encodeURIComponent(token)}`,
      )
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
  }, [])

  if (error) {
    return (
      <div className="min-h-full flex items-center justify-center p-8 bg-background">
        <div className="max-w-sm w-full rounded-lg border border-hairline bg-card p-7 shadow-xs text-center space-y-4">
          <p className="text-display text-lg font-medium tracking-tight text-destructive">{t('auth.verify.failedTitle')}</p>
          <p className="text-muted-foreground text-sm leading-relaxed">{error}</p>
          <Button asChild variant="outline">
            <a href="/">{t('auth.verify.backToLogin')}</a>
          </Button>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-full flex items-center justify-center p-8 bg-background">
      <div className="flex items-center gap-2 text-muted-foreground text-sm">
        <Loader2 className="h-4 w-4 animate-spin" />
        {t('auth.verify.signingIn')}
      </div>
    </div>
  )
}
