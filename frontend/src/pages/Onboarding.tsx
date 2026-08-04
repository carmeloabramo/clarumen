import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowLeft, Loader2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Account } from '../types'
import CrescentA from '@/components/CrescentA'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'

type Step = 'ask' | 'confirm' | 'saving' | 'done'
type Path = 'optimizer' | 'searcher'

export default function Onboarding() {
  const nav = useNavigate()
  const { t } = useTranslation()
  const [step, setStep] = useState<Step>('ask')
  const [answer, setAnswer] = useState('')
  const [suggestedPath, setSuggestedPath] = useState<Path | null>(null)
  const [classifyFailed, setClassifyFailed] = useState(false)
  // Distinct from classifyFailed: the POST itself failed (network/server).
  // Telling the user "we couldn't read your answer" when the server was down
  // blames their writing for our outage — keep the two messages separate.
  const [classifyErrored, setClassifyErrored] = useState(false)
  const [classifying, setClassifying] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [ready, setReady] = useState(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const continueButtonRef = useRef<HTMLButtonElement>(null)
  const focusScrollTimerRef = useRef<number | null>(null)
  const doneNavTimerRef = useRef<number | null>(null)

  useEffect(() => {
    return () => {
      if (focusScrollTimerRef.current !== null) {
        window.clearTimeout(focusScrollTimerRef.current)
      }
      if (doneNavTimerRef.current !== null) {
        window.clearTimeout(doneNavTimerRef.current)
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
    setClassifyErrored(false)
    try {
      const res = await api.post<{ path: string; rationale: string }>(
        '/accounts/me/classify-intent',
        { answer },
      )
      const path = res.path === 'optimizer' || res.path === 'searcher' ? res.path : null
      setSuggestedPath(path)
      if (!path) setClassifyFailed(true)
      setStep('confirm')
    } catch {
      setSuggestedPath(null)
      setClassifyErrored(true)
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
      // Let the progress bar visibly reach 100% before navigating — the bar's
      // transition is 320ms, so a ~400ms hold reads as completion rather than
      // a flash. Without this the flow ends at 66% forever (the nav unmounts
      // the page before the 100% state can render).
      setStep('done')
      doneNavTimerRef.current = window.setTimeout(() => {
        doneNavTimerRef.current = null
        if (path === 'optimizer') {
          nav('/career-base?tab=import&from=onboarding', { replace: true })
        } else {
          // Carry the user's own words into the first session via router
          // state (not a query param — the answer is private free text and
          // doesn't belong in a URL). CareerCoach seeds focus_notes from it.
          nav('/coach', { replace: true, state: { focusSeed: answer } })
        }
      }, 400)
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
      setStep('confirm')
    }
  }

  if (!ready) {
    return (
      <main className="min-h-[100dvh] bg-background">
        <div className="px-4 sm:px-8 pt-6">
          <Skeleton className="h-6 w-28" />
        </div>
        <div className="px-4 sm:px-8 mt-6">
          <Skeleton className="h-[1.5px] w-full max-w-[640px] mx-auto" />
        </div>
        <div className="px-4 sm:px-8 pt-12 sm:pt-20 pb-16">
          <div className="mx-auto w-full max-w-[640px] space-y-4">
            <Skeleton className="h-10 w-3/4" />
            <Skeleton className="h-5 w-full max-w-prose" />
            <Skeleton className="h-40 w-full" />
            <div className="flex justify-end">
              <Skeleton className="h-10 w-28" />
            </div>
          </div>
        </div>
      </main>
    )
  }

  // Only advance to 100% after the PATCH succeeds ('done'). While the PATCH
  // is in flight ('saving') keep the bar at 66% so a visible snap-back on
  // error doesn't confuse the user.
  const progressPct = step === 'ask' ? 33 : step === 'confirm' || step === 'saving' ? 66 : 100

  return (
    <main className="min-h-[100dvh] bg-background">
      <header className="px-4 sm:px-8 pt-6">
        <Link
          to="/"
          className="inline-flex items-center gap-2.5 text-[15px] font-medium tracking-tight text-foreground hover:text-primary transition-colors"
        >
          <CrescentA size={18} />
          Clarumen
        </Link>
      </header>

      <div className="px-4 sm:px-8 mt-6">
        <div
          className="mx-auto w-full max-w-[640px] h-[1.5px] bg-hairline relative overflow-hidden rounded-[1px]"
          aria-hidden
        >
          <div
            className="absolute inset-y-0 left-0 bg-primary transition-all duration-[320ms] ease-out"
            style={{ width: `${progressPct}%` }}
          />
        </div>
      </div>

      <div className="px-4 sm:px-8 pt-12 sm:pt-20 pb-16">
        <div className="mx-auto w-full max-w-[640px]">
          {step === 'ask' && (
            <div className="fade-in">
              <h1 className="text-display text-3xl sm:text-4xl font-medium tracking-tight text-foreground mb-4 leading-[1.15] text-balance">
                {t('onboarding.askTitle')}
              </h1>
              <p className="text-base leading-relaxed text-muted-foreground mb-8 max-w-prose">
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
                rows={5}
                placeholder={t('onboarding.askPlaceholder')}
                className="resize-none min-h-[160px] text-base p-4 leading-relaxed"
              />
              <p className="mt-3 text-xs text-muted-foreground/80">
                {t('onboarding.privacyNote')}
              </p>
              {/* Explain the disabled Continue button instead of leaving the
                  user with a dead control ("I'm stuck" is 8 chars). aria-live
                  so screen readers hear it appear. */}
              {answer.trim().length > 0 && answer.trim().length < 10 && (
                <p className="mt-2 text-xs text-muted-foreground" aria-live="polite">
                  {t('onboarding.minLengthHint')}
                </p>
              )}
              <div className="mt-6 flex justify-end">
                <Button
                  ref={continueButtonRef}
                  onClick={classify}
                  disabled={answer.trim().length < 10 || classifying}
                  className="w-full sm:w-auto"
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
                className="-ml-3 mb-10 text-muted-foreground"
              >
                <ArrowLeft className="h-4 w-4" />
                {t('common.back')}
              </Button>

              {suggestedPath && !classifyFailed ? (
                <>
                  <p className="text-base text-foreground mb-8 leading-relaxed text-balance">
                    {suggestedPath === 'optimizer'
                      ? t('onboarding.optimizerSummary')
                      : t('onboarding.searcherSummary')}{' '}
                    <span className="text-muted-foreground">{t('onboarding.soundsRight')}</span>
                  </p>
                  <div className="flex flex-col gap-3">
                    <Button
                      onClick={() => confirm(suggestedPath)}
                      className="w-full h-auto flex-col items-start px-5 py-3.5 text-left"
                    >
                      <span className="font-medium">{t('onboarding.yesRight')}</span>
                      <span className="block text-xs opacity-80 mt-0.5 font-normal">
                        {suggestedPath === 'optimizer'
                          ? t('onboarding.startCareerBase')
                          : t('onboarding.startCoach')}
                      </span>
                    </Button>
                    <Button
                      variant="outline"
                      onClick={() =>
                        confirm(suggestedPath === 'optimizer' ? 'searcher' : 'optimizer')
                      }
                      className="w-full h-auto flex-col items-start px-5 py-3.5 text-left"
                    >
                      <span className="font-medium">
                        {suggestedPath === 'optimizer'
                          ? t('onboarding.actuallySearcher')
                          : t('onboarding.actuallyOptimizer')}
                      </span>
                      <span className="block text-xs text-muted-foreground mt-0.5 font-normal">
                        {suggestedPath === 'optimizer'
                          ? t('onboarding.startCoachInstead')
                          : t('onboarding.startCareerBaseInstead')}
                      </span>
                    </Button>
                  </div>
                </>
              ) : (
                <>
                  {(classifyFailed || classifyErrored) && (
                    <p className="text-sm text-muted-foreground mb-6">
                      {classifyErrored
                        ? t('onboarding.classifyError')
                        : t('onboarding.classifyFailure')}
                    </p>
                  )}
                  <p className="text-base text-foreground mb-8 leading-relaxed text-balance">
                    {t('onboarding.whereStart')}
                  </p>
                  {/* Searcher option first: users reach this screen precisely
                      because their answer resisted classification — "not sure
                      yet" is the likelier match, so it leads. */}
                  <div className="flex flex-col gap-3">
                    <Button
                      variant="outline"
                      onClick={() => confirm('searcher')}
                      className="w-full h-auto flex-col items-start px-5 py-3.5 text-left"
                    >
                      <span className="font-medium">{t('onboarding.searcherChoice')}</span>
                      <span className="block text-xs text-muted-foreground mt-0.5 font-normal">
                        {t('onboarding.startCoach')}
                      </span>
                    </Button>
                    <Button
                      variant="outline"
                      onClick={() => confirm('optimizer')}
                      className="w-full h-auto flex-col items-start px-5 py-3.5 text-left"
                    >
                      <span className="font-medium">{t('onboarding.optimizerChoice')}</span>
                      <span className="block text-xs text-muted-foreground mt-0.5 font-normal">
                        {t('onboarding.startCareerBase')}
                      </span>
                    </Button>
                  </div>
                </>
              )}

              {error && (
                <p className="text-sm text-destructive mt-4" role="alert">
                  {error}
                </p>
              )}
            </div>
          )}

          {(step === 'saving' || step === 'done') && (
            <div className="fade-in text-center text-sm text-muted-foreground pt-8 flex items-center justify-center gap-2">
              <Loader2 className="h-4 w-4 animate-spin shrink-0" />
              {t('onboarding.settingUp')}
            </div>
          )}
        </div>
      </div>
    </main>
  )
}
