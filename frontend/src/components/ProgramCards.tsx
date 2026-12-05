import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Compass, Handshake, Lock, Scale, Sprout, type LucideIcon } from 'lucide-react'
import { api } from '../api'
import type { Job } from '../types'
import type { Role } from './RoleEditModal'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

/**
 * The four situational coaching programs as a state-aware card grid.
 *
 * Lifted out of `pages/ProgramsView.tsx` on 2026-09-06 (plan Step 0a) so the
 * same cards can sit on the Coach page — the place a user actually looks
 * for "what can the coach help me with" — while `/programs` keeps its
 * standing index page. Readiness rules deliberately mirror each
 * destination's own gate so a card never claims "ready" where the target
 * would bounce:
 * - decide-offer: >=2 offer-status jobs (OfferDecisionView requires 2)
 * - negotiate:    >=1 offer-status job (the >=2 case shows P0's picker)
 * - grow-here:    a role with end_date === null (PromotionCoachView's gate)
 * - role-fit:     a succeeded assessment; entry is the job's fit report,
 *                 whose "Discuss with coach" button pre-seeds the session
 *                 (direct /role-fit visits without state hit the guard).
 */

export type ProgramKey = 'decideOffer' | 'growHere' | 'negotiate' | 'roleFit'

/** Typed-t literal maps — reuses the Help copy that already exists in
 * all four locales (no duplication). */
const PROGRAM_STRINGS = {
  decideOffer: {
    title: 'help.sections.decideOffer.title',
    body: 'help.sections.decideOffer.body',
    unlock: 'programs.unlock.decideOffer',
  },
  growHere: {
    title: 'help.sections.growHere.title',
    body: 'help.sections.growHere.body',
    unlock: 'programs.unlock.growHere',
  },
  negotiate: {
    title: 'help.sections.negotiate.title',
    body: 'help.sections.negotiate.body',
    unlock: 'programs.unlock.negotiate',
  },
  roleFit: {
    title: 'help.sections.roleFit.title',
    body: 'help.sections.roleFit.body',
    unlock: 'programs.unlock.roleFit',
  },
} as const

const PROGRAM_ICONS: Record<ProgramKey, LucideIcon> = {
  decideOffer: Scale,
  growHere: Sprout,
  negotiate: Handshake,
  roleFit: Compass,
}

export type ProgramState = {
  key: ProgramKey
  ready: boolean
  /** Where the ready CTA goes. */
  href: string
  /** Where the locked line links (the prerequisite surface). */
  unlockHref: string
  /** roleFit's CTA opens a fit report, not the program route — its
   * label differs. */
  ctaKey: 'programs.open' | 'programs.openFitReport'
}

export function buildPrograms(jobs: Job[], roles: Role[]): ProgramState[] {
  const offers = jobs.filter((j) => j.status === 'offer')
  const hasCurrentRole = roles.some((r) => r.end_date === null && r.start_date !== null)
  // Most recently assessed job — the canonical role-fit entry point.
  const latestAssessed = jobs
    .filter((j) => j.assessment_status === 'succeeded')
    .sort((a, b) => ((a.assessment_at ?? '') < (b.assessment_at ?? '') ? 1 : -1))[0]

  return [
    {
      key: 'decideOffer',
      ready: offers.length >= 2,
      href: '/decide-offer',
      unlockHref: '/board',
      ctaKey: 'programs.open',
    },
    {
      key: 'growHere',
      ready: hasCurrentRole,
      href: '/grow-here',
      unlockHref: '/career-base',
      ctaKey: 'programs.open',
    },
    {
      key: 'negotiate',
      ready: offers.length >= 1,
      href: '/negotiate-salary',
      unlockHref: '/board',
      ctaKey: 'programs.open',
    },
    {
      key: 'roleFit',
      ready: latestAssessed !== undefined,
      href: latestAssessed ? `/jobs/${latestAssessed.id}?tab=assessment` : '/board',
      unlockHref: '/board',
      ctaKey: 'programs.openFitReport',
    },
  ]
}

