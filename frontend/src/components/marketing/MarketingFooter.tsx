import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import CrescentA from '@/components/CrescentA'
import { AppCredit } from '@/components/AppCredit'

/**
 * The marketing footer, "Bold signature" (2026-09-06): one dark strip shared
 * by the landing and the For-teams pages. Links only to real public pages —
 * the earlier four-column footer carried placeholder company links that all
 * pointed at "/".
 */
export function MarketingFooter() {
  const { t } = useTranslation()
  const link = 'hover:text-marketing-cream transition-colors'
  return (
    <footer className="bg-marketing-dark text-marketing-cream/70 border-t border-marketing-cream/10">
      <div className="mx-auto max-w-[1160px] px-6 md:px-10 py-10 flex flex-col md:flex-row md:items-start md:justify-between gap-6 text-[13px] leading-relaxed">
        <div className="max-w-[60ch]">
          <Link to="/" className="inline-flex items-center gap-2 font-medium tracking-tight text-marketing-cream">
            <CrescentA size={20} tone="on-dark" />
            <span className="text-[15px]">Clarumen</span>
          </Link>
          <p className="mt-3">
            <span className="text-marketing-cream">{t('landing.footer.copyright')}</span> · {t('landing.footer.pitch')}
          </p>
          <AppCredit className="mt-2 text-marketing-cream/70 [&_a:hover]:text-marketing-cream" />
        </div>
        <nav className="flex flex-wrap items-center gap-x-5 gap-y-2">
          <Link to="/privacy" className={link}>{t('privacy.title')}</Link>
          <Link to="/terms" className={link}>{t('terms.title')}</Link>
          <Link to="/for-coaches" className={link}>{t('landing.nav.forCoaches')}</Link>
          <Link to="/for-companies" className={link}>{t('landing.nav.forCompanies')}</Link>
          <Link to="/contact" className={link}>{t('landing.footer.contact')}</Link>
        </nav>
      </div>
    </footer>
  )
}
