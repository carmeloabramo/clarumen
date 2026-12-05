import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Check, Circle, ArrowRight } from 'lucide-react'
import type { Account } from '../../types'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { isFlagSet, setLocalFlag } from '@/lib/localFlags'

/**
 * Resumable, intent-aware "getting started" checklist on /home.
 *
 * Chosen over a first-login popup tour: the evidence is against auto modal
 * tours (skipped/forgotten, no task-performance gain), while a resumable
 * checklist gives the multi-session spine the adaptive next-action card
 * lacks — and it visualizes the "value compounds as memory grows" story.
 * See the 2026-06-13 ADR in docs/13-decisions.md.
 *
 * It is an inline card, not an overlay — so it carries none of the focus-trap
 * / re-anchor accessibility burden a coachmark tour would. Each step's
 * "done" is DERIVED from real data already on /home (no separate mark-done,
 * can't drift), so the checklist tracks actual progress across sessions.
 */

const CHECKLIST_KEY = 'clarumen_onboarding_checklist_dismissed'

/** The slice of HomeSummary this component reads. Declared structurally so
 * Home can pass its full summary without this file importing the page (no
 * circular dependency). */
export type ChecklistSummary = {
  career_base_filled: boolean
  coach_sessions_count: number
  strategy_counts: { cvs: number; positioning: number }
  jobs_by_tier: { a: number; b: number; c: number }
}

/** Explicit literal union so the typed `t()` accepts a dynamically-selected
 * key (the codebase pattern — cf. `greetingKey()` in Home.tsx). */
type StepLabelKey =
  | 'homeChecklist.steps.accountCreated'
  | 'homeChecklist.steps.choosePath'
  | 'homeChecklist.steps.searcher.session'
  | 'homeChecklist.steps.searcher.careerBase'
  | 'homeChecklist.steps.searcher.direction'
  | 'homeChecklist.steps.searcher.target'
  | 'homeChecklist.steps.optimizer.careerBase'
  | 'homeChecklist.steps.optimizer.tailor'
  | 'homeChecklist.steps.optimizer.target'
  | 'homeChecklist.steps.optimizer.coach'

export type ChecklistStep = {
  id: string
  labelKey: StepLabelKey
  href: string
  done: boolean
}

/** Step list, ordered by what matters first to each new-user type. Step 0
 * ("Account created") is always done so progress opens at 1/5, never 0% —
 * the one well-evidenced onboarding trick. An unset intent_path gets a
 * two-item "choose your starting path" list pointing at /onboarding. */
export function buildOnboardingSteps(
  account: Account,
  summary: ChecklistSummary,
): ChecklistStep[] {
  const jobsTotal =
    summary.jobs_by_tier.a + summary.jobs_by_tier.b + summary.jobs_by_tier.c
  const accountCreated: ChecklistStep = {
    id: 'accountCreated',
    labelKey: 'homeChecklist.steps.accountCreated',
    href: '/home',
    done: true,
  }

  // Un-onboarded account (magic link opened >15 min after signup skips the
  // is_new_account routing in VerifyMagicLink, and legacy accounts predate
  // onboarding entirely). Invite them into /onboarding as the one open step —
  // deliberately NOT a forced redirect, which Phase 1.8 removed for legacy
  // accounts (see the comment in VerifyMagicLink.tsx). Once intent_path is
  // set, the full intent-aware list below takes over.
  if (account.intent_path === '') {
    // An account with real activity has clearly moved past onboarding (legacy
    // accounts predate intent_path), so don't nag it to "choose a path".
    const hasActivity =
      summary.coach_sessions_count >= 1 ||
      summary.career_base_filled ||
      summary.strategy_counts.cvs >= 1 ||
      summary.strategy_counts.positioning >= 1 ||
      jobsTotal >= 1
    return [
      accountCreated,
      {
        id: 'choosePath',
        labelKey: 'homeChecklist.steps.choosePath',
        href: '/onboarding',
        done: hasActivity,
      },
    ]
  }

  if (account.intent_path === 'searcher') {
    return [
      accountCreated,
      {
        id: 'session',
        labelKey: 'homeChecklist.steps.searcher.session',
        href: '/coach',
        done: summary.coach_sessions_count >= 1,
      },
      {
        id: 'careerBase',
        labelKey: 'homeChecklist.steps.searcher.careerBase',
        href: '/career-base',
        done: summary.career_base_filled,
      },
      {
        id: 'direction',
        labelKey: 'homeChecklist.steps.searcher.direction',
        href: '/strategy',
        done: summary.strategy_counts.positioning >= 1 || summary.strategy_counts.cvs >= 1,
      },
      {
        id: 'target',
        labelKey: 'homeChecklist.steps.searcher.target',
        href: '/board',
        done: jobsTotal >= 1,
      },
    ]
  }

  return [
    accountCreated,
    {
      id: 'careerBase',
      labelKey: 'homeChecklist.steps.optimizer.careerBase',
      href: '/career-base?tab=import',
      done: summary.career_base_filled,
    },
    {
      id: 'tailor',
      labelKey: 'homeChecklist.steps.optimizer.tailor',
      href: '/strategy',
      done: summary.strategy_counts.cvs >= 1,
    },
    {
      id: 'target',
      labelKey: 'homeChecklist.steps.optimizer.target',
      href: '/board',
      done: jobsTotal >= 1,
    },
    {
      id: 'coach',
      labelKey: 'homeChecklist.steps.optimizer.coach',
      href: '/coach',
      done: summary.coach_sessions_count >= 1,
    },
  ]
}

