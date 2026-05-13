import { useEffect, useState } from 'react'
import { Download } from 'lucide-react'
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
import { Textarea } from '@/components/ui/textarea'
import LanguageConfirmDialog from './LanguageConfirmDialog'
import { useAccount } from '../hooks/useAccount'

type Template = 'classic_executive' | 'modern_minimalist'

type Props = { job: JobDetail; onChange: () => void }

export default function TailoringView({ job, onChange }: Props) {
  const { t } = useTranslation()
  const [cvs, setCvs] = useState<MasterCV[]>([])
  const [variant, setVariant] = useState<CVSlot>(
    (job.cv_variant_used as CVSlot) ||
      ((job.assessment_json?.overall.recommended_cv_slot as CVSlot) ?? 'slot_1')
  )
  const [template, setTemplate] = useState<Template>('classic_executive')

  useEffect(() => {
    api.get<MasterCV[]>('/strategy/master-cvs').then(setCvs)
  }, [])

  const availableSlots = CV_SLOTS.filter((s) => cvs.find((c) => c.variant === s)?.content_md?.trim())
  const [md, setMd] = useState(job.tailored_cv_md)
  const [pdfUrl, setPdfUrl] = useState<string | null>(
    job.tailored_cv_pdf_path ? `/api/jobs/${job.id}/cv.pdf?t=${Date.now()}` : null
  )
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [langDialogOpen, setLangDialogOpen] = useState(false)
  const { account } = useAccount()

  const fireTailor = async (targetLanguage?: string) => {
    setBusy('tailor'); setError(null)
    try {
      const body: Record<string, string> = { variant }
      if (targetLanguage) body.target_language = targetLanguage
      const res = await api.post<{ markdown: string }>(`/jobs/${job.id}/tailor`, body)
      setMd(res.markdown)
      onChange()
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(null) }
  }

  const tailor = async () => {
    const detected = job.detected_language
    const defaultLang = account?.cv_language ?? 'en'
    if (detected && detected !== defaultLang) {
      setLangDialogOpen(true)
      return
    }
    void fireTailor()
  }

  const saveMd = async () => {
    setBusy('save'); setError(null)
    try {
      await api.put(`/jobs/${job.id}/tailored-cv`, { markdown: md })
      onChange()
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(null) }
  }

  const renderPdf = async () => {
    setBusy('pdf'); setError(null)
    try {
      await api.put(`/jobs/${job.id}/tailored-cv`, { markdown: md })
      await api.post(`/jobs/${job.id}/render-pdf`, { template_key: template })
      setPdfUrl(`/api/jobs/${job.id}/cv.pdf?t=${Date.now()}`)
      onChange()
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(null) }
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

        <Select value={template} onValueChange={(v) => setTemplate(v as Template)}>
          <SelectTrigger className="w-52">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="classic_executive">{t('jobs.tailoring.templates.classicExecutive')}</SelectItem>
            <SelectItem value="modern_minimalist">{t('jobs.tailoring.templates.modernMinimalist')}</SelectItem>
          </SelectContent>
        </Select>

        <Button onClick={tailor} disabled={busy !== null} size="sm">
          {busy === 'tailor' ? t('jobs.tailoring.tailoring') : md ? t('jobs.tailoring.retailor') : t('jobs.tailoring.tailor')}
        </Button>
        <Button onClick={saveMd} disabled={busy !== null} variant="outline" size="sm">
          {t('jobs.tailoring.saveMarkdown')}
        </Button>
        <Button onClick={renderPdf} disabled={busy !== null || !md} variant="outline" size="sm">
          {busy === 'pdf' ? t('jobs.tailoring.rendering') : t('jobs.tailoring.renderPdf')}
        </Button>
        {pdfUrl && (
          <Button asChild variant="ghost" size="sm" className="ml-auto">
            <a href={pdfUrl} download={`${job.company || 'cv'}.pdf`}>
              <Download className="h-4 w-4" />
              {t('jobs.tailoring.downloadPdf')}
            </a>
          </Button>
        )}
      </div>
      {error && <p className="text-destructive text-sm mb-2">{error}</p>}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <Textarea
          value={md}
          onChange={(e) => setMd(e.target.value)}
          rows={32}
          placeholder={t('jobs.tailorEmpty')}
          className="font-mono"
        />
        <Card>
          <CardContent className="p-0 overflow-hidden">
            {pdfUrl ? (
              <iframe src={pdfUrl} title="cv-pdf" className="w-full bg-white" style={{ height: '70vh' }} />
            ) : (
              <p className="p-6 text-sm text-muted-foreground">{t('jobs.pdfEmpty')}</p>
            )}
          </CardContent>
        </Card>
      </div>

      {job.detected_language && account && (
        <LanguageConfirmDialog
          open={langDialogOpen}
          onOpenChange={setLangDialogOpen}
          detectedLanguage={job.detected_language}
          defaultLanguage={account.cv_language}
          onPick={(lang) => void fireTailor(lang)}
        />
      )}
    </div>
  )
}
