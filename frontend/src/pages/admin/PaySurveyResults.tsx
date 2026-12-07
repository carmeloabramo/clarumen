import { useEffect, useState } from 'react'
import { api } from '../../api'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatDate } from '@/lib/formatDate'

type Response = {
  id: string
  answer: 'yes' | 'maybe' | 'no'
  trigger_kind: string | null
  price_eur_month: number | null
  comment: string | null
  wants_job_matches: 'yes' | 'maybe' | 'no' | null
  account_email: string | null
  created_at: string
}

type Summary = {
  yes: number
  maybe: number
  no: number
  job_matches: { yes: number; maybe: number; no: number }
  median_price_eur_month: number | null
  responses: Response[]
}

const TRIGGER_LABEL: Record<string, string> = {
  jobs: 'Jobs',
  apps: 'Applications',
  coach_sessions: 'Coach',
  cv_uploads: 'CV import',
  coach_turns: 'Coach messages',
  mock_interviews: 'Mock interview',
}

/** "Would you pay?" answers from the beta (migration 0209), on top of Feedback. */
export default function PaySurveyResults() {
  const [data, setData] = useState<Summary | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    api.get<Summary>('/admin/pay-survey').then(setData).catch(() => setFailed(true))
  }, [])

  if (failed) return null
  if (!data) return <Skeleton className="h-24 w-full" />

  const total = data.yes + data.maybe + data.no
  const pct = (n: number) => (total ? `${Math.round((n / total) * 100)}%` : '—')

  return (
    <section className="space-y-3">
      <h2 className="text-sm font-semibold text-foreground">Would they pay?</h2>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          { label: 'Yes', value: data.yes },
          { label: 'Maybe', value: data.maybe },
          { label: 'No', value: data.no },
        ].map((s) => (
          <div key={s.label} className="rounded-md border border-border p-3">
            <div className="text-xs text-muted-foreground">{s.label}</div>
            <div className="text-lg font-semibold tabular-nums text-foreground">
              {s.value} <span className="text-xs font-normal text-muted-foreground">{pct(s.value)}</span>
            </div>
          </div>
        ))}
        <div className="rounded-md border border-border p-3">
          <div className="text-xs text-muted-foreground">Median fair price</div>
          <div className="text-lg font-semibold tabular-nums text-foreground">
            {data.median_price_eur_month === null ? '—' : `€${data.median_price_eur_month}/mo`}
          </div>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">
        Want matched jobs? Yes {data.job_matches.yes} · Maybe {data.job_matches.maybe} · No{' '}
        {data.job_matches.no}
      </p>
      {total === 0 ? (
        <p className="text-sm text-muted-foreground">
          No answers yet. Free users are asked when they use up an allowance.
        </p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Answer</TableHead>
                <TableHead>€/month</TableHead>
                <TableHead>Ran out of</TableHead>
                <TableHead>Wants jobs</TableHead>
                <TableHead>Comment</TableHead>
                <TableHead>Who</TableHead>
                <TableHead>When</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.responses.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="text-sm capitalize">{r.answer}</TableCell>
                  <TableCell className="text-sm tabular-nums">{r.price_eur_month ?? '—'}</TableCell>
                  <TableCell className="text-xs text-muted-foreground">
                    {r.trigger_kind ? TRIGGER_LABEL[r.trigger_kind] ?? r.trigger_kind : '—'}
                  </TableCell>
                  <TableCell className="text-xs capitalize text-muted-foreground">
                    {r.wants_job_matches ?? '—'}
                  </TableCell>
                  <TableCell className="text-sm whitespace-pre-wrap break-words max-w-md">
                    {r.comment ?? ''}
                  </TableCell>
                  <TableCell className="text-xs">{r.account_email ?? 'deleted'}</TableCell>
                  <TableCell className="text-xs text-muted-foreground tabular-nums">
                    {formatDate(r.created_at)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </section>
  )
}
