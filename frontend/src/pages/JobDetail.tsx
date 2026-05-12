import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, ExternalLink, Star } from 'lucide-react'
import { api } from '../api'
import { JobDetail as JobDetailT } from '../types'
import AssessmentView from '../components/AssessmentView'
import TailoringView from '../components/TailoringView'
import InterviewPrepView from '../components/InterviewPrepView'
import CoverLetterView from '../components/CoverLetterView'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

type Tab = 'overview' | 'assessment' | 'tailor' | 'cover' | 'prep' | 'raw' | 'structured'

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

  if (error) return <p className="p-6 text-destructive">{error}</p>
  if (!job) {
    return (
      <div className="p-6 max-w-5xl mx-auto space-y-4">
        <Skeleton className="h-4 w-32" />
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <Button variant="ghost" size="sm" onClick={() => nav('/board')} className="-ml-3 mb-3 text-muted-foreground">
        <ArrowLeft className="h-4 w-4" />
        Back to board
      </Button>
      <div className="flex items-start justify-between mb-2 gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold text-foreground">{job.title || '(untitled)'}</h1>
          <p className="text-muted-foreground">{job.company} · {job.location}</p>
          {job.source_url && (
            <a
              href={job.source_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-xs text-primary hover:underline mt-0.5"
            >
              <ExternalLink className="h-3 w-3" />
              {job.source_url}
            </a>
          )}
        </div>
        <Button variant="ghost" size="sm" onClick={remove} className="text-destructive hover:text-destructive hover:bg-destructive/10 shrink-0">
          Delete
        </Button>
      </div>

      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)} className="mt-4">
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="assessment">Assessment</TabsTrigger>
          <TabsTrigger value="tailor">Tailor CV</TabsTrigger>
          <TabsTrigger value="cover">Cover letter</TabsTrigger>
          <TabsTrigger value="prep">Interview prep</TabsTrigger>
          <TabsTrigger value="raw">Raw ad</TabsTrigger>
          <TabsTrigger value="structured">Structured</TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="mt-5">
          <Overview job={job} onChange={reload} />
        </TabsContent>
        <TabsContent value="assessment" className="mt-5">
          <AssessmentView job={job} onChange={reload} />
        </TabsContent>
        <TabsContent value="tailor" className="mt-5">
          <TailoringView job={job} onChange={reload} />
        </TabsContent>
        <TabsContent value="cover" className="mt-5">
          <CoverLetterView job={job} onChange={reload} />
        </TabsContent>
        <TabsContent value="prep" className="mt-5">
          <InterviewPrepView job={job} onChange={reload} />
        </TabsContent>
        <TabsContent value="raw" className="mt-5">
          <Card>
            <CardContent className="p-4">
              <pre className="text-sm whitespace-pre-wrap text-foreground">{job.raw_text}</pre>
            </CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="structured" className="mt-5">
          <StructuredView job={job} />
        </TabsContent>
      </Tabs>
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
  if (!n) return <p className="text-muted-foreground text-sm">No structured data available for this job.</p>

  const Section = ({ title, items }: { title: string; items?: string[] }) => {
    if (!items?.length) return null
    return (
      <div>
        <h3 className="text-xs uppercase tracking-wide text-muted-foreground font-medium mb-2">{title}</h3>
        <ul className="space-y-1">
          {items.map((item, i) => (
            <li key={i} className="text-sm text-foreground flex gap-2">
              <span className="text-muted-foreground select-none">–</span>
              <span>{item}</span>
            </li>
          ))}
        </ul>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="p-4 flex flex-wrap gap-6 text-sm">
          {n.seniority && <div><span className="text-muted-foreground">Seniority:</span> {n.seniority}</div>}
          {n.industry && <div><span className="text-muted-foreground">Industry:</span> {n.industry}</div>}
          {n.remote_policy && <div><span className="text-muted-foreground">Remote:</span> {n.remote_policy}</div>}
        </CardContent>
      </Card>
      <Card>
        <CardContent className="p-4 space-y-5">
          <Section title="Responsibilities" items={n.responsibilities} />
          <Section title="Requirements" items={n.requirements} />
          <Section title="Nice to have" items={n.nice_to_have} />
          <Section title="Tech stack" items={n.tech_stack} />
        </CardContent>
      </Card>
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
          aria-label={`Rate ${n}`}
          className={cn(
            'p-0.5 transition-colors',
            value !== '' && n <= value
              ? 'text-amber-400'
              : 'text-muted-foreground/40 hover:text-amber-300'
          )}
        >
          <Star className="h-6 w-6 fill-current" />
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
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
      <Card>
        <CardContent className="p-4 space-y-2 text-sm">
          <div><span className="text-muted-foreground">Status:</span> {job.status}</div>
          <div><span className="text-muted-foreground">Fit:</span> {job.fit_score ?? '—'} / 10</div>
          <div><span className="text-muted-foreground">Tier:</span> {job.tier ?? '—'}</div>
          <div><span className="text-muted-foreground">Comp:</span> {job.comp_min ?? '—'} – {job.comp_max ?? '—'} {job.currency ?? ''}</div>
          <div><span className="text-muted-foreground">Recommended CV:</span> {job.cv_variant_used ?? '—'}</div>
          <div><span className="text-muted-foreground">Created:</span> {new Date(job.created_at).toLocaleDateString()}</div>
          <div><span className="text-muted-foreground">Applied:</span> {job.applied_at ? new Date(job.applied_at).toLocaleDateString() : '—'}</div>
        </CardContent>
      </Card>
      <Card>
        <CardContent className="p-4 space-y-3">
          <div className="space-y-1.5">
            <Label className="text-xs uppercase tracking-wide text-muted-foreground">Energy rating</Label>
            <StarRating value={energy} onChange={setEnergy} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="notes" className="text-xs uppercase tracking-wide text-muted-foreground">Notes</Label>
            <Textarea id="notes" value={notes} onChange={(e) => setNotes(e.target.value)} rows={6} />
          </div>
          <Button size="sm" onClick={save}>Save</Button>
        </CardContent>
      </Card>
    </div>
  )
}
