import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowRight, ChevronDown } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { cn } from '@/lib/utils'

/**
 * The marketing header, "Bold signature" (2026-09-06): a dark bar shared by
 * the landing and the two For-teams pages. Section links are absolute
 * (`/#how`) so they work from any marketing page; the landing's hash-scroll
 * effect lands them. One call everywhere: "Join waitlist" → the waitlist
 * section. The product is invite-gated pre-launch, so the label and the
 * destination agree wherever this header appears (L16 flips both later).
 */
function Crescent({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="12" cy="12" r="8.5" className="stroke-marketing-mint" strokeWidth="3" />
      <circle cx="15" cy="12" r="6.5" className="fill-marketing-dark" />
    </svg>
  )
}

export function MarketingHeader({ activeTeams = false }: { activeTeams?: boolean }) {
  const { t } = useTranslation()
  const [scrolled, setScrolled] = useState(false)

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  const link = 'text-marketing-cream/70 hover:text-marketing-cream transition-colors'

  return (
    <nav
      className={cn(
        'fixed top-0 inset-x-0 z-40 bg-marketing-dark text-marketing-cream transition-shadow duration-200',
        scrolled && 'shadow-[0_1px_0_0_hsl(var(--marketing-cream)/0.12)]',
      )}
    >
      <div className="mx-auto max-w-[1160px] px-6 md:px-10 h-[68px] flex items-center justify-between gap-6">
        <Link to="/" className="inline-flex items-center gap-2.5 font-bold tracking-tight text-marketing-cream">
          <Crescent size={24} />
          <span className="text-[17px]">Clarumen</span>
        </Link>
        <div className="hidden md:flex items-center gap-7 text-[14px]">
          <a href="/#how" className={link}>{t('landing.nav.howItWorks')}</a>
          <a href="/#paths" className={link}>{t('landing.nav.whoFor')}</a>
          <a href="/#pricing" className={link}>{t('landing.nav.pricing')}</a>
          <a href="/#faq" className={link}>{t('landing.nav.faq')}</a>
          <DropdownMenu>
            <DropdownMenuTrigger
              className={cn(
                'inline-flex items-center gap-1 outline-none transition-colors data-[state=open]:text-marketing-cream',
                activeTeams ? 'text-marketing-cream font-bold' : link,
              )}
            >
              {t('landing.nav.forTeams')}
              <ChevronDown className="h-3.5 w-3.5" />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="border-hairline shadow-md">
              <DropdownMenuItem asChild>
                <Link to="/for-coaches">{t('landing.nav.forCoaches')}</Link>
              </DropdownMenuItem>
              <DropdownMenuItem asChild>
                <Link to="/for-companies">{t('landing.nav.forCompanies')}</Link>
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
        <div className="flex items-center gap-2">
          <Button asChild variant="ghost" size="sm" className="h-10 text-[14px] font-semibold text-marketing-cream/80 hover:text-marketing-cream hover:bg-marketing-cream/10">
            <Link to="/login">{t('landing.nav.signIn')}</Link>
          </Button>
          <Button asChild size="sm" className="h-10 rounded-full px-4 text-[14px] font-bold bg-marketing-cream text-marketing-dark hover:bg-marketing-cream/90">
            <a href="/#waitlist">
              {t('landing.nav.start')}
              <ArrowRight className="ml-1 h-3.5 w-3.5" />
            </a>
          </Button>
        </div>
      </div>
    </nav>
  )
}
