import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { api, ApiError, BASE } from '../../api'
import { takeOAuthReturn } from '@/lib/oauthReturn'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export type SignInMethods = { magic_link: boolean; password: boolean; google: boolean }

type LoginResponse = { ok: boolean; is_new_account: boolean }

/** Password sign-in (self-hosted installs). Signs in existing accounts only. */
export function PasswordSignIn() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (submitting) return
    setSubmitting(true)
    setError('')
    try {
      const res = await api.post<LoginResponse>('/auth/password/login', {
        email: email.trim().toLowerCase(),
        password,
      })
      const back = res.is_new_account ? null : takeOAuthReturn()
      nav(back ?? (res.is_new_account ? '/onboarding' : '/home'), { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('common.error'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="space-y-1.5">
        <Label htmlFor="pw-email">{t('selfHostAuth.emailLabel')}</Label>
        <Input
          id="pw-email"
          type="email"
          autoComplete="username"
          required
          autoFocus
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="you@example.com"
        />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="pw-password">{t('selfHostAuth.passwordLabel')}</Label>
        <Input
          id="pw-password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </div>
      {error && (
        <p className="text-sm text-destructive" role="alert">
          {error}
        </p>
      )}
      <Button type="submit" className="w-full" disabled={submitting}>
        {submitting ? t('selfHostAuth.signingIn') : t('selfHostAuth.signIn')}
      </Button>
    </form>
  )
}

/** Full-page navigation to the API, which redirects to Google. */
export function GoogleSignInButton() {
  const { t } = useTranslation()
  return (
    <Button variant="outline" className="w-full" asChild>
      <a href={`${BASE}/auth/google/start`}>{t('selfHostAuth.google')}</a>
    </Button>
  )
}

const SSO_ERRORS = ['no_account', 'cancelled', 'expired', 'failed'] as const

/** The message for ?sso_error=..., set by the Google callback. */
export function ssoErrorKey(code: string | null) {
  if (!code) return null
  const known = (SSO_ERRORS as readonly string[]).includes(code) ? code : 'failed'
  return `selfHostAuth.ssoError.${known as (typeof SSO_ERRORS)[number]}` as const
}
