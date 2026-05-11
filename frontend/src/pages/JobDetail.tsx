import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { JobDetail as JobDetailT } from '../types'
import AssessmentView from '../components/AssessmentView'
import TailoringView from '../components/TailoringView'
import InterviewPrepView from '../components/InterviewPrepView'

type Tab = 'overview' | 'assessment' | 'tailor' | 'prep' | 'raw' | 'structured'

export default function JobDetail() {
  const { id } = useParams<{ id: string }>()
  const nav = useNavigate()
  const [job, setJob] = useState<JobDetailT | null>(null)
  const [tab, setTab] = useState<Tab>('overview')
  const [error, setError] = useState<string | null>(null)

  const reload = () => api.get<JobDetailT>(`/jobs/${id}`).then(setJob).catch((e) => setError(e.message))
  useEffect(() => { reload() }, [id])

  const remove = async () => {
    if (!confirm('Delete this job?')) return
    await api.delete(`/jobs/${id}`)
    nav('/board')
  }

  if (error) return <div className="p-6 text-red-600">{error}</div>
  if (!job) return <div className="p-6 text-neutral-500">Loading…</div>

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <button onClick={() => nav('/board')} className="text-sm text-neutral-500 hover:text-neutral-900 mb-3">
        ← Back to board
      </button>
      <div className="flex items-start justify-between mb-2">
        <div>
          <h1 className="text-2xl font-semibold">{job.title || '(untitled)'}</h1>
          <div className="text-neutral-600">{job.company} · {job.location}</div>
          {job.source_url && (
            <a href={job.source_url} target="_blank" rel="noreferrer" className="text-xs text-blue-600 hover:underline">
              {job.source_url}
            </a>
          )}
        </div>
        <button onClick={remove} className="text-sm text-red-600 hover:text-red-700">Delete</button>
      </div>

      <div className="flex gap-1 my-4 border-b border-neutral-200">
        {([
          ['overview', 'Overview'],
          ['assessment', 'Assessment'],
          ['tailor', 'Tailor CV'],
          ['prep', 'Interview prep'],
          ['raw', 'Raw ad'],
          ['structured', 'Structured'],
        ] as [Tab, string][]).map(([k, label]) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={`px-3 py-2 text-sm border-b-2 -mb-px ${
              tab === k ? 'border-neutral-900 text-neutral-900' : 'border-transparent text-neutral-500'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'overview' && <Overview job={job} onChange={reload} />}
      {tab === 'assessment' && <AssessmentView job={job} onChange={reload} />}
      {tab === 'tailor' && <TailoringView job={job} onChange={reload} />}
      {tab === 'prep' && <InterviewPrepView job={job} onChange={reload} />}
      {tab === 'raw' && (
        <pre className="bg-white border border-neutral-200 rounded p-4 text-sm whitespace-pre-wrap">
          {job.raw_text}
        </pre>
      )}
      {tab === 'structured' && <StructuredView job={job} />}
    </div>
  )
}

type NormalizedJob = {
  remote_policy?: string
  industry?: string
  seniority?: string
  responsibilities?: string[]
  requirements?: string[]
  nice_to_have?: string[]
  tech_stack?: string[]
}

function StructuredView({ job }: { job: JobDetailT }) {
  const n = job.normalized_json as NormalizedJob | null
  if (!n) return <div className="text-neutral-500 text-sm">No structured data available for this job.</div>

  const Section = ({ title, items }: { title: string; items?: string[] }) => {
    if (!items?.length) return null
    return (
      <div>
        <h3 className="text-xs uppercase tracking-wide text-neutral-500 font-medium mb-2">{title}</h3>
        <ul className="space-y-1">
          {items.map((item, i) => (
            <li key={i} className="text-sm text-neutral-800 flex gap-2">
              <span className="text-neutral-400 select-none">–</span>
              <span>{item}</span>
            </li>
          ))}
        </ul>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="bg-white border border-neutral-200 rounded p-4 flex gap-6 text-sm">
        {n.seniority && <div><span className="text-neutral-500">Seniority:</span> {n.seniority}</div>}
        {n.industry && <div><span className="text-neutral-500">Industry:</span> {n.industry}</div>}
        {n.remote_policy && <div><span className="text-neutral-500">Remote:</span> {n.remote_policy}</div>}
      </div>
      <div className="bg-white border border-neutral-200 rounded p-4 space-y-5">
        <Section title="Responsibilities" items={n.responsibilities} />
        <Section title="Requirements" items={n.requirements} />
        <Section title="Nice to have" items={n.nice_to_have} />
        <Section title="Tech stack" items={n.tech_stack} />
      </div>
    </div>
  )
}

function StarRating({ value, onChange }: { value: number | ''; onChange: (v: number | '') => void }) {
  return (
    <div className="flex gap-0.5">
      {[1, 2, 3, 4, 5].map((n) => (
        <button
          key={n}
          type="button"
          onClick={() => onChange(value === n ? '' : n)}
          className={`text-2xl leading-none ${value !== '' && n <= value ? 'text-amber-400' : 'text-neutral-300'} hover:text-amber-300 transition-colors`}
        >
          ★
        </button>
      ))}
    </div>
  )
}

function Overview({ job, onChange }: { job: JobDetailT; onChange: () => void }) {
  const [notes, setNotes] = useState(job.notes)
  const [energy, setEnergy] = useState<number | ''>(job.energy_rating ?? '')

  const save = async () => {
    await api.patch(`/jobs/${job.id}`, {
      notes,
      energy_rating: energy === '' ? null : Number(energy),
    })
    onChange()
  }

  return (
    <div className="grid grid-cols-2 gap-4">
      <div className="bg-white border border-neutral-200 rounded p-4 space-y-2 text-sm">
        <div><b>Status:</b> {job.status}</div>
        <div><b>Fit:</b> {job.fit_score ?? '—'} / 10</div>
        <div><b>Tier:</b> {job.tier ?? '—'}</div>
        <div><b>Comp:</b> {job.comp_min ?? '—'} – {job.comp_max ?? '—'} {job.currency ?? ''}</div>
        <div><b>Recommended CV:</b> {job.cv_variant_used ?? '—'}</div>
        <div><b>Created:</b> {new Date(job.created_at).toLocaleDateString()}</div>
        <div><b>Applied:</b> {job.applied_at ? new Date(job.applied_at).toLocaleDateString() : '—'}</div>
      </div>
      <div className="bg-white border border-neutral-200 rounded p-4 space-y-3">
        <div>
          <label className="block text-xs uppercase tracking-wide text-neutral-500 mb-1">Energy rating</label>
          <StarRating value={energy} onChange={setEnergy} />
        </div>
        <div>
          <label className="block text-xs uppercase tracking-wide text-neutral-500 mb-1">Notes</label>
          <textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            rows={6}
            className="w-full border border-neutral-300 rounded px-2 py-1 text-sm"
          />
        </div>
        <button onClick={save} className="bg-brand-700 text-white rounded px-3 py-1 text-sm hover:bg-brand-800 transition-colors">Save</button>
      </div>
    </div>
  )
}
