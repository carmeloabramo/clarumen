import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { api } from '../api'
import { SectionCard } from '@/components/app/SectionCard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { formatDate } from '@/lib/formatDate'

// Mirror of NoteOut (backend app/api/capture.py). Notes come from the user in
// the app, from their own AI over MCP, and later from the coach; they are kept
// until the user deletes them.
export type Note = {
  id: string
  job_id: string | null
  body: string
  source: 'app' | 'mcp' | 'coach'
  client_name: string | null
  created_at: string
  updated_at: string
}

const MAX_CHARS = 8000

/** The user's notes: general ones (Your profile) or the ones on one job. */
export default function NotesCard({ jobId, className }: { jobId?: string; className?: string }) {
  const { t } = useTranslation()
  const [notes, setNotes] = useState<Note[] | null>(null)
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)

  const path = jobId ? `/notes?job_id=${encodeURIComponent(jobId)}` : '/notes'

  const load = useCallback(async () => {
    try {
      setNotes(await api.get<Note[]>(path))
    } catch {
      setNotes([])
    }
  }, [path])

  useEffect(() => {
    void load()
  }, [load])

  const add = async () => {
    const body = draft.trim()
    if (!body) return
    setSaving(true)
    try {
      const note = await api.post<Note>('/notes', { body, job_id: jobId ?? null })
      setNotes((prev) => [note, ...(prev ?? [])])
      setDraft('')
      toast.success(t('notesCard.saved'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <SectionCard
      className={className}
      title={t(jobId ? 'notesCard.jobTitle' : 'notesCard.title')}
      description={t(jobId ? 'notesCard.jobHint' : 'notesCard.hint')}
    >
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault()
          void add()
        }}
      >
        <Textarea
          value={draft}
          maxLength={MAX_CHARS}
          rows={3}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={t(jobId ? 'notesCard.jobPlaceholder' : 'notesCard.placeholder')}
          aria-label={t(jobId ? 'notesCard.jobPlaceholder' : 'notesCard.placeholder')}
        />
        <Button type="submit" size="sm" disabled={saving || !draft.trim()}>
          <Plus className="mr-1 h-4 w-4" />
          {t('notesCard.add')}
        </Button>
      </form>
      {notes === null ? (
        <Skeleton className="mt-4 h-16 w-full rounded-md" />
      ) : notes.length === 0 ? (
        <p className="mt-4 text-xs text-muted-foreground">{t('notesCard.empty')}</p>
      ) : (
        <ul className="mt-4 space-y-3">
          {notes.map((n) => (
            <NoteRow
              key={n.id}
              note={n}
              onSaved={(row) => setNotes((prev) => (prev ?? []).map((x) => (x.id === row.id ? row : x)))}
              onDeleted={() => setNotes((prev) => (prev ?? []).filter((x) => x.id !== n.id))}
            />
          ))}
        </ul>
      )}
    </SectionCard>
  )
}

function NoteRow({
  note,
  onSaved,
  onDeleted,
}: {
  note: Note
  onSaved: (n: Note) => void
  onDeleted: () => void
}) {
  const { t } = useTranslation()
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(note.body)
  const [busy, setBusy] = useState(false)

  const save = async () => {
    setBusy(true)
    try {
      onSaved(await api.patch<Note>(`/notes/${note.id}`, { body: text }))
      setEditing(false)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    setBusy(true)
    try {
      await api.delete(`/notes/${note.id}`)
      onDeleted()
      toast.success(t('notesCard.deleted'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
      setBusy(false)
    }
  }

  const from =
    note.source === 'mcp'
      ? t('notesCard.fromApp', { name: note.client_name || t('notesCard.yourAi') })
      : note.source === 'coach'
        ? t('notesCard.fromCoach')
        : null

  return (
    <li className="rounded-md border border-hairline p-3">
      <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span>{formatDate(note.created_at)}</span>
        {from && <Badge variant="secondary">{from}</Badge>}
        <div className="ml-auto flex gap-1">
          {!editing && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-7 px-2"
              onClick={() => setEditing(true)}
              aria-label={t('notesCard.edit')}
            >
              <Pencil className="h-3.5 w-3.5" />
            </Button>
          )}
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 px-2"
            disabled={busy}
            onClick={() => void remove()}
            aria-label={t('notesCard.delete')}
          >
            <Trash2 className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>
      {editing ? (
        <div className="space-y-2">
          <Textarea value={text} maxLength={MAX_CHARS} rows={4} onChange={(e) => setText(e.target.value)} />
          <div className="flex gap-2">
            <Button type="button" size="sm" disabled={busy || !text.trim()} onClick={() => void save()}>
              {t('common.save')}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => {
                setText(note.body)
                setEditing(false)
              }}
            >
              {t('common.cancel')}
            </Button>
          </div>
        </div>
      ) : (
        <p className="whitespace-pre-wrap text-sm text-foreground">{note.body}</p>
      )}
    </li>
  )
}
