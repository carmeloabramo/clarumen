import { useCallback, useEffect, useMemo, useState } from 'react'
import { FileText } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { practiceApi } from '@/api'
import type { JobStatus, SharedJob, SharedJobDetail } from '@/types'
import { hasDocuments, isNotShared, sortSharedJobs } from '@/lib/practice'
import { fmtDate } from '@/lib/dates'
import MarkdownView from '@/components/MarkdownView'
import CvPreview from '@/components/CvPreview'
import { OutcomeLabel } from '@/components/jobs/OutcomeChips'
import { EmptyState } from '@/components/app/EmptyState'
import { Skeleton } from '@/components/ui/skeleton'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  ResponsiveDialog,
  ResponsiveDialogContent,
  ResponsiveDialogDescription,
  ResponsiveDialogHeader,
  ResponsiveDialogTitle,
} from '@/components/ui/responsive-dialog'
import { MutedLine } from './ClientSectionState'

const STATUS_KEYS = {
  to_assess: 'jobs.board.statuses.to_assess',
  applied: 'jobs.board.statuses.applied',
  interview: 'jobs.board.statuses.interview',
  offer: 'jobs.board.statuses.offer',
  rejected: 'jobs.board.statuses.rejected',
} as const satisfies Record<JobStatus, string>

const CHIP = 'inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap'

function JobRow({ job, lang, onOpen }: { job: SharedJob; lang: string; onOpen: (j: SharedJob) => void }) {
  const { t } = useTranslation()
  const body = (
    <div className="min-w-0 space-y-1.5">
      <div className="min-w-0">
        <p className="break-words text-sm font-medium text-foreground">{job.title}</p>
        <p className="break-words text-xs text-muted-foreground">
          {job.company}
          {job.location ? ` · ${job.location}` : ''}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className={`${CHIP} bg-accent text-accent-foreground`}>{t(STATUS_KEYS[job.status])}</span>
        {job.fit_score !== null && (
          <span className={`${CHIP} bg-secondary text-secondary-foreground`}>
            {t('jobs.board.fitBadge', { score: job.fit_score })}
          </span>
        )}
        {job.outcome_reason && <OutcomeLabel reason={job.outcome_reason} driver={job.pass_driver} />}
        {job.applied_at && (
          <span className="text-xs text-faint">{t('practice.client.search.appliedOn', { date: fmtDate(job.applied_at, lang) })}</span>
        )}
      </div>
      {hasDocuments(job) && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-primary">
          <FileText className="h-3.5 w-3.5" aria-hidden />
          {job.has_tailored_cv && <span>{t('practice.client.search.hasCv')}</span>}
          {job.has_tailored_cv && job.has_cover_letter && <span aria-hidden>·</span>}
          {job.has_cover_letter && <span>{t('practice.client.search.hasCover')}</span>}
        </div>
      )}
    </div>
  )

  if (!hasDocuments(job)) {
    return <li className="rounded-lg border border-hairline bg-card p-3 md:p-4">{body}</li>
  }
  return (
    <li>
      <button
        type="button"
        onClick={() => onOpen(job)}
        title={t('practice.client.search.viewDocs', { title: job.title, company: job.company })}
        className="w-full rounded-lg border border-hairline bg-card p-3 text-left transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 md:p-4"
      >
        {body}
      </button>
    </li>
  )
}

export function ClientSearchView({
  clientId,
  jobs,
  onGone,
}: {
  clientId: string
  jobs: SharedJob[]
  onGone: () => void
}) {
  const { t, i18n } = useTranslation()
  const sorted = useMemo(() => sortSharedJobs(jobs), [jobs])
  const [selected, setSelected] = useState<SharedJob | null>(null)
  const close = useCallback(() => setSelected(null), [])

  if (jobs.length === 0) {
    return (
      <div className="py-4">
        <EmptyState title={t('practice.client.search.empty')} />
      </div>
    )
  }
  return (
    <div className="space-y-3 py-4">
      <h2 className="sr-only">{t('practice.client.search.title')}</h2>
      <ul className="space-y-2">
        {sorted.map((j) => (
          <JobRow key={j.id} job={j} lang={i18n.language} onOpen={setSelected} />
        ))}
      </ul>
      {selected && (
        <JobDocsDialog
          key={selected.id}
          clientId={clientId}
          job={selected}
          onClose={close}
          onGone={onGone}
        />
      )}
    </div>
  )
}

type DocState =
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'ok'; data: SharedJobDetail }

function JobDocsDialog({
  clientId,
  job,
  onClose,
  onGone,
}: {
  clientId: string
  job: SharedJob
  onClose: () => void
  onGone: () => void
}) {
  const { t } = useTranslation()
  const [state, setState] = useState<DocState>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let ignore = false
    practiceApi
      .job(clientId, job.id)
      .then((data) => { if (!ignore) setState({ status: 'ok', data }) })
      .catch((e) => {
        if (ignore) return
        if (isNotShared(e)) {
          onClose()
          onGone()
        } else setState({ status: 'error' })
      })
    return () => { ignore = true }
  }, [clientId, job.id, attempt, onClose, onGone])

  const retry = () => {
    setState({ status: 'loading' })
    setAttempt((n) => n + 1)
  }

  const cv = state.status === 'ok' ? state.data.tailored_cv_md : ''
  const letter = state.status === 'ok' ? state.data.cover_letter_md : ''
  const tabs = [
    job.has_tailored_cv && { id: 'cv', label: t('practice.client.search.cv') },
    job.has_cover_letter && { id: 'cover', label: t('practice.client.search.cover') },
  ].filter((x): x is { id: string; label: string } => Boolean(x))

  return (
    <ResponsiveDialog open onOpenChange={(o) => !o && onClose()}>
      <ResponsiveDialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-3xl">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle className="break-words pr-6">
            {t('practice.client.search.docsTitle', { title: job.title, company: job.company })}
          </ResponsiveDialogTitle>
          <ResponsiveDialogDescription>{t('practice.client.search.docsDescription')}</ResponsiveDialogDescription>
        </ResponsiveDialogHeader>

        {state.status === 'loading' && (
          <div className="space-y-3" aria-hidden>
            <Skeleton className="h-8 w-1/2" />
            <Skeleton className="h-48 w-full" />
          </div>
        )}
        {state.status === 'error' && (
          <div className="space-y-3">
            <p className="text-sm text-destructive" role="alert">{t('practice.client.search.docsFailed')}</p>
            <Button variant="outline" size="sm" onClick={retry}>{t('common.tryAgain')}</Button>
          </div>
        )}
        {state.status === 'ok' && tabs.length > 0 && (
          <Tabs defaultValue={tabs[0].id}>
            <TabsList aria-label={t('practice.client.search.tabsLabel')}>
              {tabs.map((tab) => (
                <TabsTrigger key={tab.id} value={tab.id}>{tab.label}</TabsTrigger>
              ))}
            </TabsList>
            {job.has_tailored_cv && (
              <TabsContent value="cv" className="pt-3">
                {cv.trim() ? <CvPreview value={cv} className="px-5 py-6 sm:px-10 sm:py-10" /> : <MutedLine>{t('practice.client.search.noDoc')}</MutedLine>}
              </TabsContent>
            )}
            {job.has_cover_letter && (
              <TabsContent value="cover" className="pt-3">
                {letter.trim() ? <MarkdownView value={letter} /> : <MutedLine>{t('practice.client.search.noDoc')}</MutedLine>}
              </TabsContent>
            )}
          </Tabs>
        )}
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}
