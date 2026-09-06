import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowRight, Briefcase, Check, Compass, Home as HomeIcon, KanbanSquare, MessageCircle } from 'lucide-react'
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion'
import { Button } from '@/components/ui/button'
import CrescentA from '@/components/CrescentA'
import { MarketingFooter } from '@/components/marketing/MarketingFooter'
import { MarketingHeader } from '@/components/marketing/MarketingHeader'
import { PlanCard } from '@/components/marketing/PlanCard'
import { WaitlistForm } from '@/components/marketing/WaitlistForm'
import { CONTAINER, DISPLAY, EYEBROW, PILL_CREAM, PILL_OUTLINE } from '@/components/marketing/bold'
import { useDocumentMeta } from '@/hooks/useDocumentMeta'
import { SHOW_PRICES } from '@/lib/pricing'
import { cn } from '@/lib/utils'

type FlowStep = { label: string; sub: string }
type AntiPair = { not: string; is: string }
type ProcessStep = { num: string; title: string; body: string }
type CompoundItem = { title: string; body: string }
type FaqItem = { q: string; a: string }

function arr<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : []
}

/**
 * The public landing, "Bold signature" (2026-09-06). Structure from the
 * approved canvas: dark hero with the product preview overlapping its lower
 * edge, four numbered moves, the anti-pitch band, two paths with ONE call
 * after them (one account, two starting points — never two products),
 * how-it-works on dark, what compounds, pricing with the featured plan as a
 * dark sheet, trust on dark, FAQ (with FAQPage JSON-LD), the waitlist.
 *
 * Ships in the waitlist state: every call reads "Join the waitlist", the
 * pre-launch tag stays, prices stay hidden behind SHOW_PRICES. L16 flips the
 * strings to signup on announcement day together with invites_required.
 * One <h1>; the <h2>s carry the search intent (see docs/13, 2026-09-06).
 */
