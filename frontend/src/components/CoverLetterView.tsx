import { useEffect, useState } from 'react'
import MDEditor from '@uiw/react-md-editor'
import { useTheme } from 'next-themes'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { CV_SLOTS, CVSlot, JobDetail, MasterCV } from '../types'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import LanguageConfirmDialog from './LanguageConfirmDialog'
import { useAccount } from '../hooks/useAccount'

type Props = { job: JobDetail; onChange: () => void }

export default function CoverLetterView({ job, onChange }: Props) {
  const { t } = useTranslation()
  const [cvs, setCvs] = useState<MasterCV[]>([])
  const [variant, setVariant] = useState<CVSlot>(
    (job.cv_variant_used as CVSlot) ||
      ((job.assessment_json?.overall.recommended_cv_slot as CVSlot) ?? 'slot_1')
  )
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [langDialogOpen, setLangDialogOpen] = useState(false)
  const { resolvedTheme } = useTheme()
  const { account } = useAccount()

  useEffect(() => {
    api.get<MasterCV[]>('/strategy/master-cvs').then(setCvs)
  }, [])

  const availableSlots = CV_SLOTS.filter(
    (s) => cvs.find((c) => c.variant === s)?.content_md?.trim()
  )

  const fireApi = async (targetLanguage?: string) => {
    setBusy(true); setError(null)
    try {
      const body: Record<string, string> = { variant }
      if (targetLanguage) body.target_language = targetLanguage
      await api.post(`/jobs/${job.id}/cover-letter`, body)
      onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const run = async () => {
    const detected = job.detected_language
    const defaultLang = account?.cv_language ?? 'en'
    if (detected && detected !== defaultLang) {
      setLangDialogOpen(true)
      return
    }
    void fireApi()
  }

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <Select value={variant} onValueChange={(v) => setVariant(v as CVSlot)}>
          <SelectTrigger className="w-44">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {(availableSlots.length ? availableSlots : CV_SLOTS).map((s) => {
              const cv = cvs.find((c) => c.variant === s)
              const label = cv?.title?.trim() || s.replace('_', ' ')
              return <SelectItem key={s} value={s}>{label}</SelectItem>
            })}
          </SelectContent>
        </Select>
        <Button onClick={run} disabled={busy} size="sm">
          {busy ? t('common.generating') : job.cover_letter_md ? t('common.regenerate') : t('common.generate')}
        </Button>
        <p className="text-xs text-muted-foreground ml-2">
          {t('jobs.coverLetterHint')}
        </p>
      </div>
      {error && <p className="text-destructive text-sm mb-2">{error}</p>}
      {job.cover_letter_md ? (
        <Card>
          <CardContent
            className="p-4"
            data-color-mode={resolvedTheme === 'dark' ? 'dark' : 'light'}
          >
            <MDEditor.Markdown
              source={job.cover_letter_md}
              style={{ background: 'transparent' }}
            />
          </CardContent>
        </Card>
      ) : (
        <p className="text-muted-foreground text-sm">{t('jobs.nothingYet')}</p>
      )}

      {job.detected_language && account && (
        <LanguageConfirmDialog
          open={langDialogOpen}
          onOpenChange={setLangDialogOpen}
          detectedLanguage={job.detected_language}
          defaultLanguage={account.cv_language}
          onPick={(lang) => void fireApi(lang)}
        />
      )}
    </div>
  )
}
