import { useEffect, useState } from 'react'
import { Bug, ExternalLink, HeartHandshake, Lightbulb, MessageCircleQuestion } from 'lucide-react'
import { api } from '../../api'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { cn } from '@/lib/utils'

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
  bug: 'bg-red-100 text-red-900 dark:bg-red-950/50 dark:text-red-300',
  idea: 'bg-amber-100 text-amber-900 dark:bg-amber-950/50 dark:text-amber-300',
  praise: 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300',
  question: 'bg-blue-100 text-blue-900 dark:bg-blue-950/50 dark:text-blue-300',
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

  useEffect(() => {
    api.get<Feedback[]>('/admin/feedback').then(setRows).catch(() => setRows([]))
  }, [])

  if (rows === null) {
    return (
      <div className="space-y-2">
        {[1, 2, 3, 4, 5].map(i => <Skeleton key={i} className="h-14 w-full" />)}
      </div>
    )
  }

  if (rows.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">No feedback yet.</p>
    )
  }

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead className="w-24">Kind</TableHead>
          <TableHead>Message</TableHead>
          <TableHead className="w-44">From</TableHead>
          <TableHead className="w-32">Context</TableHead>
          <TableHead className="w-32">When</TableHead>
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
                {r.url && (
                  <a href={r.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground">
                    <ExternalLink className="h-3 w-3" /> {r.url}
                  </a>
                )}
                {!r.url && <Badge variant="secondary" className="text-[10px] py-0">—</Badge>}
              </TableCell>
              <TableCell className="text-xs text-muted-foreground">
                {new Date(r.created_at).toLocaleString()}
              </TableCell>
            </TableRow>
          )
        })}
      </TableBody>
    </Table>
  )
}