/** True when the checklist should render: onboarding done, not dismissed,
 * and at least one step still open. Exported so Home can suppress the
 * overlapping coach nudge while the checklist is showing. */
export function shouldShowChecklist(
  account: Account,
  summary: ChecklistSummary,
): boolean {
  // Previously this suppressed the checklist for intent_path === '' — which
  // hid the one affordance that could route an un-onboarded user into
  // /onboarding. buildOnboardingSteps now returns a "choose your path" list
  // for that state instead, so the checklist is the rescue path.
  if (isFlagSet(CHECKLIST_KEY)) return false
  return buildOnboardingSteps(account, summary).some((s) => !s.done)
}

type Props = {
  account: Account
  summary: ChecklistSummary
}

export default function OnboardingChecklist({ account, summary }: Props) {
  const { t } = useTranslation()
  const [dismissed, setDismissed] = useState(false)

  if (dismissed || !shouldShowChecklist(account, summary)) return null

  const steps = buildOnboardingSteps(account, summary)
  const total = steps.length
  const doneCount = steps.filter((s) => s.done).length
  const pct = Math.round((doneCount / total) * 100)

  const dismiss = () => {
    setLocalFlag(CHECKLIST_KEY)
    setDismissed(true)
  }

  return (
    <Card className="border-hairline shadow-xs">
      <CardContent className="p-5 space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[15px] font-medium text-foreground">
              {t('homeChecklist.title')}
            </p>
            <p className="mt-0.5 text-xs text-muted-foreground tabular-nums">
              {t('homeChecklist.progress', { done: doneCount, total })}
            </p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            onClick={dismiss}
            className="shrink-0 text-muted-foreground hover:text-foreground"
          >
            {t('homeChecklist.dismiss')}
          </Button>
        </div>

        <div
          role="progressbar"
          aria-valuenow={doneCount}
          aria-valuemin={0}
          aria-valuemax={total}
          aria-label={t('homeChecklist.title')}
          className="h-1.5 w-full overflow-hidden rounded-full bg-muted"
        >
          <div
            className="h-full rounded-full bg-primary transition-all"
            style={{ width: `${pct}%` }}
          />
        </div>

        <ul className="space-y-2">
          {steps.map((s) =>
            s.done ? (
              <li
                key={s.id}
                className="flex items-center gap-2 text-sm text-muted-foreground"
              >
                <Check className="h-4 w-4 shrink-0 text-primary" aria-hidden />
                <span className="sr-only">{t('homeChecklist.done')}: </span>
                <span className="line-through">{t(s.labelKey)}</span>
              </li>
            ) : (
              <li key={s.id}>
                <Link
                  to={s.href}
                  className="group flex items-center gap-2 text-sm text-foreground hover:text-primary"
                >
                  <Circle className="h-4 w-4 shrink-0 text-faint" aria-hidden />
                  <span>{t(s.labelKey)}</span>
                  <ArrowRight className="ml-auto h-3.5 w-3.5 opacity-0 transition-opacity group-hover:opacity-100" aria-hidden />
                </Link>
              </li>
            ),
          )}
        </ul>
      </CardContent>
    </Card>
  )
}
