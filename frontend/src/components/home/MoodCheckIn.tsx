import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api } from '../../api'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'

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
}

export default function MoodCheckIn({ onLogged, onSkip }: Props) {
  const { t } = useTranslation()
  const [picked, setPicked] = useState<1 | 2 | 3 | 4 | 5 | null>(null)
  const [note, setNote] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [showDisclosure, setShowDisclosure] = useState(false)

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

  return (
    <Card className="border-hairline shadow-xs">
      <CardContent className="p-5 space-y-4">
        <div className="flex items-start justify-between gap-2">
          <div className="flex-1">
            <p className="text-sm font-medium text-foreground">{t('home.mood.prompt')}</p>
            <p className="text-xs text-muted-foreground mt-0.5">{t('home.mood.hint')}</p>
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
              disabled={submitting}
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
          disabled={submitting}
        />
        <p className="text-xs text-muted-foreground">{t('home.mood.tapToLog')}</p>
      </CardContent>
    </Card>
  )
}
