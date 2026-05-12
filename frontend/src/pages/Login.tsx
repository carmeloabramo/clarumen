import { useState, useMemo } from 'react'
import { Link } from 'react-router-dom'
import { Mail } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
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

  const isSignup = mode === 'signup'

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setStage('form')
    setErrorMsg('')
    try {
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
      setStage('sent')
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : t('common.error'))
      setStage('error')
    }
  }

  return (
    <div className="min-h-full flex items-center justify-center p-8 bg-background">
      <div className="max-w-sm w-full">
        <div className="text-center mb-8">
          <Link to="/" className="text-2xl font-semibold text-primary hover:opacity-80">
            Clarumen
          </Link>
        </div>

        <h1 className="text-xl font-semibold mb-2 text-center text-foreground">
          {isSignup ? t('auth.signup.title') : t('auth.login.title')}
        </h1>
        <p className="text-muted-foreground text-sm text-center mb-8">
          {isSignup ? t('auth.signup.subtitle') : t('auth.login.subtitle')}
        </p>

        {stage === 'sent' ? (
          <Card>
            <CardContent className="p-6 text-center space-y-3">
              <Mail className="h-10 w-10 mx-auto text-primary" />
              <p className="text-foreground font-medium">{t('auth.signup.checkInbox')}</p>
              <p className="text-muted-foreground text-sm">
                {t('auth.signup.checkInboxBody', { email })}
              </p>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => { setStage('form'); setEmail('') }}
              >
                {t('auth.signup.useDifferentEmail')}
              </Button>
            </CardContent>
          </Card>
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
                  <Label htmlFor="interface_language">{t('auth.signup.interfaceLanguageLabel')}</Label>
                  <Select
                    value={interfaceLanguage}
                    onValueChange={(v) => setInterfaceLanguage(v as SupportedLanguage)}
                  >
                    <SelectTrigger id="interface_language">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {SUPPORTED_UI_LANGUAGES.map((code) => (
                        <SelectItem key={code} value={code}>{LANGUAGE_LABELS[code]}</SelectItem>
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
                        <SelectItem key={code} value={code}>{LANGUAGE_LABELS[code]}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <p className="text-xs text-muted-foreground">
                    {t('auth.signup.cvLanguageHint')}
                  </p>
                </div>
              </>
            )}

            {stage === 'error' && <p className="text-destructive text-sm">{errorMsg}</p>}

            <Button type="submit" className="w-full">
              {t('auth.signup.submit')}
            </Button>

            <p className="text-xs text-muted-foreground text-center pt-1">
              {isSignup ? (
                <>{t('auth.signup.haveAccount')}{' '}
                  <Link to="/login" className="text-primary hover:underline">{t('auth.signup.loginLink')}</Link>
                </>
              ) : (
                <>{t('auth.login.noAccount')}{' '}
                  <Link to="/signup" className="text-primary hover:underline">{t('auth.login.signupLink')}</Link>
                </>
              )}
            </p>
          </form>
        )}
      </div>
    </div>
  )
}
