import { useEffect, useState } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { api } from '@/api'
import { MarketingHeader } from '@/components/marketing/MarketingHeader'
import { MarketingFooter } from '@/components/marketing/MarketingFooter'
import { EYEBROW } from '@/components/marketing/bold'
import { Button } from '@/components/ui/button'

/** Public landing for the link in a coach's invitation email. No token: the
 * invitation is matched by email after sign-in. Signed-in visitors skip
 * straight to the "My coach" card in Settings. */
export default function CoachInvite() {
  const { t } = useTranslation()
  const [authed, setAuthed] = useState(false)

  useEffect(() => {
    const prev = document.title
    document.title = `${t('coachInvite.docTitle')} — Clarumen`
    return () => { document.title = prev }
  }, [t])

  // Non-blocking, like RedirectIfAuthenticated: anonymous visitors (the common
  // case) see the page immediately; a signed-in one is redirected on arrival.
  useEffect(() => {
    let ignore = false
    api.get('/auth/me').then(() => { if (!ignore) setAuthed(true) }).catch(() => undefined)
    return () => { ignore = true }
  }, [])

  if (authed) return <Navigate to="/settings#my-coach" replace />

  return (
    <div className="min-h-[100dvh] bg-background text-foreground antialiased">
      <MarketingHeader />
      <section className="pt-32 md:pt-40 pb-20 md:pb-28">
        <div className="mx-auto max-w-[640px] px-6 md:px-10 text-center">
          <p className={EYEBROW}>{t('coachInvite.eyebrow')}</p>
          <h1 className="mt-3 text-[32px] md:text-[44px] font-medium tracking-display leading-[1.1] text-foreground">
            {t('coachInvite.title')}
          </h1>
          <p className="mt-4 text-[15px] md:text-[16px] leading-relaxed text-foreground/80">
            {t('coachInvite.what')}
          </p>
          <p className="mt-3 text-[15px] md:text-[16px] leading-relaxed text-foreground/80">
            {t('coachInvite.control')}
          </p>
          <p className="mt-6 text-sm text-muted-foreground">{t('coachInvite.emailNote')}</p>
          <div className="mt-8 flex flex-col items-stretch justify-center gap-3 sm:flex-row sm:items-center">
            <Button asChild size="lg">
              <Link to="/signup">{t('coachInvite.createAccount')}</Link>
            </Button>
            <Button asChild size="lg" variant="outline">
              <Link to="/login">{t('coachInvite.signIn')}</Link>
            </Button>
          </div>
        </div>
      </section>
      <MarketingFooter />
    </div>
  )
}
