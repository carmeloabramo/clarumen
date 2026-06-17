import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import CrescentA from '@/components/CrescentA'

/**
 * Minimal footer for the standalone segment pages. Deliberately lighter than
 * Landing's four-column footer — the segment pages have no in-page anchors, so
 * we link only to the real public pages (Privacy, Terms) and reuse Landing's
 * pitch / copyright / tagline copy.
 */
export function MarketingFooter() {
  const { t } = useTranslation()
  return (
    <footer className="border-t border-hairline bg-surface-1">
      <div className="mx-auto max-w-[1200px] px-6 md:px-10 py-12 md:py-16">
        <div className="flex flex-col md:flex-row md:items-start md:justify-between gap-8">
          <div>
            <Link to="/" className="inline-flex items-center gap-2 font-medium text-foreground">
              <CrescentA size={20} />
              <span className="text-[15px]">Clarumen</span>
            </Link>
            <p className="mt-4 text-[13.5px] leading-relaxed text-foreground/75 max-w-[40ch]">
              {t('landing.footer.pitch')}
            </p>
          </div>
          <nav className="flex items-center gap-6 text-[13.5px] text-foreground/80">
            <Link to="/privacy" className="hover:text-foreground transition-colors">
              {t('privacy.title')}
            </Link>
            <Link to="/terms" className="hover:text-foreground transition-colors">
              {t('terms.title')}
            </Link>
          </nav>
        </div>
        <div className="mt-10 pt-6 border-t border-hairline flex flex-col md:flex-row md:items-center md:justify-between gap-2 text-[12px] text-muted-foreground">
          <span>{t('landing.footer.copyright')}</span>
          <span>{t('landing.footer.tagline')}</span>
        </div>
      </div>
    </footer>
  )
}
