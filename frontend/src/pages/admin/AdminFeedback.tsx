import { useEffect, useState } from 'react'
import { Bug, Download, ExternalLink, HeartHandshake, Lightbulb, MessageCircleQuestion, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { api, ApiError, BASE } from '../../api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { safeLinkOrPath } from '@/lib/safeUrl'
import { cn } from '@/lib/utils'
import PaySurveyResults from './PaySurveyResults'
import { formatDateTime } from '@/lib/formatDate'

type Feedback = {
  id: string
  kind: 'bug' | 'idea' | 'praise' | 'question' | string
  text: string
  url: string | null
  user_agent: string | null
  contact_email: string | null
  account_email: string | null
  profile_name: string | null
  created_at: string
}

const KIND_ICONS: Record<string, typeof Bug> = {
  bug: Bug,
  idea: Lightbulb,
  praise: HeartHandshake,
  question: MessageCircleQuestion,
}

const KIND_STYLES: Record<string, string> = {
  bug: 'bg-destructive/10 text-destructive',
  idea: 'bg-attention/10 text-attention',
  praise: 'bg-accent/40 text-accent-foreground',
  question: 'bg-primary/10 text-primary',
}

function KindBadge({ kind }: { kind: string }) {
  const Icon = KIND_ICONS[kind] ?? MessageCircleQuestion
  return (
    <span className={cn('inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium', KIND_STYLES[kind] ?? 'bg-muted text-muted-foreground')}>
      <Icon className="h-3 w-3" />
      {kind}
    </span>
  )
}

export default function AdminFeedback() {
  const [rows, setRows] = useState<Feedback[] | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  useEffect(() => {
    api.get<Feedback[]>('/admin/feedback').then(setRows).catch(() => setRows([]))
  }, [])

  async function handleDelete(id: string) {
    if (!window.confirm('Delete this feedback? This cannot be undone.')) return
    setDeletingId(id)
    try {
      await api.delete(`/admin/feedback/${id}`)
      setRows(prev => (prev ? prev.filter(r => r.id !== id) : prev))
      toast.success('Feedback deleted')
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : 'Failed to delete feedback'
      toast.error(msg)
    } finally {
      setDeletingId(null)
    }
  }

  if (rows === null) {
    return (
      <div className="space-y-2">
        {[1, 2, 3, 4, 5].map(i => <Skeleton key={i} className="h-14 w-full" />)}
      </div>
    )
  }

  return (
    <div className="space-y-8">
    <PaySurveyResults />
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <p className="text-sm text-muted-foreground">
          {rows.length} {rows.length === 1 ? 'item' : 'items'}
        </p>
        {/*
          Plain <a download> through `BASE` — in production this points at the
          API origin (api.clarumen.com). The <a download> is a top-level GET
          navigation, so the SameSite=lax ja_session cookie still rides it
          (same registrable domain as the SPA), and require_admin on the
          backend authenticates the request. Tripwire: if a future cutover
          moves auth off cookies (e.g. to Authorization: Bearer tokens), this
          anchor will 401 silently — swap to a fetch + Blob download then.
        */}
        <Button asChild variant="outline" size="sm">
          <a href={`${BASE}/admin/feedback.csv`} download>
            <Download className="h-4 w-4" />
            Download CSV
          </a>
        </Button>
      </div>

      {rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No feedback yet.</p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-24">Kind</TableHead>
              <TableHead>Message</TableHead>
              <TableHead className="w-44">From</TableHead>
              <TableHead className="w-32">Context</TableHead>
              <TableHead className="w-32">When</TableHead>
              <TableHead className="w-16 text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => {
              const replyTo = r.contact_email || r.account_email
              return (
                <TableRow key={r.id}>
                  <TableCell><KindBadge kind={r.kind} /></TableCell>
                  <TableCell className="text-sm whitespace-pre-wrap break-words max-w-xl">{r.text}</TableCell>
                  <TableCell className="text-xs">
                    <div className="font-medium text-foreground">{r.account_email ?? 'unknown'}</div>
                    {r.profile_name && <div className="text-muted-foreground">{r.profile_name}</div>}
                    {replyTo && (
                      <a href={`mailto:${replyTo}?subject=Re%3A%20your%20Clarumen%20feedback`} className="text-primary hover:underline">
                        Reply
                      </a>
                    )}
                  </TableCell>
                  <TableCell className="text-xs">
                    {/* `url` is user-supplied. Only link it when it is a
                        same-site path or http(s); anything else (e.g. a
                        `javascript:` value) is shown as inert text. */}
                    {r.url && safeLinkOrPath(r.url) && (
                      <a href={safeLinkOrPath(r.url) ?? undefined} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground">
                        <ExternalLink className="h-3 w-3" /> {r.url}
                      </a>
                    )}
                    {r.url && !safeLinkOrPath(r.url) && (
                      <span className="break-all text-muted-foreground">{r.url}</span>
                    )}
                    {!r.url && <Badge variant="secondary" className="text-[10px] py-0">—</Badge>}
                  </TableCell>
                  <TableCell className="text-xs text-muted-foreground">
                    {formatDateTime(r.created_at)}
                  </TableCell>
                  <TableCell className="text-right">
                    <Button
                      variant="ghost"
                      size="icon"
                      disabled={deletingId === r.id}
                      onClick={() => handleDelete(r.id)}
                      className="text-muted-foreground hover:text-destructive hover:bg-destructive/10"
                      aria-label="Delete feedback"
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      )}
    </div>
    </div>
  )
}
