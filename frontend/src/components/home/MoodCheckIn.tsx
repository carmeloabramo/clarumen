import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api } from '../../api'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'

type MoodPostResult = { score: number; note: string | null; logged_at: string }

const SCORES: ReadonlyArray<{ score: 1 | 2 | 3 | 4 | 5; emoji: string }> = [
  { score: 1, emoji: '😞' },
  { score: 2, emoji: '😕' },
  { score: 3, emoji: '😐' },
  { score: 4, emoji: '🙂' },
  { score: 5, emoji: '😄' },
]

export default function MoodCheckIn({ onLogged }: { onLogged: (m: MoodPostResult) => void }) {
  const { t } = useTranslation()
  const [picked, setPicked] = useState<1 | 2 | 3 | 4 | 5 | null>(null)
  const [note, setNote] = useState('')
  const [submitting, setSubmitting] = useState(false)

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
    <Card>
      <CardContent className="p-5 space-y-4">
        <div>
          <p className="text-sm font-medium text-foreground">{t('home.mood.prompt')}</p>
          <p className="text-xs text-muted-foreground mt-0.5">{t('home.mood.hint')}</p>
        </div>
        <div className="flex gap-2">
          {SCORES.map(({ score, emoji }) => (
            <button
              key={score}
              type="button"
              disabled={submitting}
              onClick={() => submit(score)}
              aria-label={t(`home.mood.score${score}` as const)}
              className={`flex-1 h-12 rounded-md border text-2xl transition-colors ${
                picked === score
                  ? 'border-primary bg-primary/10'
                  : 'border-border hover:bg-accent'
              } disabled:opacity-50`}
            >
              <span aria-hidden="true">{emoji}</span>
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
