import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { MarketingHeader } from '@/components/marketing/MarketingHeader'
import { MarketingFooter } from '@/components/marketing/MarketingFooter'
import { RequestAccessForm } from '@/components/marketing/RequestAccessForm'

const EYEBROW = 'text-[11px] uppercase tracking-wider text-muted-foreground font-mono'

/**
 * Public contact page. No email inbox is connected, so this is a DB-stored
 * form: it reuses the lead-capture path (POST /leads/request-access) with
 * segment="contact" and surfaces in Admin -> Leads. The footer + Privacy/Terms
 * link here instead of a mailto.
 */
export default function Contact() {
  const { t } = useTranslation()

  useEffect(() => {
    const prev = document.title
    document.title = `${t('contact.docTitle')} — Clarumen`
    return () => {
      document.title = prev
    }
  }, [t])

  return (
    <div className="min-h-[100dvh] bg-background text-foreground antialiased">
      <MarketingHeader />

      <section className="pt-32 md:pt-40 pb-20 md:pb-28">
        <div className="mx-auto max-w-[640px] px-6 md:px-10">
          <header className="text-center max-w-[48ch] mx-auto">
            <p className={EYEBROW}>{t('contact.eyebrow')}</p>
            <h1 className="mt-3 text-[32px] md:text-[44px] font-medium tracking-display leading-[1.1] text-foreground">
              {t('contact.title')}
            </h1>
            <p className="mt-4 text-[15px] md:text-[16px] leading-relaxed text-foreground/80">
              {t('contact.sub')}
            </p>
          </header>

          <div className="mt-10">
            <RequestAccessForm
              segment="contact"
              sourcePage="contact"
              submitLabel={t('contact.submit')}
              sendingLabel={t('contact.sending')}
              successTitle={t('contact.successTitle')}
              successBody={t('contact.successBody')}
            />
          </div>
        </div>
      </section>

      <MarketingFooter />
    </div>
  )
}
