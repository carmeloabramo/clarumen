import { useState } from 'react'
import { api } from '../api'
import { JobDetail } from '../types'

type Variant = 'transformation' | 'systems' | 'product'
type Template = 'classic_executive' | 'modern_minimalist'

const TEMPLATE_FOR_VARIANT: Record<Variant, Template> = {
  transformation: 'classic_executive',
  systems: 'modern_minimalist',
  product: 'modern_minimalist',
}

type Props = { job: JobDetail; onChange: () => void }

export default function TailoringView({ job, onChange }: Props) {
  const [variant, setVariant] = useState<Variant>(
    (job.cv_variant_used as Variant) ||
      ((job.assessment_json?.overall.recommended_cv_variant as Variant) ?? 'transformation')
  )
  const [template, setTemplate] = useState<Template>(TEMPLATE_FOR_VARIANT[variant])
  const [md, setMd] = useState(job.tailored_cv_md)
  const [pdfUrl, setPdfUrl] = useState<string | null>(
    job.tailored_cv_pdf_path ? `/api/jobs/${job.id}/cv.pdf?t=${Date.now()}` : null
  )
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const tailor = async () => {
    setBusy('tailor'); setError(null)
    try {
      const res = await api.post<{ markdown: string }>(`/jobs/${job.id}/tailor`, { variant })
      setMd(res.markdown)
      onChange()
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(null) }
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
      <div className="flex items-center gap-3 mb-3">
        <select
          value={variant}
          onChange={(e) => { const v = e.target.value as Variant; setVariant(v); setTemplate(TEMPLATE_FOR_VARIANT[v]) }}
          className="border border-neutral-300 rounded px-2 py-1 text-sm"
        >
          <option value="transformation">Transformation</option>
          <option value="systems">Systems & Operations</option>
          <option value="product">Technical Product / Platform</option>
        </select>
        <select
          value={template}
          onChange={(e) => setTemplate(e.target.value as Template)}
          className="border border-neutral-300 rounded px-2 py-1 text-sm"
        >
          <option value="classic_executive">Classic Executive</option>
          <option value="modern_minimalist">Modern Minimalist</option>
        </select>
        <button
          onClick={tailor}
          disabled={busy !== null}
          className="bg-neutral-900 text-white rounded px-3 py-1 text-sm disabled:opacity-50"
        >
          {busy === 'tailor' ? 'Tailoring…' : md ? 'Re-tailor' : 'Tailor CV'}
        </button>
        <button
          onClick={saveMd}
          disabled={busy !== null}
          className="bg-neutral-100 rounded px-3 py-1 text-sm disabled:opacity-50"
        >
          Save markdown
        </button>
        <button
          onClick={renderPdf}
          disabled={busy !== null || !md}
          className="bg-neutral-100 rounded px-3 py-1 text-sm disabled:opacity-50"
        >
          {busy === 'pdf' ? 'Rendering…' : 'Render PDF'}
        </button>
        {pdfUrl && (
          <a href={pdfUrl} download={`${job.company || 'cv'}.pdf`} className="text-sm text-blue-600 hover:underline ml-auto">
            Download PDF
          </a>
        )}
      </div>
      {error && <div className="text-red-600 text-sm mb-2">{error}</div>}

      <div className="grid grid-cols-2 gap-3">
        <textarea
          value={md}
          onChange={(e) => setMd(e.target.value)}
          rows={32}
          placeholder="Tailored CV markdown will appear here. Edit freely."
          className="w-full border border-neutral-300 rounded p-3 text-sm font-mono"
        />
        <div className="border border-neutral-300 rounded overflow-hidden bg-white">
          {pdfUrl ? (
            <iframe src={pdfUrl} title="cv-pdf" className="w-full" style={{ height: '70vh' }} />
          ) : (
            <div className="p-6 text-sm text-neutral-500">PDF preview will appear here after Render PDF.</div>
          )}
        </div>
      </div>
    </div>
  )
}
