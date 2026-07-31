import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import CrescentA from '@/components/CrescentA'
import { cn } from '@/lib/utils'

/**
 * Slim fixed header for the standalone segment pages (/for-coaches,
 * /for-companies). Mirrors Landing's nav chrome but drops the in-page anchor
 * links — these are separate pages, so the only nav is brand → home plus the
 * sign-in / start CTAs. Reuses the existing landing.nav.* i18n keys. The
 * "start" CTA routes to the homepage waitlist section (`/#waitlist`, see
 * Landing.tsx's hash-scroll effect) rather than `/signup` directly — the
 * product is invite-gated pre-launch, so the label and destination must
 * agree everywhere this header appears.
 */
export function MarketingHeader() {
  const { t } = useTranslation()
  const [scrolled, setScrolled] = useState(false)

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  return (
    <nav
      className={cn(
        'fixed top-0 inset-x-0 z-40 backdrop-blur-md transition-[background,border] duration-200',
        scrolled
          ? 'bg-background/82 border-b border-hairline'
          : 'bg-background/40 border-b border-transparent',
      )}
    >
      <div className="mx-auto max-w-[1200px] px-6 md:px-10 h-16 flex items-center justify-between gap-6">
        <Link to="/" className="inline-flex items-center gap-2 font-medium tracking-tight text-foreground">
          <CrescentA size={20} />
          <span className="text-[15px]">Clarumen</span>
        </Link>
        <div className="flex items-center gap-2">
          <Button asChild variant="ghost" size="sm" className="h-9 text-[13.5px]">
            <Link to="/login">{t('landing.nav.signIn')}</Link>
          </Button>
          <Button asChild size="sm" className="h-9 text-[13.5px]">
            <Link to="/#waitlist">
              {t('landing.nav.start')}
              <ArrowRight className="ml-1 h-3.5 w-3.5" />
            </Link>
          </Button>
        </div>
      </div>
    </nav>
  )
}