/** The two reads every program gate depends on. `null` until both land;
 * `loadFailed` flips when either fails so callers can offer a retry. */
export function useProgramsData() {
  const [jobs, setJobs] = useState<Job[] | null>(null)
  const [roles, setRoles] = useState<Role[] | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)

  const refetch = useCallback(() => {
    setLoadFailed(false)
    api.get<Job[]>('/jobs').then(setJobs).catch(() => setLoadFailed(true))
    api.get<Role[]>('/career-base/roles').then(setRoles).catch(() => setLoadFailed(true))
  }, [])

  useEffect(() => {
    refetch()
  }, [refetch])

  return { jobs, roles, loadFailed, refetch }
}

export function ProgramCardsSkeleton({ compact = false }: { compact?: boolean }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {[1, 2, 3, 4].map((i) => (
        <Skeleton key={i} className={compact ? 'h-28' : 'h-40'} />
      ))}
    </div>
  )
}

export function ProgramCards({
  programs,
  compact = false,
}: {
  programs: ProgramState[]
  /** Tighter padding for the Coach page mount; same content and gates. */
  compact?: boolean
}) {
  const { t } = useTranslation()
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {programs.map((p) => {
        const Icon = PROGRAM_ICONS[p.key]
        const strings = PROGRAM_STRINGS[p.key]
        return (
          <Card key={p.key} className="border-hairline shadow-xs flex flex-col">
            <CardContent className={cn('flex flex-col gap-3 flex-1', compact ? 'p-4' : 'p-5')}>
              <div className="flex items-start gap-3">
                <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-primary/8 text-primary">
                  <Icon className="h-4 w-4" />
                </span>
                <div className="min-w-0">
                  <p className="text-sm font-medium text-foreground flex items-center gap-2">
                    {t(strings.title)}
                    {p.ready && (
                      <Badge variant="secondary" className="font-normal">
                        {t('programs.ready')}
                      </Badge>
                    )}
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                    {t(strings.body)}
                  </p>
                </div>
              </div>
              <div className="mt-auto pt-1">
                {p.ready ? (
                  <Button asChild size="sm">
                    <Link to={p.href}>{t(p.ctaKey)}</Link>
                  </Button>
                ) : (
                  <Link
                    to={p.unlockHref}
                    className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-primary transition-colors"
                  >
                    <Lock className="h-3 w-3 shrink-0" aria-hidden />
                    {t(strings.unlock)}
                  </Link>
                )}
              </div>
            </CardContent>
          </Card>
        )
      })}
    </div>
  )
}

/**
 * Self-fetching section for the Coach page: heading, "see all" link, cards.
 * On a load failure it renders nothing — the link to /programs is still
 * there in the heading row, and that page owns the retry affordance.
 */
export function ProgramCardsSection({ className }: { className?: string }) {
  const { t } = useTranslation()
  const { jobs, roles, loadFailed } = useProgramsData()
  if (loadFailed) return null
  return (
    <section className={className} aria-labelledby="coach-programs-heading">
      <div className="mb-3 flex items-baseline justify-between gap-4">
        <h2 id="coach-programs-heading" className="text-sm font-semibold text-foreground">
          {t('careerCoach.programs.heading')}
        </h2>
        <Link
          to="/programs"
          className="text-[13px] text-muted-foreground underline underline-offset-2 decoration-muted-foreground/40 hover:text-primary hover:decoration-primary transition-colors"
        >
          {t('programs.fromCoach')} <span aria-hidden>→</span>
        </Link>
      </div>
      {jobs === null || roles === null ? (
        <ProgramCardsSkeleton compact />
      ) : (
        <ProgramCards programs={buildPrograms(jobs, roles)} compact />
      )}
    </section>
  )
}
