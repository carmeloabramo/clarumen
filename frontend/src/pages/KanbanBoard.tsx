import { useEffect, useState } from 'react'
import {
  DndContext,
  DragEndEvent,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
} from '@dnd-kit/core'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { Job, JobStatus } from '../types'
import AddJobModal from '../components/AddJobModal'

const COLUMNS: { id: JobStatus; label: string }[] = [
  { id: 'to_assess', label: 'To assess' },
  { id: 'applied', label: 'Applied' },
  { id: 'interview', label: 'Interview' },
  { id: 'offer', label: 'Offer' },
  { id: 'rejected', label: 'Rejected' },
]

export default function KanbanBoard() {
  const [jobs, setJobs] = useState<Job[]>([])
  const [adding, setAdding] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [hiddenCols, setHiddenCols] = useState<Set<JobStatus>>(new Set())
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }))

  const reload = () => api.get<Job[]>('/jobs').then(setJobs).catch((e) => setError(e.message))

  useEffect(() => { reload() }, [])

  const onDragEnd = async (e: DragEndEvent) => {
    const jobId = String(e.active.id)
    const target = e.over?.id as JobStatus | undefined
    if (!target) return
    const job = jobs.find((j) => j.id === jobId)
    if (!job || job.status === target) return
    setJobs((prev) => prev.map((j) => (j.id === jobId ? { ...j, status: target } : j)))
    try {
      await api.patch(`/jobs/${jobId}/status`, { status: target })
    } catch (err) {
      setError((err as Error).message)
      reload()
    }
  }

  const toggleCol = (id: JobStatus) => {
    setHiddenCols((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id); else next.add(id)
      return next
    })
  }

  const q = search.toLowerCase()
  const filteredJobs = jobs.filter((j) =>
    !q || `${j.title} ${j.company}`.toLowerCase().includes(q)
  )

  const visibleCols = COLUMNS.filter((c) => !hiddenCols.has(c.id))

  return (
    <div className="p-6">
      <div className="flex items-center justify-between mb-3">
        <h1 className="text-2xl font-semibold">Board</h1>
        <button
          onClick={() => setAdding(true)}
          className="bg-brand-700 text-white rounded px-4 py-2 text-sm hover:bg-brand-800 transition-colors"
        >
          + Add job
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-3 mb-4">
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by title or company…"
          className="border border-neutral-300 rounded px-3 py-1.5 text-sm w-56"
        />
        <div className="flex gap-1 flex-wrap">
          {COLUMNS.map((col) => (
            <button
              key={col.id}
              onClick={() => toggleCol(col.id)}
              className={`px-2.5 py-1 rounded text-xs border ${
                hiddenCols.has(col.id)
                  ? 'border-neutral-200 text-neutral-400 bg-neutral-50'
                  : 'border-neutral-400 text-neutral-700 bg-white'
              }`}
            >
              {col.label}
            </button>
          ))}
        </div>
      </div>

      {error && <div className="text-red-600 text-sm mb-3">{error}</div>}

      {jobs.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-24 text-center">
          <p className="text-neutral-500 text-sm mb-3">No jobs yet. Add your first one to get started.</p>
          <button
            onClick={() => setAdding(true)}
            className="bg-brand-700 text-white rounded px-4 py-2 text-sm hover:bg-brand-800 transition-colors"
          >
            + Add job
          </button>
        </div>
      ) : (
        <DndContext sensors={sensors} onDragEnd={onDragEnd}>
          <div className="grid gap-4" style={{ gridTemplateColumns: `repeat(${visibleCols.length}, minmax(0, 1fr))` }}>
            {visibleCols.map((col) => (
              <Column key={col.id} id={col.id} label={col.label} jobs={filteredJobs.filter((j) => j.status === col.id)} />
            ))}
          </div>
        </DndContext>
      )}

      {adding && (
        <AddJobModal
          onClose={() => setAdding(false)}
          onCreated={() => { setAdding(false); reload() }}
        />
      )}
    </div>
  )
}

function Column({ id, label, jobs }: { id: JobStatus; label: string; jobs: Job[] }) {
  const { isOver, setNodeRef } = useDroppable({ id })
  return (
    <div
      ref={setNodeRef}
      className={`bg-neutral-100 rounded-lg p-3 min-h-[60vh] ${isOver ? 'ring-2 ring-neutral-400' : ''}`}
    >
      <div className="flex justify-between items-center mb-3">
        <span className="text-sm font-medium">{label}</span>
        <span className="text-xs text-neutral-500">{jobs.length}</span>
      </div>
      <div className="space-y-2">
        {jobs.map((j) => (
          <Card key={j.id} job={j} />
        ))}
      </div>
    </div>
  )
}

function Card({ job }: { job: Job }) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({ id: job.id })
  const nav = useNavigate()
  const style = transform
    ? { transform: `translate3d(${transform.x}px, ${transform.y}px, 0)` }
    : undefined
  return (
    <div
      ref={setNodeRef}
      style={style}
      {...listeners}
      {...attributes}
      onClick={() => nav(`/jobs/${job.id}`)}
      className={`bg-white border border-neutral-200 rounded p-3 cursor-grab text-sm ${
        isDragging ? 'opacity-50' : ''
      } ${job.status === 'rejected' ? 'opacity-60' : ''}`}
    >
      <div className="font-medium line-clamp-2">{job.title || '(untitled)'}</div>
      <div className="text-xs text-neutral-600">{job.company}</div>
      <div className="text-xs text-neutral-500">{job.location}</div>
      <div className="flex gap-2 mt-2 text-xs">
        {job.fit_score !== null && (
          <span className="bg-neutral-100 rounded px-1.5 py-0.5">Fit {job.fit_score}/10</span>
        )}
        {job.tier && (
          <span className={`rounded px-1.5 py-0.5 ${
            job.tier === 'A' ? 'bg-green-100 text-green-800' :
            job.tier === 'B' ? 'bg-blue-100 text-blue-800' :
            'bg-amber-100 text-amber-800'
          }`}>Tier {job.tier}</span>
        )}
      </div>
    </div>
  )
}
