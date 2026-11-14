import { Loader2, Lock } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { BriefJob, BriefStage, ClientBrief as Brief, JobStatus } from '@/types'
import { moreCount, normalizeStage } from '@/lib/practice'
import { fmtDate } from '@/lib/dates'
import { OUTCOME_REASON_KEYS } from '@/components/jobs/OutcomeChips'
import { SectionCard } from '@/components/app/SectionCard'
import { Button } from '@/components/ui/button'

const STAGE_KEY = {
  search: 'practice.client.brief.stage.search',
  strategy: 'practice.client.brief.stage.strategy',
  profile: 'practice.client.brief.stage.profile',
  starting: 'practice.client.brief.stage.starting',
  unknown: 'practice.client.brief.stage.unknown',
} as const satisfies Record<BriefStage, string>

const STATUS_KEYS = {
  to_assess: 'jobs.board.statuses.to_assess',
  applied: 'jobs.board.statuses.applied',
  interview: 'jobs.board.statuses.interview',
  offer: 'jobs.board.statuses.offer',
  rejected: 'jobs.board.statuses.rejected',
} as const satisfies Record<JobStatus, string>

const STATUS_ORDER: readonly JobStatus[] = ['to_assess', 'applied', 'interview', 'offer', 'rejected']

type Props = {
  brief: Brief
  /** First name, or the translated "Your client". */
  name: string
  reviewing: boolean
  onReview: () => void
}

/** "Before the session": where the client is and what moved since the coach
 * last marked them reviewed. Always visible, read-only. When `since` is null
 * nothing is flagged as new (it all is) — said once, no per-item badges. */
export function ClientBrief({ brief, name, reviewing, onReview }: Props) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const flagNew = brief.since !== null

  return (
    <section aria-labelledby="client-brief-title" className="mb-8 space-y-4">
      <div className="space-y-3">
        <h2 id="client-brief-title" className="t-section text-foreground">
          {t('practice.client.brief.title')}
        </h2>
        <p className="text-sm text-foreground">{t(STAGE_KEY[normalizeStage(brief.stage)])}</p>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-medium text-foreground">
              {brief.since
                ? t('practice.client.brief.since', { date: fmtDate(brief.since, lang) })
                : t('practice.client.brief.sinceNever')}
            </p>
            <p className="text-xs text-muted-foreground">{t('practice.client.brief.reviewHint')}</p>
          </div>
          <Button variant="outline" size="sm" className="shrink-0 self-start" onClick={onReview} disabled={reviewing}>
            {reviewing && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden />}
            {t('practice.client.brief.markReviewed')}
          </Button>
        </div>
      </div>

      <ActionsStrip brief={brief} flagNew={flagNew} />

      <div className="grid gap-3 md:grid-cols-3">
        <ProfileCard brief={brief} name={name} flagNew={flagNew} lang={lang} />
        <StrategyCard brief={brief} name={name} flagNew={flagNew} lang={lang} />
        <SearchCard brief={brief} name={name} flagNew={flagNew} />
      </div>
    </section>
  )
}

function TitleList({ label, titles, total }: { label: string; titles: string[]; total: number }) {
  const { t } = useTranslation()
  if (titles.length === 0) return null
  const more = moreCount(titles.length, total)
  return (
    <div className="min-w-0 space-y-1">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <ul className="space-y-0.5 text-sm text-foreground">
        {titles.map((title, i) => (
          <li key={`${i}-${title}`} className="break-words">{title}</li>
        ))}
      </ul>
      {more > 0 && <p className="text-xs text-muted-foreground">{t('practice.client.brief.more', { count: more })}</p>}
    </div>
  )
}

