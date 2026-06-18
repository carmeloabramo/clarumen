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
import TipTapField from './TipTapField'
import LanguageConfirmDialog from './LanguageConfirmDialog'
import { useAccount } from '../hooks/useAccount'
import { useAutoRender } from '../hooks/useAutoRender'

type Props = { job: JobDetail; onChange: () => void }

export default function CoverLetterView({ job, onChange }: Props) {
  const { t } = useTranslation()
  const [cvs, setCvs] = useState<MasterCV[]>([])
  const [variant, setVariant] = useState<CVSlot>(
    (job.cv_variant_used as CVSlot) ||
      ((job.assessment_json?.overall.recommended_cv_slot as CVSlot) ?? 'slot_1')
  )
  const [md, setMd] = useState(job.cover_letter_md ?? '')
  const [pdfUrl, setPdfUrl] = useState<string | null>(
    job.cover_letter_pdf_path ? `/api/jobs/${job.id}/cover-letter.pdf?t=${Date.now()}` : null
  )
  const [busy, setBusy] = useState<'gen' | 'save' | 'pdf' | 'docx' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [langDialogOpen, setLangDialogOpen] = useState(false)
  const [docxReady, setDocxReady] = useState<boolean>(!!job.cover_letter_docx_path)
  const { account } = useAccount()

  useEffect(() => {
    api.get<MasterCV[]>('/strategy/master-cvs').then(setCvs)
  }, [])

  const availableSlots = CV_SLOTS.filter(
    (s) => cvs.find((c) => c.variant === s)?.content_md?.trim()
  )

  const fireApi = async (targetLanguage?: string) => {
    setBusy('gen'); setError(null)
    try {
      const body: Record<string, string> = { variant }
      if (targetLanguage) body.target_language = targetLanguage
      const res = await api.post<JobDetail>(`/jobs/${job.id}/cover-letter`, body)
      setMd(res.cover_letter_md ?? '')
      // The backend auto-renders the PDF after generation; a null path
      // means the render degraded — fall back to the empty preview state.
      setPdfUrl(
        res.cover_letter_pdf_path
          ? `/api/jobs/${job.id}/cover-letter.pdf?t=${Date.now()}`
          : null
      )
      setDocxReady(false)
      onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  const saveMd = async () => {
    setBusy('save')
    setError(null)
    try {
      await api.put(`/jobs/${job.id}/cover-letter`, { markdown: md })
      // Manual edits invalidate any previously rendered PDF/DOCX.
      setPdfUrl(null)
      setDocxReady(false)
      onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  const renderDoc = async (format: 'pdf' | 'docx') => {
    setBusy(format); setError(null)
    try {
      await api.put(`/jobs/${job.id}/cover-letter`, { markdown: md })
      await api.post(`/jobs/${job.id}/cover-letter/render`, { format })
      if (format === 'pdf') {
        setPdfUrl(`/api/jobs/${job.id}/cover-letter.pdf?t=${Date.now()}`)
      } else {
        setDocxReady(true)
      }
      onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  // Debounced auto-render: mirror TailoringView so editing the cover letter
  // refreshes the PDF preview without pressing "Prepare PDF". Render is free +
  // local; `auto: true` keeps it out of the activity log.
  const { state: autoState } = useAutoRender(md, {
    initial: job.cover_letter_md ?? '',
    ready: busy === null && !!md.trim(),
    render: async (snapshot) => {
      await api.put(`/jobs/${job.id}/cover-letter`, { markdown: snapshot })
      await api.post(`/jobs/${job.id}/cover-letter/render`, { format: 'pdf', auto: true })
    },
    apply: () => {
      setPdfUrl(`/api/jobs/${job.id}/cover-letter.pdf?t=${Date.now()}`)
      onChange()
    },
  })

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
      <div className="rounded-md border border-hairline bg-card px-3 py-2 mb-3 flex flex-wrap items-center gap-2">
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
        <Button onClick={run} disabled={busy !== null} size="sm">
          {busy === 'gen' ? t('common.generating') : md ? t('common.regenerate') : t('common.generate')}
        </Button>
        <Button onClick={saveMd} disabled={busy !== null || !md} variant="outline" size="sm">
          {t('jobs.tailoring.saveMarkdown')}
        </Button>
        <Button onClick={() => renderDoc('pdf')} disabled={busy !== null || !md} variant="outline" size="sm">
          {busy === 'pdf' ? t('common.rendering') : t('jobs.downloads.preparePdf')}
        </Button>
        <Button onClick={() => renderDoc('docx')} disabled={busy !== null || !md} variant="outline" size="sm">
          {busy === 'docx' ? t('common.rendering') : t('jobs.downloads.prepareDocx')}
        </Button>
        <div className="flex items-center gap-2 ml-auto">
          {pdfUrl && (
            <Button asChild variant="ghost" size="sm">
              {/* download=1 → attachment disposition; the iframe preview uses
                  the inline default so reloads never trigger downloads. */}
              <a href={`/api/jobs/${job.id}/cover-letter.pdf?download=1&t=${Date.now()}`}>
                <Download className="h-4 w-4" />
                {t('jobs.downloads.downloadPdf')}
              </a>
            </Button>
          )}
          {docxReady && (
            <Button asChild variant="ghost" size="sm">
              <a href={`/api/jobs/${job.id}/cover-letter.docx?t=${Date.now()}`}>
                <Download className="h-4 w-4" />
                {t('jobs.downloads.downloadDocx')}
              </a>
            </Button>
          )}
        </div>
      </div>
      <p className="text-xs text-muted-foreground mb-2">
        {t('jobs.coverLetterHint')}
      </p>
      {error && <p className="text-destructive text-sm mb-2">{error}</p>}

      {/* ── Editor + PDF preview ── */}
      <div className="flex items-center justify-end h-4 mb-1">
        {autoState === 'rendering' && (
          <span className="text-xs text-muted-foreground animate-pulse">{t('jobs.autoRender.updating')}</span>
        )}
        {autoState === 'done' && (
          <span className="text-xs text-muted-foreground/70">{t('jobs.autoRender.updated')}</span>
        )}
        {autoState === 'error' && (
          <span className="text-xs text-amber-600 dark:text-amber-400">{t('jobs.autoRender.error')}</span>
        )}
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <TipTapField
          value={md}
          onChange={setMd}
          placeholder={t('jobs.nothingYet')}
          minHeight="65vh"
        />
        <Card className="border-hairline shadow-xs">
          <CardContent className="p-0 overflow-hidden">
            {pdfUrl ? (
              <iframe src={pdfUrl} title="cover-letter-pdf" className="w-full bg-white" style={{ height: '70vh' }} />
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
          onPick={(lang) => void fireApi(lang)}
        />
      )}
    </div>
  )
}
