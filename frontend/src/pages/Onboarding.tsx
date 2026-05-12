import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { api } from '../api'
import { Profile } from '../types'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'

type Step = 'ask' | 'confirm' | 'saving'
type Path = 'optimizer' | 'searcher'

const OPTIMIZER_SUMMARY =
  'It sounds like you have a clear direction and want to sharpen your execution — stronger positioning, a better CV, targeted applications.'
const SEARCHER_SUMMARY =
  'It sounds like you are at a crossroads — not yet sure where to aim, and needing to think before you execute.'

export default function Onboarding() {
  const nav = useNavigate()
  const [step, setStep] = useState<Step>('ask')
  const [answer, setAnswer] = useState('')
  const [suggestedPath, setSuggestedPath] = useState<Path | null>(null)
  const [classifyFailed, setClassifyFailed] = useState(false)
  const [classifying, setClassifying] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [profileId, setProfileId] = useState<string | null>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    api.get<Profile>('/profiles/me').then((p) => {
      if (p.intent_path) {
        nav('/home', { replace: true })
      } else {
        setProfileId(p.id)
        textareaRef.current?.focus()
      }
    })
  }, [nav])

  const classify = async () => {
    if (!profileId) return
    setClassifying(true)
    setError(null)
    setClassifyFailed(false)
    try {
      const res = await api.post<{ path: string; rationale: string }>(
        `/profiles/${profileId}/classify-intent`,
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
    if (!profileId) return
    setStep('saving')
    setError(null)
    try {
      await api.patch(`/profiles/${profileId}/intent`, { answer, path })
      if (path === 'optimizer') {
        nav('/career-base?tab=import', { replace: true })
      } else {
        nav('/coach', { replace: true })
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong')
      setStep('confirm')
    }
  }

  if (!profileId) return null

  return (
    <div className="min-h-screen bg-background flex items-start justify-center pt-24 px-6">
      <div className="w-full max-w-[580px]">
        {step === 'ask' && (
          <div className="fade-in">
            <h1 className="text-2xl font-semibold text-foreground mb-3 leading-snug">
              What's going on with your career right now?
            </h1>
            <p className="text-sm text-muted-foreground mb-6">
              A sentence or two is enough. There are no wrong answers.
            </p>
            <Textarea
              ref={textareaRef}
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
              maxLength={2000}
              rows={4}
              placeholder="e.g. I want to move into product management and need a stronger CV for that direction…"
              className="resize-none"
            />
            <div className="mt-4 flex justify-end">
              <Button
                onClick={classify}
                disabled={answer.trim().length < 10 || classifying}
              >
                {classifying ? 'Reading what you wrote…' : 'Continue'}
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
              Back
            </Button>

            {suggestedPath && !classifyFailed ? (
              <>
                <p className="text-base text-foreground mb-8 leading-relaxed">
                  {suggestedPath === 'optimizer' ? OPTIMIZER_SUMMARY : SEARCHER_SUMMARY}
                  {' '}Does that sound right?
                </p>
                <div className="flex flex-col gap-3">
                  <button
                    onClick={() => confirm(suggestedPath)}
                    className="w-full bg-primary text-primary-foreground rounded-md px-5 py-3 text-sm text-left hover:bg-primary/90 transition-colors"
                  >
                    Yes, that's right
                    <span className="block text-xs opacity-80 mt-0.5 font-normal">
                      {suggestedPath === 'optimizer'
                        ? 'Start with your Career Base'
                        : 'Start a coaching session'}
                    </span>
                  </button>
                  <button
                    onClick={() => confirm(suggestedPath === 'optimizer' ? 'searcher' : 'optimizer')}
                    className="w-full border border-border bg-card text-card-foreground rounded-md px-5 py-3 text-sm text-left hover:bg-accent transition-colors"
                  >
                    {suggestedPath === 'optimizer'
                      ? 'Actually, I need to figure out my direction first'
                      : 'Actually, I have a clear target in mind'}
                    <span className="block text-xs text-muted-foreground mt-0.5 font-normal">
                      {suggestedPath === 'optimizer'
                        ? 'Start a coaching session instead'
                        : 'Start with your Career Base instead'}
                    </span>
                  </button>
                </div>
              </>
            ) : (
              <>
                {classifyFailed && (
                  <p className="text-sm text-muted-foreground mb-6">
                    We couldn't read your answer automatically — pick a starting path below.
                  </p>
                )}
                <p className="text-base text-foreground mb-8 leading-relaxed">
                  Where would you like to start?
                </p>
                <div className="flex flex-col gap-3">
                  <button
                    onClick={() => confirm('optimizer')}
                    className="w-full border border-border bg-card text-card-foreground rounded-md px-5 py-3 text-sm text-left hover:bg-accent transition-colors"
                  >
                    I have a clear target — sharpen my CV and positioning
                    <span className="block text-xs text-muted-foreground mt-0.5 font-normal">
                      Start with your Career Base
                    </span>
                  </button>
                  <button
                    onClick={() => confirm('searcher')}
                    className="w-full border border-border bg-card text-card-foreground rounded-md px-5 py-3 text-sm text-left hover:bg-accent transition-colors"
                  >
                    I need to figure out my direction first
                    <span className="block text-xs text-muted-foreground mt-0.5 font-normal">
                      Start a coaching session
                    </span>
                  </button>
                </div>
              </>
            )}

            {error && <p className="text-sm text-destructive mt-4">{error}</p>}
          </div>
        )}

        {step === 'saving' && (
          <p className="text-sm text-muted-foreground">Setting up your workspace…</p>
        )}
      </div>
    </div>
  )
}
