import { useState } from 'react'
import { api } from '../api'
import { JobDetail } from '../types'

type Props = { job: JobDetail; onChange: () => void }

export default function InterviewPrepView({ job, onChange }: Props) {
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
      <div className="flex justify-between items-center mb-3">
        <p className="text-sm text-neutral-600">Generates likely questions, concerns, and stories drawn from your achievement library.</p>
        <button onClick={run} disabled={busy} className="bg-brand-700 text-white rounded px-3 py-1 text-sm disabled:opacity-50 hover:bg-brand-800 transition-colors">
          {busy ? 'Generating…' : job.interview_prep_md ? 'Regenerate' : 'Generate'}
        </button>
      </div>
      {error && <div className="text-red-600 text-sm mb-2">{error}</div>}
      {job.interview_prep_md ? (
        <pre className="bg-white border border-neutral-200 rounded p-4 text-sm whitespace-pre-wrap">
          {job.interview_prep_md}
        </pre>
      ) : (
        <div className="text-neutral-500 text-sm">Nothing yet.</div>
      )}
    </div>
  )
}
