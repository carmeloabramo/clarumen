import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { AlertCircle, CheckCircle2, Loader2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import AuthShell from '@/components/auth/AuthShell'
import { Button } from '@/components/ui/button'

type State = 'verifying' | 'done' | 'error'

export default function VerifyEmailChange() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const [state, setState] = useState<State>('verifying')
  const [error, setError] = useState<string | null>(null)
  const [newEmail, setNewEmail] = useState<string | null>(null)

  useEffect(() => {
    const token = params.get('token')
    if (!token) {
      setError(t('auth.verifyEmailChange.noToken'))
      setState('error')
      return
    }
    api
      .post<{ ok: boolean; email: string }>('/auth/email-change/confirm', { token })
      .then((res) => {
        setNewEmail(res.email)
        setState('done')
      })
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : t('auth.verifyEmailChange.failedFallback'))
        setState('error')
      })
    // Consume the single-use token once on mount; re-running would re-POST a
    // spent token. params/t are intentionally not deps.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  if (state === 'error') {
    return (
      <AuthShell>
        <div className="text-center space-y-4">
          <AlertCircle className="h-8 w-8 mx-auto text-muted-foreground" aria-hidden />
          <p className="text-display text-[18px] font-medium tracking-tight text-foreground">
            {t('auth.verifyEmailChange.failedTitle')}
          </p>
          <p className="text-muted-foreground text-sm leading-relaxed">{error}</p>
          <Button asChild variant="outline" size="sm">
            <a href="/login">{t('auth.verify.backToLogin')}</a>
          </Button>
        </div>
      </AuthShell>
    )
  }

  if (state === 'done') {
    return (
      <AuthShell>
        <div className="text-center space-y-4">
          <CheckCircle2 className="h-8 w-8 mx-auto text-primary" aria-hidden />
          <p className="text-display text-[18px] font-medium tracking-tight text-foreground">
            {t('auth.verifyEmailChange.doneTitle')}
          </p>
          <p className="text-muted-foreground text-sm leading-relaxed">
            {t('auth.verifyEmailChange.doneBody', { email: newEmail ?? '' })}
          </p>
          <Button asChild size="sm">
            <a href="/login">{t('auth.verifyEmailChange.signInAgain')}</a>
          </Button>
        </div>
      </AuthShell>
    )
  }

  return (
    <AuthShell>
      <div className="flex items-center justify-center gap-2 text-muted-foreground text-sm py-4">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
        {t('auth.verifyEmailChange.verifying')}
      </div>
    </AuthShell>
  )
}
