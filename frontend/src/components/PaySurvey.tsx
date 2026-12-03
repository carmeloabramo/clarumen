import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

type Answer = 'yes' | 'maybe' | 'no'

/**
 * "Would you pay to keep going?" — shown in place of the upgrade CTA while
 * prices are hidden (`SHOW_PRICES` false, the invite-only beta). The moment a
 * free user runs out of an allowance is when they can best answer it. Stored
 * in `pay_survey_responses` (migration 0209), read in Admin → Feedback.
 */
export default function PaySurvey({
  triggerKind,
  className,
}: {
  triggerKind: string | null
  className?: string
}) {
  const { t } = useTranslation()
  const [answer, setAnswer] = useState<Answer | null>(null)
  const [price, setPrice] = useState('')
  const [comment, setComment] = useState('')
  const [wantsJobs, setWantsJobs] = useState<Answer | null>(null)
  const [state, setState] = useState<'idle' | 'sending' | 'sent' | 'error'>('idle')

  if (state === 'sent') {
    return <p className={cn('text-sm text-muted-foreground', className)}>{t('quota.survey.thanks')}</p>
  }

  const submit = async () => {
    if (!answer) return
    setState('sending')
    const n = parseInt(price, 10)
    try {
      await api.post('/feedback/pay-survey', {
        answer,
        trigger_kind: triggerKind,
        price_eur_month: answer !== 'no' && !isNaN(n) && n >= 0 ? Math.min(n, 1000) : null,
        comment: comment.trim() || null,
        wants_job_matches: wantsJobs,
      })
      setState('sent')
    } catch {
      setState('error')
    }
  }

  const options: Array<{ value: Answer; label: string }> = [
    { value: 'yes', label: t('quota.survey.yes') },
    { value: 'maybe', label: t('quota.survey.maybe') },
    { value: 'no', label: t('quota.survey.no') },
  ]

  return (
    // A div, not a <form>: this renders inside other forms (AddJobModal), and a
    // nested form's submit button would submit the outer one.
    <div className={cn('space-y-3', className)}>
      <p className="text-sm font-medium text-foreground">{t('quota.survey.question')}</p>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t('quota.survey.question')}>
        {options.map((o) => (
          <Button
            key={o.value}
            type="button"
            size="sm"
            variant={answer === o.value ? 'default' : 'outline'}
            role="radio"
            aria-checked={answer === o.value}
            onClick={() => setAnswer(o.value)}
          >
            {o.label}
          </Button>
        ))}
      </div>
      {answer && (
        <>
          {answer !== 'no' && (
            <div className="space-y-1.5">
              <Label htmlFor="pay-survey-price" className="text-xs text-muted-foreground">
                {t('quota.survey.priceLabel')}
              </Label>
              <Input
                id="pay-survey-price"
                type="number"
                inputMode="numeric"
                min="0"
                max="1000"
                step="1"
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                className="w-28"
              />
            </div>
          )}
          {/* Demand test for a job feed (migration 0211). Optional. */}
          <div className="space-y-1.5">
            <p className="text-xs text-muted-foreground">{t('quota.survey.jobMatchesQuestion')}</p>
            <div
              className="flex flex-wrap gap-2"
              role="radiogroup"
              aria-label={t('quota.survey.jobMatchesQuestion')}
            >
              {options.map((o) => (
                <Button
                  key={o.value}
                  type="button"
                  size="sm"
                  variant={wantsJobs === o.value ? 'default' : 'outline'}
                  role="radio"
                  aria-checked={wantsJobs === o.value}
                  onClick={() => setWantsJobs(wantsJobs === o.value ? null : o.value)}
                >
                  {o.label}
                </Button>
              ))}
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="pay-survey-comment" className="text-xs text-muted-foreground">
              {t('quota.survey.commentLabel')}
            </Label>
            <Textarea
              id="pay-survey-comment"
              value={comment}
              maxLength={1000}
              rows={2}
              onChange={(e) => setComment(e.target.value)}
            />
          </div>
          <div className="flex items-center gap-3">
            <Button type="button" size="sm" disabled={state === 'sending'} onClick={() => void submit()}>
              {t('quota.survey.submit')}
            </Button>
            {state === 'error' && (
              <span className="text-xs text-destructive">{t('quota.survey.error')}</span>
            )}
          </div>
        </>
      )}
    </div>
  )
}
