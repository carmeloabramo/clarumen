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
  const [pages, setPages] = useState<number | null>(job.tailored_cv_pages ?? null)
  const { account } = useAccount()

  const fireTailor = async (targetLanguage?: string) => {
    setBusy('tailor'); setError(null)
    try {
      const body: Record<string, string> = { variant }
      if (targetLanguage) body.target_language = targetLanguage
      const res = await api.post<{ markdown: string }>(`/jobs/${job.id}/tailor`, body)
      setMd(res.markdown)
      // Re-tailoring invalidates any previously rendered PDF/DOCX (they were
      // built from the prior markdown). Clear the ready-flags so the
      // Download buttons disappear until the user re-renders.
      setPdfUrl(null)
      setDocxReady(false)
      setPages(null)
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
      // Manual edits to the markdown invalidate any previously rendered
      // PDF/DOCX — same reasoning as fireTailor.
      setPdfUrl(null)
      setDocxReady(false)
      setPages(null)
      onChange()
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(null) }
  }

  const [docxReady, setDocxReady] = useState<boolean>(!!job.tailored_cv_docx_path)

  const renderDoc = async (format: 'pdf' | 'docx') => {
    setBusy(format); setError(null)
    try {
      await api.put(`/jobs/${job.id}/tailored-cv`, { markdown: md })
      const res = await api.post<{ pages: number | null }>(
        `/jobs/${job.id}/cv/render`, { format, template_key: template }
      )
      if (format === 'pdf') {
        setPdfUrl(`/api/jobs/${job.id}/cv.pdf?t=${Date.now()}`)
        setPages(res.pages ?? null)
      } else {
        setDocxReady(true)
      }
      onChange()
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(null) }
  }

  // Compress an over-long CV to <=2 pages without dropping roles, then
  // re-render so the page count reflects the condensed result. The condense
  // button is only shown when pages > 2, and any editor edit clears pages
  // (see onMarkdownChange) — so condense is only reachable when the editor
  // matches the last-rendered, server-saved body. That invariant is what
  // makes it safe to skip a PUT here: there are never unsaved edits to lose.
  const condense = async () => {
    setBusy('condense'); setError(null)
    try {
      const res = await api.post<{ markdown: string }>(`/jobs/${job.id}/cv/condense`, {})
      setMd(res.markdown)
      setDocxReady(false)
      const r = await api.post<{ pages: number | null }>(
        `/jobs/${job.id}/cv/render`, { format: 'pdf', template_key: template }
      )
      setPdfUrl(`/api/jobs/${job.id}/cv.pdf?t=${Date.now()}`)
      setPages(r.pages ?? null)
      onChange()
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(null) }
  }

  // Editing the markdown makes the last-measured page count stale, so clear
  // it — this hides the condense banner until the user re-renders, which
  // also guarantees condense never runs against unsaved edits.
  const onMarkdownChange = (v: string) => {
    setMd(v)
    setPages(null)
  }

  return (
    <div>
      <div className="rounded-md border border-hairline bg-card px-3 py-2 mb-4 flex flex-wrap items-center gap-2">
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
        <Button onClick={() => renderDoc('pdf')} disabled={busy !== null || !md} variant="outline" size="sm">
          {busy === 'pdf' ? t('common.rendering') : t('jobs.downloads.preparePdf')}
        </Button>
        <Button onClick={() => renderDoc('docx')} disabled={busy !== null || !md} variant="outline" size="sm">
          {busy === 'docx' ? t('common.rendering') : t('jobs.downloads.prepareDocx')}
        </Button>
      </div>
      {/* Downloads live on a second row so the toolbar above stays clean
          when content wraps on narrow viewports (ml-auto loses its push
          effect once wrapping begins). */}
      {(pdfUrl || docxReady) && (
        <div className="mb-3 flex flex-wrap items-center gap-2 justify-end">
          {pdfUrl && (
            <Button asChild variant="ghost" size="sm">
              <a href={`/api/jobs/${job.id}/cv.pdf?t=${Date.now()}`}>
                <Download className="h-4 w-4" />
                {t('jobs.downloads.downloadPdf')}
              </a>
            </Button>
          )}
          {docxReady && (
            <Button asChild variant="ghost" size="sm">
              <a href={`/api/jobs/${job.id}/cv.docx?t=${Date.now()}`}>
                <Download className="h-4 w-4" />
                {t('jobs.downloads.downloadDocx')}
              </a>
            </Button>
          )}
        </div>
      )}
      {error && <p className="text-destructive text-sm mb-2">{error}</p>}

      {pages != null && (pages > 2 ? (
        <div className="mb-3 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 flex flex-wrap items-center gap-2">
          <p className="text-destructive text-sm flex-1 min-w-[12rem]">
            {t('jobs.tailoring.tooLong', { count: pages })}
          </p>
          <Button onClick={condense} disabled={busy !== null} size="sm">
            {busy === 'condense' ? t('jobs.tailoring.condensing') : t('jobs.tailoring.condense')}
          </Button>
        </div>
      ) : (
        <p className="mb-3 text-sm text-muted-foreground">
          {t('jobs.tailoring.pageCount', { count: pages })}
        </p>
      ))}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <TipTapField
          value={md}
          onChange={onMarkdownChange}
          placeholder={t('jobs.tailorEmpty')}
          minHeight="65vh"
        />
        <Card className="border-hairline shadow-xs">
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
