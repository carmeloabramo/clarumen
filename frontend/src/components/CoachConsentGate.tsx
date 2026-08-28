import { useState } from 'react'
import { Outlet } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Loader2, ShieldCheck } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { api } from '../api'
import { invalidateAccount, useAccount } from '../hooks/useAccount'

/**
 * Route-level GDPR Art. 9(2)(a) consent gate for every coach surface
 * (migration 0200, docs/18-dpia-draft.md risks 2b + 2c).
 *
 * Why a route wrapper rather than a check inside each coach page: there are
 * five coach entry points (/coach, /coach/sessions/:id, /grow-here,
 * /negotiate-salary, /decide-offer) and adding a sixth must not be able to
 * quietly skip the gate. Wrapping the routes makes the gate the default and
 * omission the deliberate act.
 *
 * The backend gates independently (`_require_coach_consent` in api/coach.py)
 * — this is the surface that explains *why* rather than returning a 403. Both
 * layers are intentional: this one can be bypassed by anyone calling the API
 * directly, and that one cannot.
 *
 * What refusing costs the user is deliberately bounded: the coach, and only
 * the coach. Career Base, master CVs, job-fit, achievements, documents and
 * psychometrics all keep working. That bound is what the free-consent
 * argument rests on (EDPB Guidelines 05/2020 paras 46-49), so it is a legal
 * position expressed as a routing decision — do not widen this wrapper to
 * non-coach routes.
 */
export default function CoachConsentGate() {
  const { t } = useTranslation()
  const { account, loading } = useAccount()
  const [granting, setGranting] = useState(false)

  const grant = async () => {
    setGranting(true)
    try {
      await api.post('/accounts/me/coach-consent')
      // Drop the module-scoped cache rather than patching it: the next read
      // refetches and every other consumer sees the new value. Patching would
      // leave any component that already read `account` holding a stale false.
      invalidateAccount()
      toast.success(t('coachConsent.granted'))
      window.location.reload()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
      setGranting(false)
    }
  }

  if (loading) {
    return (
      <div className="mx-auto max-w-2xl space-y-4 py-10">
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-10 w-40" />
      </div>
    )
  }

  // Fail open on an unreadable account rather than locking the coach behind a
  // network error: the backend gate still refuses without consent, so the
  // worst case here is a 403 the user can act on, not a false accusation that
  // they never consented.
  if (account && !account.coach_consent) {
    return (
      <div className="mx-auto max-w-2xl py-10">
        <div className="mb-4 flex items-center gap-2 text-primary">
          <ShieldCheck className="h-5 w-5" aria-hidden />
          <h1 className="t-section text-foreground">{t('coachConsent.heading')}</h1>
        </div>
        <div className="space-y-3 text-sm leading-relaxed text-muted-foreground">
          <p>{t('coachConsent.what')}</p>
          <p>{t('coachConsent.safety')}</p>
          <p>{t('coachConsent.stored')}</p>
          <p className="text-foreground">{t('coachConsent.optional')}</p>
        </div>
        <div className="mt-6 flex flex-wrap items-center gap-3">
          <Button onClick={grant} disabled={granting}>
            {granting && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {t('coachConsent.cta')}
          </Button>
          <span className="text-xs text-muted-foreground">{t('coachConsent.withdrawHint')}</span>
        </div>
      </div>
    )
  }

  return <Outlet />
}