/** The coach's own next steps, summarised. Not scope-gated: always shown. */
function ActionsStrip({ brief, flagNew }: { brief: Brief; flagNew: boolean }) {
  const { t } = useTranslation()
  const a = brief.actions
  const none = a.open === 0 && a.done_since_count === 0 && a.dropped_since_count === 0
  const showDone = flagNew && a.done_since.length > 0
  const showDropped = flagNew && a.dropped_since.length > 0
  return (
    <SectionCard padding="sm" className="min-w-0 space-y-3">
      <h3 className="text-sm font-medium text-foreground">{t('practice.client.brief.actions.title')}</h3>
      {none ? (
        <p className="text-sm text-muted-foreground">{t('practice.client.brief.actions.none')}</p>
      ) : (
        <>
          <ul className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
            <li className="flex items-baseline gap-1.5">
              <span className="font-medium text-foreground">{a.open}</span>
              <span className="text-xs text-muted-foreground">{t('practice.client.brief.actions.open', { count: a.open })}</span>
            </li>
            {a.overdue > 0 && (
              <li className="flex items-baseline gap-1.5">
                <span className="font-medium text-attention">{a.overdue}</span>
                <span className="text-xs text-muted-foreground">{t('practice.client.brief.actions.overdue', { count: a.overdue })}</span>
              </li>
            )}
          </ul>
          {(showDone || showDropped) && (
            <div className="grid gap-3 sm:grid-cols-2">
              {showDone && (
                <TitleList label={t('practice.client.brief.actions.doneSince')} titles={a.done_since} total={a.done_since_count} />
              )}
              {showDropped && (
                <TitleList label={t('practice.client.brief.actions.droppedSince')} titles={a.dropped_since} total={a.dropped_since_count} />
              )}
            </div>
          )}
        </>
      )}
    </SectionCard>
  )
}

type CardProps = { brief: Brief; name: string; flagNew: boolean; lang?: string }

function UpdatedBadge() {
  const { t } = useTranslation()
  return (
    <span className="ml-2 inline-flex items-center rounded-full bg-attention-tint px-2 py-0.5 text-xs font-medium text-attention">
      {t('practice.client.brief.updated')}
    </span>
  )
}

function CardShell({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <SectionCard padding="sm" className="min-w-0 space-y-3">
      <h3 className="text-sm font-medium text-foreground">{title}</h3>
      {children}
    </SectionCard>
  )
}

function NotSharedCard({ title, name }: { title: string; name: string }) {
  const { t } = useTranslation()
  return (
    <SectionCard padding="sm" className="min-w-0 space-y-2 bg-muted/40">
      <h3 className="flex items-center gap-1.5 text-sm font-medium text-muted-foreground">
        <Lock className="h-3.5 w-3.5" aria-hidden />
        {title}
      </h3>
      <p className="text-xs text-muted-foreground">{t('practice.client.brief.notShared', { name })}</p>
    </SectionCard>
  )
}

function Fact({ label, value, changed }: { label: string; value: React.ReactNode; changed?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3 text-sm">
      <dt className="min-w-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-right text-foreground">
        {value}
        {changed && <UpdatedBadge />}
      </dd>
    </div>
  )
}

function JobTitles({ label, jobs, total }: { label: string; jobs: BriefJob[]; total?: number }) {
  const { t } = useTranslation()
  if (jobs.length === 0) return null
  const more = moreCount(jobs.length, total ?? jobs.length)
  return (
    <div className="space-y-1">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <ul className="space-y-0.5 text-sm text-foreground">
        {jobs.map((j) => (
          <li key={j.id} className="break-words">
            {j.title}
            <span className="text-muted-foreground"> · {j.company}</span>
            {j.outcome_reason && j.outcome_reason in OUTCOME_REASON_KEYS && (
              <span className="text-faint"> · {t(OUTCOME_REASON_KEYS[j.outcome_reason])}</span>
            )}
          </li>
        ))}
      </ul>
      {more > 0 && <p className="text-xs text-muted-foreground">{t('practice.client.brief.more', { count: more })}</p>}
    </div>
  )
}

