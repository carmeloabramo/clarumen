import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { JobDetail } from '../types'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import MarkdownView from './MarkdownView'
import { EmptyState } from '@/components/app/EmptyState'

type Props = { job: JobDetail; onChange: () => void }

export default function InterviewPrepView({ job, onChange }: Props) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const run = async () => {
    setBusy(true); setError(null)
    try {
      await api.post(`/jobs/${job.id}/interview-prep`)
      onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <div className="rounded-md border border-hairline bg-card px-3 py-2 mb-3 flex justify-between items-center gap-4">
        <p className="text-sm text-muted-foreground">
          {t('jobs.interviewPrepHint')}
        </p>
        <Button onClick={run} disabled={busy} size="sm" className="shrink-0">
          {busy ? t('common.generating') : job.interview_prep_md ? t('common.regenerate') : t('common.generate')}
        </Button>
      </div>
      {error && <p className="text-destructive text-sm mb-2" role="alert">{error}</p>}
      {job.interview_prep_md ? (
        <Card className="border-hairline shadow-xs">
          <CardContent className="p-5">
            <MarkdownView value={job.interview_prep_md} />
          </CardContent>
        </Card>
      ) : (
        <EmptyState
          title={t('jobs.nothingYet')}
          action={
            <Button onClick={run} disabled={busy} size="sm">
              {busy ? t('common.generating') : t('common.generate')}
            </Button>
          }
        />
      )}
    </div>
  )
}
