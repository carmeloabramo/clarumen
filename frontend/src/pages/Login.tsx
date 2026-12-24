import { useState, useMemo, useEffect, useRef } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Mail } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import AuthShell from '@/components/auth/AuthShell'
import {
  GoogleSignInButton,
  PasswordSignIn,
  ssoErrorKey,
  type SignInMethods,
} from '@/components/auth/PasswordSignIn'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  SUPPORTED_UI_LANGUAGES,
  type SupportedLanguage,
} from '../i18n/languages'

type Stage = 'form' | 'sent' | 'error'

const RESEND_COOLDOWN_SECONDS = 30

type Props = {
  mode?: 'login' | 'signup'
}

function detectDefaultLanguage(): SupportedLanguage {
  const browser = (navigator.language || 'en').toLowerCase().split('-')[0]
  return (SUPPORTED_UI_LANGUAGES as readonly string[]).includes(browser)
    ? (browser as SupportedLanguage)
    : 'en'
}

export default function Login({ mode = 'login' }: Props) {
  const { t, i18n } = useTranslation()
  const [searchParams] = useSearchParams()
  // Pre-fill invite code from ?invite=<code> and force signup mode when present
  const inviteParam = searchParams.get('invite') ?? ''
  const [email, setEmail] = useState('')
  const [inviteCode, setInviteCode] = useState(inviteParam)
  const [stage, setStage] = useState<Stage>('form')
  const [errorMsg, setErrorMsg] = useState('')
  const initialInterface = useMemo<SupportedLanguage>(() => {
    const current = i18n.language?.split('-')[0]
    return (SUPPORTED_UI_LANGUAGES as readonly string[]).includes(current ?? '')
      ? (current as SupportedLanguage)
      : detectDefaultLanguage()
  }, [i18n.language])
  // B14: signup form is email-only. interface_language is auto-detected from
  // the browser and submitted silently so the magic-link email arrives in the
  // user's language. cv_language is omitted from the body — the backend
  // defaults it to interface_language on first signup (auth.py:122). User
  // overrides either preference via the existing Settings page post-signup.
  const interfaceLanguage = initialInterface
  const [cooldown, setCooldown] = useState(0)
  const [resending, setResending] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  // Bumped on every user action that should invalidate in-flight resends
  // (escape hatch, new submit). The resend handler captures this at start
  // and skips state writes if it's been bumped — prevents a slow resend
  // from stomping state after the user has moved on.
  const requestSeqRef = useRef(0)
  // Which sign-in methods this install offers (self-hosting adds password and
  // Google; the hosted setup is magic-link only). Magic link is assumed until
  // the answer arrives, so the hosted page renders exactly as before.
  const [methods, setMethods] = useState<SignInMethods>({
    magic_link: true,
    password: false,
    google: false,
  })
  useEffect(() => {
    api
      .get<SignInMethods>('/auth/methods')
      .then(setMethods)
      .catch(() => {})
  }, [])
  const ssoError = ssoErrorKey(searchParams.get('sso_error'))

  // Force signup mode when an invite code is present in the URL
  const isSignup = mode === 'signup' || inviteParam !== ''

  useEffect(() => {
    if (cooldown <= 0) return
    const id = window.setTimeout(() => setCooldown((c) => c - 1), 1000)
    return () => window.clearTimeout(id)
  }, [cooldown])

  const sendMagicLink = async () => {
    const body: Record<string, string> = { email: email.trim().toLowerCase() }
    if (isSignup) {
      body.interface_language = interfaceLanguage
      if (inviteCode.trim()) {
        body.invite_code = inviteCode.trim()
      }
    }
    await api.post('/auth/request', body)
    // Only flip the UI language AFTER the POST succeeds, so a failed signup
    // doesn't leave the user staring at a language they haven't committed to.
    if (isSignup && i18n.language?.split('-')[0] !== interfaceLanguage) {
      await i18n.changeLanguage(interfaceLanguage)
    }
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (submitting) return
    setSubmitting(true)
    setStage('form')
    setErrorMsg('')
    try {
      // /auth/request answers the same way for every address (A4), including
      // a sign-up without a usable invite code — that reason arrives by email.
      await sendMagicLink()
      setStage('sent')
      setCooldown(RESEND_COOLDOWN_SECONDS)
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : t('common.error'))
      setStage('error')
    } finally {
      setSubmitting(false)
    }
  }

  const resend = async () => {
    if (cooldown > 0 || resending) return
    setErrorMsg('')
    setResending(true)
    const seq = ++requestSeqRef.current
    try {
      await sendMagicLink()
      if (requestSeqRef.current === seq) setCooldown(RESEND_COOLDOWN_SECONDS)
    } catch (err) {
      if (requestSeqRef.current === seq) {
        setErrorMsg(err instanceof ApiError ? err.message : t('common.error'))
      }
    } finally {
      if (requestSeqRef.current === seq) setResending(false)
    }
  }

  // Sent-state copy: split by mode so login + signup can diverge.
  const sentKeys = isSignup
    ? {
        checkInbox: 'auth.signup.checkInbox' as const,
        checkInboxBody: 'auth.signup.checkInboxBody' as const,
        sameBrowserHint: 'auth.signup.sameBrowserHint' as const,
        resending: 'auth.signup.resending' as const,
        resendIn: 'auth.signup.resendIn' as const,
        resend: 'auth.signup.resend' as const,
        useDifferentEmail: 'auth.signup.useDifferentEmail' as const,
      }
    : {
        checkInbox: 'auth.login.checkInbox' as const,
        checkInboxBody: 'auth.login.checkInboxBody' as const,
        sameBrowserHint: 'auth.login.sameBrowserHint' as const,
        resending: 'auth.login.resending' as const,
        resendIn: 'auth.login.resendIn' as const,
        resend: 'auth.login.resend' as const,
        useDifferentEmail: 'auth.login.useDifferentEmail' as const,
      }

  return (
    <AuthShell
      footer={
        <>
          {t('auth.footer.legal')}{' '}
          <Link to="/terms" className="underline underline-offset-2 hover:text-foreground">
            {t('auth.footer.termsLink')}
          </Link>
          {' · '}
          <Link to="/privacy" className="underline underline-offset-2 hover:text-foreground">
            {t('auth.footer.privacyLink')}
          </Link>
        </>
      }
    >
      <h1 className="text-display text-[22px] font-medium tracking-tight leading-snug text-center text-foreground mb-2 text-balance">
        {isSignup ? t('auth.signup.title') : t('auth.login.title')}
      </h1>
      <p className="text-muted-foreground text-sm leading-relaxed text-center mb-7 max-w-[36ch] mx-auto">
        {!methods.magic_link
          ? t('selfHostAuth.subtitle')
          : isSignup ? t('auth.signup.subtitle') : t('auth.login.subtitle')}
      </p>

      {ssoError && (
        <p className="text-sm text-destructive text-center mb-4" role="alert">
          {t(ssoError)}
        </p>
      )}

      {!isSignup && (methods.password || methods.google) && (
        <div className="space-y-4 mb-6">
          {methods.password && <PasswordSignIn />}
          {methods.google && <GoogleSignInButton />}
          {methods.magic_link && (
            <p className="text-xs text-muted-foreground text-center">{t('selfHostAuth.orMagicLink')}</p>
          )}
        </div>
      )}

      {!methods.magic_link ? (
        isSignup ? (
          <p className="text-sm text-muted-foreground text-center">{t('selfHostAuth.signupClosed')}</p>
        ) : null
      ) : stage === 'sent' ? (
        <div className="text-center space-y-4 py-1">
          <div className="mx-auto inline-flex h-12 w-12 items-center justify-center rounded-full bg-accent">
            <Mail className="h-5 w-5 text-accent-foreground" />
          </div>
          <p className="text-foreground font-medium tracking-tight">
            {t(sentKeys.checkInbox)}
          </p>
          <p className="text-muted-foreground text-sm leading-relaxed">
            {t(sentKeys.checkInboxBody, { email })}
          </p>
          <p className="text-muted-foreground text-xs">
            {t(sentKeys.sameBrowserHint)}
          </p>
          {errorMsg && (
            <p className="text-sm text-muted-foreground" role="status">
              {errorMsg}
            </p>
          )}
          <div className="flex flex-col items-center gap-1 pt-2">
            <Button
              variant="outline"
              size="sm"
              onClick={resend}
              disabled={cooldown > 0 || resending}
            >
              {resending
                ? t(sentKeys.resending)
                : cooldown > 0
                ? t(sentKeys.resendIn, { seconds: cooldown })
                : t(sentKeys.resend)}
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                requestSeqRef.current++
                setStage('form')
                setEmail('')
                setCooldown(0)
                setErrorMsg('')
                setResending(false)
              }}
            >
              {t(sentKeys.useDifferentEmail)}
            </Button>
          </div>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="email">
              {isSignup ? t('auth.signup.emailLabel') : t('auth.login.emailLabel')}
            </Label>
            <Input
              id="email"
              type="email"
              required
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
            />
          </div>

          {isSignup && (
            <div className="space-y-1.5">
              <Label htmlFor="invite-code">
                {t('auth.signup.inviteLabel')}
                <span className="ml-1 text-muted-foreground font-normal text-xs">
                  {t('auth.signup.inviteOptionalHint')}
                </span>
              </Label>
              <Input
                id="invite-code"
                type="text"
                value={inviteCode}
                onChange={(e) => setInviteCode(e.target.value)}
                placeholder={t('auth.signup.invitePlaceholder')}
              />
              <p className="text-xs text-muted-foreground">
                {t('auth.signup.inviteHelper')}
              </p>
            </div>
          )}

          {stage === 'error' && (
            <p className="text-sm text-destructive" role="alert">
              {errorMsg}
            </p>
          )}

          <Button type="submit" className="w-full" disabled={submitting}>
            {submitting
              ? isSignup ? t('auth.signup.sending') : t('auth.login.sending')
              : isSignup ? t('auth.signup.submit') : t('auth.login.submit')}
          </Button>

          {/* Was a hardcoded English literal — the only AI-processing
              disclosure a user sees before their first coach message, and it
              rendered untranslated in it/es/fr. */}
          <p className="text-[11px] text-muted-foreground text-center leading-relaxed">
            {t('auth.processingDisclosure')}
          </p>

          <p className="text-xs text-muted-foreground text-center pt-1">
            {isSignup ? (
              <>
                {t('auth.signup.haveAccount')}{' '}
                <Link to="/login" className="font-medium text-primary hover:underline underline-offset-2">
                  {t('auth.signup.loginLink')}
                </Link>
              </>
            ) : (
              <>
                {t('auth.login.noAccount')}{' '}
                <Link to="/signup" className="font-medium text-primary hover:underline underline-offset-2">
                  {t('auth.login.signupLink')}
                </Link>
              </>
            )}
          </p>
        </form>
      )}
    </AuthShell>
  )
}