function ProfileCard({ brief, name, flagNew, lang }: CardProps) {
  const { t } = useTranslation()
  const title = t('practice.scopes.profile')
  const p = brief.profile
  if (!p) return <NotSharedCard title={title} name={name} />
  const more = moreCount(p.new_achievements.length, p.new_achievements_count)
  return (
    <CardShell title={title}>
      <dl className="space-y-1.5">
        <Fact
          label={t('practice.client.brief.profile.careerBase')}
          value={
            p.has_career_base
              ? p.career_base_updated_at
                ? t('practice.client.brief.profile.updatedOn', { date: fmtDate(p.career_base_updated_at, lang) })
                : '✓'
              : t('practice.client.brief.profile.noCareerBase')
          }
          changed={flagNew && p.career_base_changed}
        />
        <Fact label={t('practice.client.brief.profile.roles')} value={p.roles} />
        <Fact label={t('practice.client.brief.profile.achievements')} value={p.achievements} />
      </dl>
      {flagNew && p.new_achievements.length > 0 && (
        <div className="space-y-1">
          <p className="text-xs font-medium text-muted-foreground">{t('practice.client.brief.profile.newAchievements')}</p>
          <ul className="space-y-0.5 text-sm text-foreground">
            {p.new_achievements.map((a, i) => (
              <li key={`${i}-${a}`} className="break-words">{a}</li>
            ))}
          </ul>
          {more > 0 && <p className="text-xs text-muted-foreground">{t('practice.client.brief.more', { count: more })}</p>}
        </div>
      )}
      {p.achievements_without_metric > 0 && (
        <p className="rounded-md bg-attention-tint px-3 py-2 text-xs text-attention">
          {t('practice.client.brief.noMetric', { count: p.achievements_without_metric })}
        </p>
      )}
    </CardShell>
  )
}

function StrategyCard({ brief, name, flagNew, lang }: CardProps) {
  const { t } = useTranslation()
  const title = t('practice.scopes.strategy')
  const s = brief.strategy
  if (!s) return <NotSharedCard title={title} name={name} />
  const doc = (has: boolean, at: string | null, key: 'composedOn' | 'updatedOn') =>
    has
      ? at
        ? t(key === 'composedOn' ? 'practice.client.brief.strategy.composedOn' : 'practice.client.brief.profile.updatedOn', {
            date: fmtDate(at, lang),
          })
        : '✓'
      : t('practice.client.brief.strategy.notWritten')
  return (
    <CardShell title={title}>
      <dl className="space-y-1.5">
        <Fact
          label={t('practice.client.brief.strategy.positioning')}
          value={doc(s.has_positioning, s.positioning_updated_at, 'updatedOn')}
          changed={flagNew && s.positioning_changed}
        />
        <Fact
          label={t('practice.client.brief.strategy.careerBrief')}
          value={doc(s.has_career_brief, s.career_brief_composed_at, 'composedOn')}
          changed={flagNew && s.career_brief_changed}
        />
      </dl>
      <div className="space-y-1">
        <p className="text-xs font-medium text-muted-foreground">{t('practice.client.brief.strategy.masterCvs')}</p>
        {s.master_cvs.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t('practice.client.brief.strategy.noCvs')}</p>
        ) : (
          <ul className="space-y-0.5 text-sm text-foreground">
            {s.master_cvs.map((cv) => (
              <li key={cv.variant} className="break-words">
                {cv.title || cv.variant}
                {flagNew && cv.changed && <UpdatedBadge />}
              </li>
            ))}
          </ul>
        )}
      </div>
    </CardShell>
  )
}

function SearchCard({ brief, name, flagNew }: Omit<CardProps, 'lang'>) {
  const { t } = useTranslation()
  const title = t('practice.scopes.search')
  const s = brief.search
  if (!s) return <NotSharedCard title={title} name={name} />
  if (s.total === 0) {
    return (
      <CardShell title={title}>
        <p className="text-sm text-muted-foreground">{t('practice.client.brief.search.noApplications')}</p>
      </CardShell>
    )
  }
  return (
    <CardShell title={title}>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {STATUS_ORDER.map((st) => (
          <li key={st} className="flex items-baseline gap-1.5">
            <span className="font-medium text-foreground">{s.by_status[st] ?? 0}</span>
            <span className="text-xs text-muted-foreground">{t(STATUS_KEYS[st])}</span>
          </li>
        ))}
      </ul>
      <JobTitles label={t('practice.client.brief.search.inInterview')} jobs={s.in_interview} />
      <JobTitles label={t('practice.client.brief.search.openOffers')} jobs={s.open_offers} />
      {flagNew && (
        <>
          <JobTitles
            label={t('practice.client.brief.search.appliedSince')}
            jobs={s.applied_since}
            total={s.applied_since_count}
          />
          <JobTitles
            label={t('practice.client.brief.search.outcomesSince')}
            jobs={s.outcomes_since}
            total={s.outcomes_since_count}
          />
        </>
      )}
    </CardShell>
  )
}