export default function Landing() {
  const { t } = useTranslation()
  useDocumentMeta({ title: t('landing.meta.title'), description: t('landing.meta.description') })

  // React Router client-side navigation doesn't auto-scroll to a URL hash
  // (unlike a full page load). The header's section links are absolute
  // (`/#how`) so they work from the For-teams pages too.
  useEffect(() => {
    const id = window.location.hash.replace('#', '')
    if (id) document.getElementById(id)?.scrollIntoView({ block: 'start' })
  }, [])

  const flowSteps = arr<FlowStep>(t('landing.flow.steps', { returnObjects: true }))
  const antiPairs = arr<AntiPair>(t('landing.antiPitch.items', { returnObjects: true }))
  const searcherList = arr<string>(t('landing.paths.searcher.list', { returnObjects: true }))
  const optimizerList = arr<string>(t('landing.paths.optimizer.list', { returnObjects: true }))
  const processSteps = arr<ProcessStep>(t('landing.process.steps', { returnObjects: true }))
  const compoundItems = arr<CompoundItem>(t('landing.compounding.items', { returnObjects: true }))
  const faqItems = arr<FaqItem>(t('landing.faq.items', { returnObjects: true }))
  const memoryLines = arr<string>(t('landing.preview.memory', { returnObjects: true }))

  const faqLd = {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: faqItems.map((item) => ({
      '@type': 'Question',
      name: item.q,
      acceptedAnswer: { '@type': 'Answer', text: item.a },
    })),
  }

  return (
    <div className="min-h-[100dvh] bg-background text-foreground antialiased">
      <MarketingHeader />
      <main>
        {/* ── Hero (dark) ─────────────────────────────────────── */}
        <section className="bg-marketing-dark text-marketing-cream pt-[124px] md:pt-40">
          <div className={CONTAINER}>
            <p className={cn(EYEBROW, 'text-marketing-mint')}>{t('landing.hero.eyebrow')}</p>
            <span className="mt-4 inline-flex items-center gap-1.5 rounded-full border border-marketing-cream/25 px-3 py-1.5 text-[13px] text-marketing-cream/70">
              {t('landing.hero.tagPre')}
              <strong className="font-semibold text-marketing-cream">{t('landing.hero.tagStrong')}</strong>
            </span>
            <h1 className="mt-5 max-w-[12ch] text-[48px] md:text-[92px] leading-[1.02] md:leading-[0.98] font-extrabold tracking-[-0.045em]">
              {t('landing.hero.titleLine1')}
              <br />
              <span className="text-marketing-mint">{t('landing.hero.titleLine2')}</span>
            </h1>
            <div className="mt-8 md:mt-9 grid gap-8 md:grid-cols-[1.2fr_1fr] md:items-end md:gap-10">
              <p className="max-w-[46ch] text-[18px] md:text-[20px] leading-[1.5] text-marketing-cream/70">
                {t('landing.hero.sub')}
              </p>
              <div className="flex flex-col items-start gap-3">
                <div className="flex flex-wrap gap-2.5">
                  <Button asChild size="lg" className={PILL_CREAM}>
                    <a href="#waitlist">
                      {t('landing.hero.primaryCta')}
                      <ArrowRight className="ml-2 h-4 w-4" />
                    </a>
                  </Button>
                  <Button asChild size="lg" variant="outline" className={PILL_OUTLINE}>
                    <a href="#how">{t('landing.hero.secondaryCta')}</a>
                  </Button>
                </div>
                {SHOW_PRICES ? (
                  <p className="text-[13px] text-marketing-cream/70">
                    <strong className="font-semibold text-marketing-cream">{t('landing.hero.microcopyStrong')}</strong>{' '}
                    {t('landing.hero.microcopyRest')}
                  </p>
                ) : (
                  <p className="text-[13px] text-marketing-cream/70">{t('landing.finalCta.microcopyBeta')}</p>
                )}
              </div>
            </div>

            {/* Product preview — overlaps the hero's lower edge. Drawn with the
                app's own tokens, so it shows the four-room rail and the coach
                companion exactly as PR 0 shipped them. */}
            <div
              role="img"
              aria-label={t('landing.preview.alt')}
              className="relative z-10 mt-14 md:mt-16 -mb-16 md:-mb-24 overflow-hidden rounded-2xl border border-hairline bg-card text-foreground shadow-[0_40px_90px_-30px_rgba(0,0,0,0.55)]"
            >
              <div className="grid grid-cols-1 md:grid-cols-[200px_1fr]">
                <aside className="flex flex-col gap-0.5 border-b border-hairline bg-background p-4 md:border-b-0 md:border-r">
                  <div className="flex items-center gap-1.5 px-2 pb-3.5 text-[13px] font-semibold text-foreground">
                    <CrescentA size={16} />
                    <span>Clarumen</span>
                  </div>
                  <NavLinkMock active label={t('landing.preview.navLabels.home')} icon={<HomeIcon className="h-3 w-3" />} />
                  <NavLinkMock label={t('landing.preview.navLabels.careerBase')} icon={<Briefcase className="h-3 w-3" />} />
                  <NavLinkMock label={t('landing.preview.navLabels.strategy')} icon={<Compass className="h-3 w-3" />} />
                  <NavLinkMock label={t('landing.preview.navLabels.board')} icon={<KanbanSquare className="h-3 w-3" />} />
                  <span className="mt-2.5 flex items-center gap-2 rounded-md bg-primary px-2.5 py-2 text-[12px] font-semibold text-primary-foreground">
                    <MessageCircle className="h-3 w-3" />
                    {t('landing.preview.navLabels.coach')}
                  </span>
                </aside>
                <div className="space-y-4 p-6 md:p-7">
                  <div>
                    <p className="eyebrow">{t('landing.preview.metaDate')} · {t('landing.preview.metaStatus')}</p>
                    <p className="mt-1 text-[22px] font-semibold tracking-[-0.02em] text-foreground">
                      {t('landing.preview.greetingTitle')}
                    </p>
                  </div>
                  <div className="rounded-xl border border-hairline bg-card p-5 shadow-xs">
                    <p className={cn(EYEBROW, 'text-primary')}>{t('landing.preview.coachHero.eyebrow')}</p>
                    <p className="mt-1.5 text-[15px] font-semibold text-foreground">{t('landing.preview.coachHero.label')}</p>
                    <p className="mt-1 text-[13px] text-muted-foreground">{t('landing.preview.coachHero.sub')}</p>
                    <span className="mt-3 inline-flex items-center gap-1.5 rounded-md bg-primary px-3 py-1.5 text-[13px] font-semibold text-primary-foreground">
                      {t('landing.preview.coachHero.cta')}
                      <ArrowRight className="h-3.5 w-3.5" />
                    </span>
                  </div>
                  <div className="rounded-xl border border-hairline border-l-[3px] border-l-primary bg-card px-5 py-4">
                    <p className="text-[13px] font-semibold text-foreground">{t('landing.preview.memoryTitle')}</p>
                    <ul className="mt-1.5 space-y-1">
                      {memoryLines.map((line, i) => (
                        <li key={i} className="text-[12.5px] text-muted-foreground">— {line}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* ── Four moves ─────────────────────────────────────── */}
        <section className="pt-28 pb-20 md:pt-40 md:pb-24">
          <div className={cn(CONTAINER, 'grid items-start gap-8 md:grid-cols-[1fr_3fr] md:gap-10')}>
            <h2 className={DISPLAY}>{t('landing.moves.title')}</h2>
            <ol className="grid grid-cols-2 gap-x-3 gap-y-8 md:grid-cols-4" aria-label={t('landing.flow.aria')}>
              {flowSteps.map((step, i) => (
                <li key={i} className="flex flex-col gap-2.5 border-l border-border-strong pl-5 pr-4">
                  <span className="text-[56px] md:text-[72px] leading-none font-extrabold tracking-[-0.05em] text-primary">{i + 1}</span>
                  <span className="text-[17px] font-semibold tracking-tight text-foreground">{step.label}</span>
                  <span className="text-sm text-muted-foreground">{step.sub}</span>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* ── Anti-pitch (dark band) ─────────────────────────── */}
        <section className="bg-marketing-dark-2 py-16 text-marketing-cream md:py-20">
          <div className={cn(CONTAINER, 'grid gap-8 md:grid-cols-3 md:gap-10')}>
            {antiPairs.map((pair, i) => (
              <div key={i}>
                <p className="text-[15px] text-marketing-cream/70 line-through decoration-marketing-cream/40">{pair.not}</p>
                <p className="mt-2 text-[22px] md:text-[24px] leading-[1.25] font-bold tracking-[-0.02em]">{pair.is}</p>
              </div>
            ))}
          </div>
        </section>

        {/* ── Two paths, one call ────────────────────────────── */}
        <section id="paths" className="scroll-mt-20 py-20 md:py-24">
          <div className={CONTAINER}>
            <p className={cn(EYEBROW, 'text-primary')}>{t('landing.paths.eyebrow')}</p>
            <h2 className={cn(DISPLAY, 'mt-2.5 max-w-[22ch]')}>{t('landing.paths.title')}</h2>
            <div className="mt-9 grid gap-6 md:grid-cols-2">
              <PathCard
                name={t('landing.paths.searcher.name')}
                tagline={t('landing.paths.searcher.tagline')}
                body={t('landing.paths.searcher.body')}
                list={searcherList}
              />
              <PathCard
                name={t('landing.paths.optimizer.name')}
                tagline={t('landing.paths.optimizer.tagline')}
                body={t('landing.paths.optimizer.body')}
                list={optimizerList}
              />
            </div>
            <div className="mt-6 flex flex-col gap-5 rounded-[20px] bg-marketing-dark px-7 py-6 text-marketing-cream md:flex-row md:items-center md:justify-between md:px-8">
              <p className="max-w-[58ch] text-[17px] md:text-[18px] leading-[1.45]">{t('landing.paths.oneAccount')}</p>
              <Button asChild size="lg" className={cn(PILL_CREAM, 'shrink-0')}>
                <a href="#waitlist">
                  {t('landing.paths.cta')}
                  <ArrowRight className="ml-2 h-4 w-4" />
                </a>
              </Button>
            </div>
          </div>
        </section>

        {/* ── How it works (dark) ────────────────────────────── */}
        <section id="how" className="scroll-mt-20 bg-marketing-dark py-20 text-marketing-cream md:py-24">
          <div className={CONTAINER}>
            <p className={cn(EYEBROW, 'text-marketing-mint')}>{t('landing.process.eyebrow')}</p>
            <h2 className={cn(DISPLAY, 'mt-2.5 max-w-[20ch]')}>{t('landing.process.title')}</h2>
            <p className="mt-4 max-w-[60ch] text-[17px] md:text-[18px] leading-[1.5] text-marketing-cream/70">
              {t('landing.process.sub')}
            </p>
            <ol className="mt-12 grid gap-5 sm:grid-cols-2 md:grid-cols-4 md:gap-6">
              {processSteps.map((step, i) => (
                <li key={i} className="flex flex-col gap-2.5 rounded-2xl bg-marketing-dark-2 p-6">
                  <span className="text-[13px] font-bold tracking-[0.14em] text-marketing-mint">{step.num}</span>
                  <h3 className="text-[19px] md:text-[20px] font-bold tracking-[-0.02em]">{step.title}</h3>
                  <p className="text-sm leading-relaxed text-marketing-cream/70">{step.body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* ── What compounds + quote ─────────────────────────── */}
        <section className="py-20 md:py-24">
          <div className={CONTAINER}>
            <p className={cn(EYEBROW, 'text-primary')}>{t('landing.compounding.eyebrow')}</p>
            <h2 className={cn(DISPLAY, 'mt-2.5 max-w-[24ch]')}>{t('landing.compounding.title')}</h2>
            <div className="mt-10 grid gap-6 md:grid-cols-3">
              {compoundItems.map((item, i) => (
                <article key={i} className="flex flex-col gap-2 rounded-2xl bg-card p-7 shadow-sm">
                  <h3 className="text-[20px] font-bold tracking-[-0.02em] text-foreground">{item.title}</h3>
                  <p className="text-sm leading-relaxed text-muted-foreground">{item.body}</p>
                </article>
              ))}
            </div>
            <blockquote className="mt-14 max-w-[34ch] text-[26px] md:mt-16 md:text-[34px] leading-[1.2] font-bold tracking-[-0.025em] text-foreground">
              &ldquo;{t('landing.quote.text')}&rdquo;
            </blockquote>
            <p className="mt-3.5 text-sm text-muted-foreground">{t('landing.quote.attr')}</p>
          </div>
        </section>

        {/* ── Pricing ────────────────────────────────────────── */}
        <section id="pricing" className="scroll-mt-20 bg-surface-1 py-20 md:py-24">
          <div className={CONTAINER}>
            <p className={cn(EYEBROW, 'text-primary')}>{t('landing.pricing.eyebrow')}</p>
            <h2 className={cn(DISPLAY, 'mt-2.5 max-w-[22ch]')}>{t('landing.pricing.title')}</h2>
            <p className="mt-4 max-w-[64ch] text-[15.5px] leading-relaxed text-foreground/80">{t('landing.pricing.subEyebrow')}</p>
            <div className="mt-10 grid gap-5 md:grid-cols-3">
              <PlanCard tier="free" ctaTarget="#waitlist" ctaLabel={t('landing.pricing.waitlistCta')} />
              <PlanCard tier="proMonthly" featured tone="dark" ctaTarget="#waitlist" ctaLabel={t('landing.pricing.waitlistCta')} />
              <PlanCard tier="proQuarterly" ctaTarget="#waitlist" ctaLabel={t('landing.pricing.waitlistCta')} />
            </div>
            <p className="mt-5 text-[13px] text-muted-foreground">{t('landing.pricing.noCard')}</p>
          </div>
        </section>

        {/* ── Trust (dark) ───────────────────────────────────── */}
        <section id="trust" className="bg-marketing-dark py-20 text-marketing-cream md:py-24">
          <div className={cn(CONTAINER, 'grid gap-10 md:grid-cols-[1fr_1.3fr] md:gap-12')}>
            <h2 className={cn(DISPLAY, 'max-w-[14ch]')}>{t('landingTrust.title')}</h2>
            <div className="flex flex-col gap-3.5 text-[16px] md:text-[17px] leading-[1.5] text-marketing-cream/70">
              <p>{t('landingTrust.body1')}</p>
              <p>{t('landingTrust.body2')}</p>
              <p>{t('landingTrust.body3')}</p>
              <a
                href="https://www.anthropic.com/legal/commercial-terms"
                target="_blank"
                rel="noopener noreferrer"
                className="font-bold text-marketing-mint hover:underline underline-offset-4"
              >
                {t('landingTrust.anthropicLink')}
              </a>
            </div>
          </div>
        </section>

        {/* ── FAQ (+ FAQPage JSON-LD) ────────────────────────── */}
        <section id="faq" className="scroll-mt-20 py-20 md:py-24">
          <div className={CONTAINER}>
            <p className={cn(EYEBROW, 'text-primary')}>{t('landing.faq.eyebrow')}</p>
            <h2 className={cn(DISPLAY, 'mt-2.5')}>{t('landing.faq.title')}</h2>
            <Accordion type="single" collapsible className="mt-6 grid gap-x-12 md:grid-cols-2">
              {faqItems.map((item, i) => (
                <AccordionItem key={i} value={`faq-${i}`} className="border-t border-hairline">
                  <AccordionTrigger className="py-4 text-left text-[15.5px] font-semibold tracking-tight text-foreground hover:no-underline">
                    {item.q}
                  </AccordionTrigger>
                  <AccordionContent className="pb-5 text-[14.5px] leading-relaxed text-foreground/80">
                    {item.a}
                  </AccordionContent>
                </AccordionItem>
              ))}
            </Accordion>
            <p className="mt-6 text-[13.5px] text-muted-foreground">
              <a href="#pricing" className="text-foreground/80 underline underline-offset-2 hover:text-primary">{t('landing.nav.pricing')}</a>
              {' · '}
              <Link to="/for-coaches" className="text-foreground/80 underline underline-offset-2 hover:text-primary">{t('landing.nav.forCoaches')}</Link>
              {' · '}
              <Link to="/for-companies" className="text-foreground/80 underline underline-offset-2 hover:text-primary">{t('landing.nav.forCompanies')}</Link>
            </p>
            <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(faqLd) }} />
          </div>
        </section>

        {/* ── Waitlist (dark) ────────────────────────────────── */}
        <section id="waitlist" className="scroll-mt-20 bg-marketing-dark py-24 text-marketing-cream md:py-28">
          <div className={cn(CONTAINER, 'flex flex-col items-start gap-4')}>
            <h2 className="max-w-[14ch] text-[48px] md:text-[72px] leading-[1] md:leading-[0.98] font-extrabold tracking-[-0.045em]">
              {t('landing.finalCta.title')}
            </h2>
            <p className="max-w-[52ch] text-[17px] md:text-[18px] leading-[1.5] text-marketing-cream/70">{t('landing.finalCta.sub')}</p>
            <div className="mt-2 w-full max-w-[560px]">
              <WaitlistForm sourcePage="landing" tone="dark" />
            </div>
            <p className="text-[13px] text-marketing-cream/70">
              {t(SHOW_PRICES ? 'landing.finalCta.microcopy' : 'landing.finalCta.microcopyBeta')}
            </p>
          </div>
        </section>
      </main>
      <MarketingFooter />
    </div>
  )
}

function PathCard({ name, tagline, body, list }: { name: string; tagline: string; body: string; list: string[] }) {
  return (
    <article className="flex flex-col gap-2.5 rounded-[20px] bg-card p-8 shadow-sm">
      <h3 className="text-[30px] md:text-[34px] leading-[1.06] font-extrabold tracking-[-0.035em] text-foreground">{name}</h3>
      <p className="text-sm font-semibold text-foreground">{tagline}</p>
      <p className="text-sm leading-relaxed text-muted-foreground">{body}</p>
      <ul className="mt-2 space-y-1.5 text-sm text-foreground">
        {list.map((item, i) => (
          <li key={i} className="flex items-start gap-2.5">
            <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ok" aria-hidden />
            <span>{item}</span>
          </li>
        ))}
      </ul>
    </article>
  )
}

function NavLinkMock({ label, icon, active }: { label: string; icon: React.ReactNode; active?: boolean }) {
  return (
    <span
      className={cn(
        'flex items-center gap-2 rounded-md px-2 py-1.5 text-[12px] text-muted-foreground',
        active && 'bg-accent font-semibold text-accent-foreground',
      )}
    >
      {icon}
      <span>{label}</span>
    </span>
  )
}
