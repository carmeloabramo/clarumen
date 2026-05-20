import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Account } from '../types'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'

type Step = 'ask' | 'confirm' | 'saving'
type Path = 'optimizer' | 'searcher'

export default function Onboarding() {
  const nav = useNavigate()
  const { t } = useTranslation()
  const [step, setStep] = useState<Step>('ask')
  const [answer, setAnswer] = useState('')
  const [suggestedPath, setSuggestedPath] = useState<Path | null>(null)
  const [classifyFailed, setClassifyFailed] = useState(false)
  const [classifying, setClassifying] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [ready, setReady] = useState(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const continueButtonRef = useRef<HTMLButtonElement>(null)
  const focusScrollTimerRef = useRef<number | null>(null)

  useEffect(() => {
    return () => {
      if (focusScrollTimerRef.current !== null) {
        window.clearTimeout(focusScrollTimerRef.current)
      }
    }
  }, [])

  useEffect(() => {
    api.get<Account>('/accounts/me').then((a) => {
      if (a.intent_path) {
        nav('/home', { replace: true })
      } else {
        setReady(true)
        textareaRef.current?.focus()
      }
    })
  }, [nav])

  const classify = async () => {
    if (!ready) return
    setClassifying(true)
    setError(null)
    setClassifyFailed(false)
    try {
      const res = await api.post<{ path: string; rationale: string }>(
        '/accounts/me/classify-intent',
        { answer }
      )
      const path = res.path === 'optimizer' || res.path === 'searcher' ? res.path : null
      setSuggestedPath(path)
      if (!path) setClassifyFailed(true)
      setStep('confirm')
    } catch {
      setSuggestedPath(null)
      setClassifyFailed(true)
      setStep('confirm')
    } finally {
      setClassifying(false)
    }
  }

  const confirm = async (path: Path) => {
    if (!ready) return
    setStep('saving')
    setError(null)
    try {
      await api.patch('/accounts/me/intent', { answer, path })
      if (path === 'optimizer') {
        nav('/career-base?tab=import', { replace: true })
      } else {
        nav('/coach', { replace: true })
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
      setStep('confirm')
    }
  }

  if (!ready) return null

  const progressPct = step === 'ask' ? 33 : step === 'confirm' ? 66 : 100

  return (
    <div className="min-h-[100dvh] bg-background flex items-start justify-center pt-12 sm:pt-24 px-3 sm:px-6">
      <div className="w-full max-w-[580px]">
        {/* Slim hairline progress indicator */}
        <div className="mb-10 h-px bg-hairline relative overflow-hidden">
          <div
            className="absolute inset-y-0 left-0 bg-primary transition-all duration-500 ease-out"
            style={{ width: `${progressPct}%` }}
            aria-hidden
          />
        </div>

        {step === 'ask' && (
          <div className="fade-in">
            <h1 className="text-display text-3xl md:text-4xl font-medium tracking-tight text-foreground mb-3 leading-tight">
              {t('onboarding.askTitle')}
            </h1>
            <p className="text-sm md:text-base leading-relaxed text-muted-foreground mb-7 max-w-prose">
              {t('onboarding.askSubtitle')}
            </p>
            <Textarea
              ref={textareaRef}
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
              onFocus={() => {
                // Bring the Continue button into view after the iOS keyboard
                // animates open (~250-300ms). Cancel any pending timer first
                // so rapid focus/blur cycles don't stack scrolls.
                if (focusScrollTimerRef.current !== null) {
                  window.clearTimeout(focusScrollTimerRef.current)
                }
                focusScrollTimerRef.current = window.setTimeout(() => {
                  focusScrollTimerRef.current = null
                  continueButtonRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
                }, 300)
              }}
              maxLength={2000}
              rows={4}
              placeholder={t('onboarding.askPlaceholder')}
              className="resize-none"
            />
            <p className="mt-2 text-xs text-muted-foreground/70">
              {t('onboarding.privacyNote')}
            </p>
            <div className="mt-4 flex justify-end">
              <Button
                ref={continueButtonRef}
                onClick={classify}
                disabled={answer.trim().length < 10 || classifying}
              >
                {classifying ? t('onboarding.classifying') : t('onboarding.continue')}
              </Button>
            </div>
          </div>
        )}

        {step === 'confirm' && (
          <div className="fade-in">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setStep('ask')}
              className="-ml-3 mb-8 text-muted-foreground"
            >
              <ArrowLeft className="h-4 w-4" />
              {t('common.back')}
            </Button>

            {suggestedPath && !classifyFailed ? (
              <>
                <p className="text-base text-foreground mb-8 leading-relaxed">
                  {suggestedPath === 'optimizer' ? t('onboarding.optimizerSummary') : t('onboarding.searcherSummary')}
                  {' '}{t('onboarding.soundsRight')}
                </p>
                <div className="flex flex-col gap-3">
                  <button
                    onClick={() => confirm(suggestedPath)}
                    className="w-full bg-primary text-primary-foreground rounded-md px-5 py-3 text-sm text-left hover:bg-primary/90 transition-colors"
                  >
                    {t('onboarding.yesRight')}
                    <span className="block text-xs opacity-80 mt-0.5 font-normal">
                      {suggestedPath === 'optimizer'
                        ? t('onboarding.startCareerBase')
                        : t('onboarding.startCoach')}
                    </span>
                  </button>
                  <button
                    onClick={() => confirm(suggestedPath === 'optimizer' ? 'searcher' : 'optimizer')}
                    className="w-full border border-border bg-card text-card-foreground rounded-md px-5 py-3 text-sm text-left hover:bg-accent transition-colors"
                  >
                    {suggestedPath === 'optimizer'
                      ? t('onboarding.actuallySearcher')
                      : t('onboarding.actuallyOptimizer')}
                    <span className="block text-xs text-muted-foreground mt-0.5 font-normal">
                      {suggestedPath === 'optimizer'
                        ? t('onboarding.startCoachInstead')
                        : t('onboarding.startCareerBaseInstead')}
                    </span>
                  </button>
                </div>
              </>
            ) : (
              <>
                {classifyFailed && (
                  <p className="text-sm text-muted-foreground mb-6">
                    {t('onboarding.classifyFailure')}
                  </p>
                )}
                <p className="text-base text-foreground mb-8 leading-relaxed">
                  {t('onboarding.whereStart')}
                </p>
                <div className="flex flex-col gap-3">
                  <button
                    onClick={() => confirm('optimizer')}
                    className="w-full border border-border bg-card text-card-foreground rounded-md px-5 py-3 text-sm text-left hover:bg-accent transition-colors"
                  >
                    {t('onboarding.optimizerChoice')}
                    <span className="block text-xs text-muted-foreground mt-0.5 font-normal">
                      {t('onboarding.startCareerBase')}
                    </span>
                  </button>
                  <button
                    onClick={() => confirm('searcher')}
                    className="w-full border border-border bg-card text-card-foreground rounded-md px-5 py-3 text-sm text-left hover:bg-accent transition-colors"
                  >
                    {t('onboarding.searcherChoice')}
                    <span className="block text-xs text-muted-foreground mt-0.5 font-normal">
                      {t('onboarding.startCoach')}
                    </span>
                  </button>
                </div>
              </>
            )}

            {error && <p className="text-sm text-destructive mt-4">{error}</p>}
          </div>
        )}

        {step === 'saving' && (
          <p className="text-sm text-muted-foreground">{t('onboarding.settingUp')}</p>
        )}
      </div>
    </div>
  )
}
