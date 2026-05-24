import { useState, useMemo, useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import { Mail } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import AuthShell from '@/components/auth/AuthShell'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  SUPPORTED_UI_LANGUAGES,
  LANGUAGE_LABELS,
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
  const [email, setEmail] = useState('')
  const [stage, setStage] = useState<Stage>('form')
  const [errorMsg, setErrorMsg] = useState('')
  const initialInterface = useMemo<SupportedLanguage>(() => {
    const current = i18n.language?.split('-')[0]
    return (SUPPORTED_UI_LANGUAGES as readonly string[]).includes(current ?? '')
      ? (current as SupportedLanguage)
      : detectDefaultLanguage()
  }, [i18n.language])
  const [interfaceLanguage, setInterfaceLanguage] = useState<SupportedLanguage>(initialInterface)
  const [cvLanguage, setCvLanguage] = useState<SupportedLanguage>('en')
  const [cooldown, setCooldown] = useState(0)
  const [resending, setResending] = useState(false)
  // Bumped on every user action that should invalidate in-flight resends
  // (escape hatch, new submit). The resend handler captures this at start
  // and skips state writes if it's been bumped — prevents a slow resend
  // from stomping state after the user has moved on.
  const requestSeqRef = useRef(0)

  const isSignup = mode === 'signup'

  useEffect(() => {
    if (cooldown <= 0) return
    const id = window.setTimeout(() => setCooldown((c) => c - 1), 1000)
    return () => window.clearTimeout(id)
  }, [cooldown])

  const sendMagicLink = async () => {
    const body: Record<string, string> = { email: email.trim().toLowerCase() }
    if (isSignup) {
      body.interface_language = interfaceLanguage
      body.cv_language = cvLanguage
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
    setStage('form')
    setErrorMsg('')
    try {
      await sendMagicLink()
      setStage('sent')
      setCooldown(RESEND_COOLDOWN_SECONDS)
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : t('common.error'))
      setStage('error')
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
      wide={isSignup}
      footer={
        <>
          {t('auth.footer.legal')}{' '}
          <a href="#terms" className="underline underline-offset-2 hover:text-foreground">
            {t('auth.footer.termsLink')}
          </a>
          {' · '}
          <a href="#privacy" className="underline underline-offset-2 hover:text-foreground">
            {t('auth.footer.privacyLink')}
          </a>
        </>
      }
    >
      <h1 className="text-display text-[22px] font-medium tracking-tight leading-snug text-center text-foreground mb-2 text-balance">
        {isSignup ? t('auth.signup.title') : t('auth.login.title')}
      </h1>
      <p className="text-muted-foreground text-sm leading-relaxed text-center mb-7 max-w-[36ch] mx-auto">
        {isSignup ? t('auth.signup.subtitle') : t('auth.login.subtitle')}
      </p>

      {stage === 'sent' ? (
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
          <p className="text-muted-foreground/70 text-xs">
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
            <>
              <div className="space-y-1.5">
                <Label htmlFor="interface_language">
                  {t('auth.signup.interfaceLanguageLabel')}
                </Label>
                <Select
                  value={interfaceLanguage}
                  onValueChange={(v) => setInterfaceLanguage(v as SupportedLanguage)}
                >
                  <SelectTrigger id="interface_language">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {SUPPORTED_UI_LANGUAGES.map((code) => (
                      <SelectItem key={code} value={code}>
                        {LANGUAGE_LABELS[code]}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <p className="text-xs text-muted-foreground">
                  {t('auth.signup.interfaceLanguageHint')}
                </p>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="cv_language">{t('auth.signup.cvLanguageLabel')}</Label>
                <Select
                  value={cvLanguage}
                  onValueChange={(v) => setCvLanguage(v as SupportedLanguage)}
                >
                  <SelectTrigger id="cv_language">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {SUPPORTED_UI_LANGUAGES.map((code) => (
                      <SelectItem key={code} value={code}>
                        {LANGUAGE_LABELS[code]}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <p className="text-xs text-muted-foreground">
                  {t('auth.signup.cvLanguageHint')}
                </p>
              </div>
            </>
          )}

          {stage === 'error' && (
            <p className="text-sm text-destructive" role="alert">
              {errorMsg}
            </p>
          )}

          <Button type="submit" className="w-full">
            {isSignup ? t('auth.signup.submit') : t('auth.login.submit')}
          </Button>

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
