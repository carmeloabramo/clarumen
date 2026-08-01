import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api, ApiError } from '../../api'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

type MoodPostResult = { score: number; note: string | null; logged_at: string }

// Non-evaluative scale (psychology audit P0 #22). Replaces the
// sad→happy emoji set, which forced a positivity bias and gave a numb
// user no honest answer. The score (1..5) is unchanged so the backend
// + sparkline + average-trend logic continue to read the same numeric
// dimension; only the visible labels move from valence (sad/happy) to
// load (heavy/light), which is closer to how working-life mood
// actually fluctuates.
const SCORES: ReadonlyArray<{ score: 1 | 2 | 3 | 4 | 5; key: string }> = [
  { score: 1, key: 'heavy' },
  { score: 2, key: 'mixed' },
  { score: 3, key: 'steady' },
  { score: 4, key: 'light' },
  { score: 5, key: 'bright' },
]

type Props = {
  onLogged: (m: MoodPostResult) => void
  onSkip?: () => void
  // GDPR Art. 9(2)(a) explicit consent (migration 0186, docs/18-dpia-draft.md
  // risk 2) — distinct from the informational disclosure below. Until this is
  // true, the score buttons are disabled and a required checkbox replaces the
  // collapsible "why are we asking?" toggle.
  consented: boolean
  onConsentGranted: () => void
}

export default function MoodCheckIn({ onLogged, onSkip, consented, onConsentGranted }: Props) {
  const { t } = useTranslation()
  const [picked, setPicked] = useState<1 | 2 | 3 | 4 | 5 | null>(null)
  const [note, setNote] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [showDisclosure, setShowDisclosure] = useState(false)
  const [grantingConsent, setGrantingConsent] = useState(false)

  const submit = async (score: 1 | 2 | 3 | 4 | 5) => {
    setPicked(score)
    setSubmitting(true)
    try {
      const result = await api.post<MoodPostResult>('/accounts/me/mood', { score, note: note || undefined })
      onLogged(result)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
      setPicked(null)
    } finally {
      setSubmitting(false)
    }
  }

  const grantConsent = async (checked: boolean) => {
    if (!checked) return // unchecking here does nothing — withdrawal lives in Settings
    setGrantingConsent(true)
    try {
      await api.post('/accounts/me/mood-consent')
      onConsentGranted()
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('common.error'))
    } finally {
      setGrantingConsent(false)
    }
  }

  return (
    <Card className="border-hairline shadow-xs">
      <CardContent className="p-5 space-y-4">
        <div className="flex items-start justify-between gap-2">
          <div className="flex-1">
            <p className="text-sm font-medium text-foreground">{t('home.mood.prompt')}</p>
            <p className="text-xs text-muted-foreground mt-0.5">{t('home.mood.hint')}</p>
            {consented ? (
              <>
                <button
                  type="button"
                  onClick={() => setShowDisclosure((v) => !v)}
                  className="mt-1 text-[11px] text-muted-foreground/70 underline hover:text-foreground"
                  aria-expanded={showDisclosure}
                >
                  {t('home.mood.whyAsk')}
                </button>
                {showDisclosure && (
                  <p className="mt-2 text-[11px] text-muted-foreground/80 leading-relaxed">
                    {t('home.mood.disclosure')}
                  </p>
                )}
              </>
            ) : (
              <div className="mt-2 rounded-md border border-hairline bg-muted/30 p-3 space-y-2.5">
                <p className="text-[11px] text-muted-foreground/80 leading-relaxed">
                  {t('home.mood.disclosure')}
                </p>
                <div className="flex items-start gap-2">
                  <Checkbox
                    id="mood-consent"
                    checked={consented}
                    disabled={grantingConsent}
                    onCheckedChange={(v) => grantConsent(v === true)}
                  />
                  <Label htmlFor="mood-consent" className="text-[11px] font-normal leading-relaxed text-foreground/85">
                    {t('home.mood.consentLabel')}
                  </Label>
                </div>
              </div>
            )}
          </div>
          {onSkip && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={onSkip}
              disabled={submitting}
              className="text-xs text-muted-foreground hover:text-foreground shrink-0"
            >
              {t('home.mood.notToday')}
            </Button>
          )}
        </div>
        <div className="flex gap-2">
          {SCORES.map(({ score, key }) => (
            <button
              key={score}
              type="button"
              disabled={submitting || !consented}
              onClick={() => submit(score)}
              aria-label={t(`home.mood.scale.${key}` as 'home.mood.scale.heavy')}
              className={`flex-1 min-h-11 rounded-md border px-1 py-2 text-xs transition-colors ${
                picked === score
                  ? 'border-primary bg-primary/10 text-foreground'
                  : 'border-hairline text-muted-foreground hover:border-border-strong hover:text-foreground'
              } disabled:opacity-50`}
            >
              {t(`home.mood.scale.${key}` as 'home.mood.scale.heavy')}
            </button>
          ))}
        </div>
        <Input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          maxLength={200}
          placeholder={t('home.mood.notePlaceholder')}
          disabled={submitting || !consented}
        />
        <p className="text-xs text-muted-foreground">
          {t(consented ? 'home.mood.tapToLog' : 'home.mood.consentRequiredHint')}
        </p>
      </CardContent>
    </Card>
  )
}
