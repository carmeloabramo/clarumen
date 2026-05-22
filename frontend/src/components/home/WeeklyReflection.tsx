import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api } from '../../api'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'

type Props = {
  initialContent: string | null
  lastWeekContent: string | null
  onSaved: (content: string) => void
}

export default function WeeklyReflection({ initialContent, lastWeekContent, onSaved }: Props) {
  const { t } = useTranslation()
  const [content, setContent] = useState(initialContent ?? '')
  const [submitting, setSubmitting] = useState(false)

  if (initialContent !== null) return null

  const submit = async () => {
    const trimmed = content.trim()
    if (!trimmed) return
    setSubmitting(true)
    try {
      const result = await api.post<{ content: string }>('/accounts/me/weekly-reflection', {
        content: trimmed,
      })
      onSaved(result.content)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Card className="border-hairline shadow-xs">
      <CardContent className="p-5 space-y-3">
        <div>
          <p className="text-sm font-medium text-foreground">{t('home.weeklyReflection.prompt')}</p>
          <p className="text-xs text-muted-foreground mt-0.5">{t('home.weeklyReflection.hint')}</p>
        </div>
        <Textarea
          value={content}
          onChange={(e) => setContent(e.target.value)}
          maxLength={1000}
          rows={3}
          placeholder={t('home.weeklyReflection.placeholder')}
          disabled={submitting}
        />
        <div className="flex items-center justify-between">
          {lastWeekContent ? (
            <p className="text-xs text-muted-foreground italic max-w-md truncate">
              {t('home.weeklyReflection.lastWeek')}: &ldquo;{lastWeekContent}&rdquo;
            </p>
          ) : (
            <span />
          )}
          <Button size="sm" onClick={submit} disabled={!content.trim() || submitting}>
            {submitting ? '…' : t('common.save')}
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
